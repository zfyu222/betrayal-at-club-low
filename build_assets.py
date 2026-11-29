"""Build Unity assets from the source-bound text and approved image payloads."""
from collections import defaultdict
import copy
import json
import sys
from pathlib import Path

from PIL import Image
import UnityPy

from extract_text import PROJECT, GAME_DATA, asset_fields, environment, key_for
from workflow_resource_occurrences import ResourceResolver, sha

sys.path.insert(0, str(PROJECT.parents[1] / "Tools" / "image_text"))
from core import pixel_hash

SOURCE = PROJECT / f"{PROJECT.name}_text.csv"
TARGET = PROJECT / f"{PROJECT.name}_text_translated.csv"

def get_value(root, path):
    for field in path:
        root = root[field]
    return root

def set_value(root, path, value):
    get_value(root, path[:-1])[path[-1]] = value

def collect_text(env, translated):
    resolver = ResourceResolver(SOURCE, translated, mapping_path=SOURCE.with_suffix(".mapping.json"))
    changes = defaultdict(list)
    errors = []
    for obj, original, path, before, _, _, _ in asset_fields(env, errors):
        after = resolver.resolve(key_for(obj, path), before)
        if not after or not after.strip():
            raise ValueError(f"Empty text at {key_for(obj, path)}")
        if before != after:
            changes[obj.assets_file.name, obj.path_id].append((original, path, after))
    if errors:
        raise ValueError(f"Read failure for mapped asset classes: {errors}")
    resolver.finish()
    return changes

def approved_artwork(manifest_path):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if (manifest.get("mode") != "texture" or manifest.get("status") != "ready_for_engine_adapter"
            or manifest.get("visual_review", {}).get("status") != "static_pass"):
        raise ValueError("Approved texture manifest required")
    sources_by_image = {}
    for region in manifest["entries"]:
        key = region["image_id"]
        if key in sources_by_image and sources_by_image[key] != region["sources"]:
            raise ValueError(f"Inconsistent texture source mapping: {key}")
        sources_by_image[key] = region["sources"]
    artwork = {}
    for entry in manifest["files"]:
        image_path = (manifest_path.parent / entry["path"]).resolve()
        if not image_path.is_relative_to(manifest_path.parent) or sha(image_path) != entry["sha256"]:
            raise ValueError(f"Invalid texture artifact: {image_path}")
        with Image.open(image_path) as img:
            image = img.convert("RGBA")
        for item in sources_by_image[entry["image_id"]]:
            source = item["provenance"]
            key = source["asset_file"], source["path_id"]
            if key in artwork:
                raise ValueError(f"Duplicate texture target: {source}")
            artwork[key] = source, entry["image_id"], image
    return artwork


def load_images(env, manifest_path, previous_manifests=()):
    if manifest_path is None:
        return {}
    artwork = approved_artwork(manifest_path)
    objects = {(o.assets_file.name, o.path_id): o for o in env.objects if o.type.name == "Texture2D"}
    previous = defaultdict(set)
    for prior in previous_manifests:
        for key, (source, original_id, image) in approved_artwork(prior).items():
            if key in artwork and artwork[key][:2] == (source, original_id):
                previous[key].add(pixel_hash(image))
    images = {}
    for key, (source, original_id, image) in artwork.items():
        texture = objects[key].read()
        if texture.m_Name != source["name"] or image.size != (texture.m_Width, texture.m_Height):
            raise ValueError(f"Texture source changed: {source}")
        current = pixel_hash(texture.image.convert("RGBA"))
        if current != original_id and current not in previous.get(key, ()):
            raise ValueError(f"Original or previously approved texture pixels changed: {source}")
        images[key] = image
    return images

def build(data, translated, image_manifest, output, *, textures_only=False, previous_image_manifests=()):
    env = environment(data)
    text = {} if textures_only else collect_text(env, translated)
    images = load_images(env, image_manifest, previous_image_manifests)
    objects = {(o.assets_file.name, o.path_id): o for o in env.objects}
    changed_files = {}
    for key, edits in text.items():
        obj = objects[key]
        doc = copy.deepcopy(edits[0][0])
        for _, path, after in edits:
            set_value(doc, path, after)
        if obj.type.name == "TextAsset":
            asset = obj.read()
            script = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
            asset.m_Script = script if isinstance(asset.m_Script, str) else script.encode("utf-8")
            asset.save()
        else:
            obj.save_typetree(doc)
        changed_files[obj.assets_file.name] = obj.assets_file
    for key, image in images.items():
        obj = objects[key]
        from UnityPy.enums import TextureFormat
        asset = obj.read()
        asset.set_image(image, target_format=TextureFormat.RGBA32, mipmap_count=max(1, asset.m_MipCount or 1))
        asset.save()
        changed_files[obj.assets_file.name] = obj.assets_file
    output.mkdir(parents=True, exist_ok=False)
    for file in sorted(changed_files.values(), key=lambda item: item.name):
        destination = output / file.name
        destination.write_bytes(file.save())
        check = UnityPy.load(str(destination))
        saved = {o.path_id: o for o in check.objects}
        if set(saved) != set(file.objects):
            raise ValueError(f"Asset IDs changed in {file.name}")
        counts = sum(1 for name, _ in text if name == file.name), sum(1 for name, _ in images if name == file.name)
        for (name, path_id), edits in text.items():
            if name != file.name:
                continue
            if saved[path_id].type.name == "TextAsset":
                actual = json.loads(saved[path_id].read().m_Script)
            else:
                node = objects[name, path_id]._get_typetree_node()
                actual = saved[path_id].read_typetree(nodes=node)
            if any(get_value(actual, path) != after for _, path, after in edits):
                raise ValueError(f"Text round-trip failed in {file.name}#{path_id}")
        for (name, path_id), wanted in images.items():
            if name == file.name and saved[path_id].read().image.convert("RGBA").tobytes() != wanted.tobytes():
                raise ValueError(f"Texture round-trip failed in {file.name}#{path_id}")
        print(file.name, "text objects", counts[0], "textures", counts[1], flush=True)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=GAME_DATA)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--translated", type=Path, default=TARGET)
    parser.add_argument("--image-manifest", type=Path)
    parser.add_argument("--previous-image-manifest", action="append", type=Path, default=[],
                        help="Bind a known earlier visual pass when updating the same installed texture")
    parser.add_argument("--textures-only", action="store_true")
    args = parser.parse_args()
    if args.textures_only and not args.image_manifest:
        parser.error("--textures-only requires --image-manifest")
    build(args.data.resolve(), args.translated.resolve(),
          args.image_manifest.resolve() if args.image_manifest else None, args.output.resolve(),
          textures_only=args.textures_only,
          previous_image_manifests=[path.resolve() for path in args.previous_image_manifest])


