"""Replace matching compost-bin labels in color, emission, and normal maps."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

BASE = "32aa"
EMISSION = "7e9e"
NORMAL = "e7c4"
BOXES = [(160, 1377, 433, 1416), (216, 1623, 383, 1651),
         (1200, 1373, 1474, 1408), (1251, 1615, 1423, 1644)]


def cleanup(seed, audit, out):
    manifest = seed / "IMAGE_PATCH_MANIFEST.json"
    entries = json.loads(manifest.read_text(encoding="utf-8"))["entries"]
    base_entries = [entry for entry in entries if entry["image_id"].startswith(BASE)]
    visual = json.loads(audit.read_text(encoding="utf-8"))["images"]
    decisions = [row for key, row in visual.items() if key[:4] in (EMISSION, NORMAL)]
    if len(base_entries) != 4 or len(decisions) != 2:
        raise ValueError("Expected four confirmed labels in three materials")
    companions = {row["image_id"]: row for row in decisions}
    ids = [base_entries[0]["image_id"], *companions]
    source_paths = [PROJECT / f"ImageText/work/images/{key}.png" for key in ids]
    images = [Image.open(path).convert("RGBA") for path in source_paths]
    if any(im.size != (2048, 2048) or pixel_hash(im) != key for im, key in zip(images, ids, strict=True)):
        raise ValueError("Unexpected compost-bin material")
    for row in decisions:
        if row["unreadable"] or [region["text"] for region in row["regions"]] != ["COMPOSTABLES", "WASTE ZERO"]*2:
            raise ValueError("Companion material evidence is incomplete")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    output_entries = []
    reference = np.asarray(images[0])
    for key, source, img in zip(ids, source_paths, images, strict=True):
        pixels = np.asarray(img).copy()
        mask = np.zeros(pixels.shape[:2], dtype=np.uint8)
        for ordinal, (entry, box) in enumerate(zip(base_entries, BOXES, strict=True)):
            x1, y1, x2, y2 = box
            base_crop = reference[y1:y2, x1:x2, :3].astype(np.int16)
            ink = ((base_crop[:, :, 1] - base_crop[:, :, 2]) < 36) & (base_crop[:, :, 0] > 116)
            dilation = np.ones((7, 7) if key.startswith(NORMAL) else (5, 5), dtype=np.uint8)
            mask[y1:y2, x1:x2] = cv2.dilate(ink.astype(np.uint8), dilation) * 255
            selected = mask[y1:y2, x1:x2] != 0
            crop = pixels[y1:y2, x1:x2]
            donor = pixels[y1+45:y2+45, x1:x2].copy()
            # Avoid the leaf emboss below the upper lines by sampling from unprinted metal beside them.
            if ordinal in (0, 2):
                shift = 263 if ordinal == 0 else -280
                donor = pixels[y1:y2, x1+shift:x2+shift].copy()
            crop[selected] = donor[selected]
            source_box = entry["box"]
            sources = entry["sources"]
            if companion := companions.get(key):
                source_box = companion["regions"][ordinal]["box"]
                sources = companion["sources"]
            output_entries.append(dict(entry, image_id=key, box=list(box), source_box=source_box, sources=sources))
        dest = out / "images" / source.name
        mask_path = out / f"{key[:8]}-mask.png"
        Image.fromarray(pixels).save(dest)
        Image.fromarray(mask).save(mask_path)
        files.append(dict(image_id=key, path=dest.relative_to(out).as_posix(), sha256=sha(dest),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=output_entries, files=files, seed_manifest_sha256=sha(manifest),
                            companion_audit_sha256=sha(audit)))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa)
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for file in manifest["files"]:
        key = file["image_id"]
        original = Image.open(clean / file["path"]).convert("RGBA")
        art = Image.new("RGBA", original.size)
        for entry in manifest["entries"]:
            if entry["image_id"] != key:
                continue
            x1, y1, x2, y2 = entry["box"]
            tone = (185, 183, 175) if key.startswith(BASE) else (161, 161, 154)
            draw_word(art, entry["text"], (x1+7, y1+6, x2-7, y2-6), tone, 850, tracking=40)
        if key.startswith(NORMAL):
            height = np.asarray(art.getchannel("A"), dtype=np.float32) / 255
            height = cv2.GaussianBlur(height, (0, 0), 0.85)
            dx = cv2.Sobel(height, cv2.CV_32F, 1, 0, ksize=3)
            dy = cv2.Sobel(height, cv2.CV_32F, 0, 1, ksize=3)
            pixels = np.asarray(original, dtype=np.int16).copy()
            pixels[:, :, 3] += np.rint(dx * 9).astype(np.int16)
            pixels[:, :, 1] -= np.rint(dy * 9).astype(np.int16)
            pixels[:, :, 2] -= np.rint(dy * 9).astype(np.int16)
            original = Image.fromarray(pixels.clip(0, 255).astype(np.uint8))
        else:
            original.alpha_composite(art)
        target = out / file["path"]
        original.save(target)
        files.append(dict(image_id=key, path=file["path"], sha256=sha(target)))
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture",
                            look="matched", installed=False, entries=manifest["entries"], files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed", type=Path)
    route.add_argument("--clean", type=Path)
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seed and args.audit:
        cleanup(args.seed, args.audit, args.output)
    elif args.clean and args.qa:
        draw(args.clean, args.qa, args.output)
    else:
        parser.error("Supply --seed and --audit or --clean and --qa")
