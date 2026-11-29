"""Localize the book title on the color and metallic textures together."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest

COLOR = "3d3c6f655038713b95a35f3cec7ac9f1251cbc91af80a81add6d0bcc3b061f08"
METALLIC = "09ff7f8e7d0cc756d07b801b8f5bdcfce21fc0849bbd1bbe9c8acb56626f156d"
IMAGE_IDS = [COLOR, METALLIC]
LABELS = {9: (1128, 145, 1491, 337), 10: (1138, 332, 1560, 396), 11: (1137, 397, 1342, 465)}


def erase(image, key):
    source = np.array(image)
    rgb = source[:, :, :3].copy()
    mask = np.zeros(source.shape[:2], dtype=np.uint8)
    for row, (x1, y1, x2, y2) in LABELS.items():
        region = rgb[y1:y2, x1:x2].astype(np.int16)
        if key == METALLIC:
            ink = (region != 2).any(axis=2)
        elif row == 11:
            ink = (region[:, :, 0] < 204) & (region[:, :, 2] - region[:, :, 0] > -9)
        else:
            ink = region.max(axis=2) < 176
        extended = cv2.dilate(ink.astype(np.uint8), np.ones((7, 7), np.uint8))
        mask[y1:y2, x1:x2] |= extended * 255
    changed = mask != 0
    if key == METALLIC:
        rgb[changed] = (2, 2, 2)
    else:
        rgb = cv2.inpaint(rgb, mask, 6, cv2.INPAINT_TELEA)
    source[:, :, :3][changed] = rgb[changed]
    return Image.fromarray(source), Image.fromarray(mask)


def cleanup(seed, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    entries = [e for e in manifest["entries"] if e["image_id"] in IMAGE_IDS]
    if len(entries) != 6:
        raise ValueError("Expected three approved fields in both book materials")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for key in IMAGE_IDS:
        source = PROJECT / "ImageText/work/images" / f"{key}.png"
        original = Image.open(source).convert("RGBA")
        if original.size != (2048, 2048) or pixel_hash(original) != key:
            raise ValueError("Unexpected book texture")
        target = out / "images" / source.name
        mask_path = out / f"{key[:8]}-mask.png"
        result, mask = erase(original, key)
        result.save(target)
        mask.save(mask_path)
        files.append(dict(image_id=key, path=target.relative_to(out).as_posix(), sha256=sha(target),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    for entry in entries:
        entry["source_box"] = entry["box"]
        entry["box"] = list(LABELS[entry["csv_row"]])
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            seed_manifest_sha256=sha(path), entries=entries, files=files))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa, IMAGE_IDS)
    labels = {
        9: (1143, 171, 82, 870, (30, 26, 22, 255)),
        10: (1142, 349, 41, 520, (34, 30, 23, 255)),
        11: (1142, 419, 40, 550, (48, 123, 158, 255)),
    }
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for file in manifest["files"]:
        key = file["image_id"]
        image = Image.open(clean / file["path"]).convert("RGBA")
        art = Image.new("RGBA", image.size)
        brush = ImageDraw.Draw(art)
        for entry in manifest["entries"]:
            if entry["image_id"] != key:
                continue
            n = entry["csv_row"]
            x, y, size, weight, fill = labels[n]
            font = ImageFont.truetype(str(FONT), size)
            font.set_variation_by_axes([weight])
            if key == METALLIC:
                fill = (180, 180, 180, 255) if n == 11 else (246, 246, 246, 255)
            for i, line in enumerate(entry["text"].splitlines()):
                brush.text((x, y + i * 79), line, font=font, fill=fill, anchor="lt")
        image.alpha_composite(art)
        target = out / file["path"]
        image.save(target)
        files.append(dict(image_id=key, path=file["path"], sha256=sha(target)))
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=manifest["entries"], files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed", type=Path)
    route.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seed:
        cleanup(args.seed, args.output)
    elif args.qa:
        draw(args.clean, args.qa, args.output)
    else:
        parser.error("--clean requires --qa")
