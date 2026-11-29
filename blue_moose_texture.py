"""Reletter the Blue Moose can along its original two-color diagonal."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest

IMAGE_ID = "8cc455e46b5fa60e9ed5537d9261ba79a95eaf8084108445908ea8813abdb284"
ORIGINAL = PROJECT / "ImageText/work/images" / f"{IMAGE_ID}.png"


def cleanup(seed, out):
    image = Image.open(ORIGINAL).convert("RGBA")
    if image.size != (2048, 2048) or pixel_hash(image) != IMAGE_ID:
        raise ValueError("Unexpected original can label")
    entries = [e for e in json.loads(seed.read_text(encoding="utf-8"))["entries"] if e["image_id"] == IMAGE_ID]
    if len(entries) != 1 or entries[0]["text"] != "蓝麋鹿":
        raise ValueError("Unexpected can label translation")
    box = entries[0]["box"]
    x1, y1, x2, y2 = map(round, box)
    bitmap = np.asarray(image, dtype=np.int16)
    mask_image = np.zeros((image.height, image.width), dtype=np.uint8)
    rgb = bitmap[y1:y2, x1:x2, :3]
    b = rgb[:, :, 2]
    r = rgb[:, :, 0]
    # Establish the original edge angle from adjacent text-free scanlines.
    known_rows = np.r_[260:865, 1124:1150]
    boundaries = [np.flatnonzero((bitmap[y, :, 0] > 130) & (bitmap[y, :, 1] < 65))[-1]
                  for y in known_rows]
    line = np.polyfit(known_rows, boundaries, 1)
    split = np.polyval(line, np.arange(y1, y2))[:, None]
    xs = np.arange(x1, x2)[None, :]
    on_red = xs < split
    solid_red = np.median(bitmap[830:865, 20:780, :3], axis=(0, 1))
    solid_gray = np.median(bitmap[830:865, 1190:1780, :3], axis=(0, 1))
    select = (b - r > 6) | (on_red & (b > 28)) | (~on_red & (r < 190) & (b > 135))
    mask = cv2.dilate(select.astype(np.uint8), np.ones((19, 19), np.uint8)).astype(bool)
    proportion = np.clip((xs - split + 4) / 8, 0, 1)[:, :, None]
    fill = solid_red * (1 - proportion) + solid_gray * proportion
    different = np.abs(rgb - fill).max(axis=2) > 2
    active = mask & different
    bitmap[y1:y2, x1:x2, :3][active] = fill[active]
    mask_image[y1:y2, x1:x2][mask] = 255
    output = out / "images" / ORIGINAL.name
    output.parent.mkdir(parents=True, exist_ok=False)
    Image.fromarray(bitmap.astype(np.uint8)).save(output)
    mask_path = out / "erase-mask.png"
    Image.fromarray(mask_image).save(mask_path)
    files = [dict(image_id=IMAGE_ID, path=output.relative_to(out).as_posix(), sha256=sha(output),
                  source=str(ORIGINAL), source_sha256=sha(ORIGINAL), mask=mask_path.name, mask_sha256=sha(mask_path))]
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            seed_manifest_sha256=sha(seed), entries=entries, files=files))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa, [IMAGE_ID])
    entry = manifest["entries"][0]
    image = Image.open(clean / manifest["files"][0]["path"]).convert("RGBA")
    font = ImageFont.truetype(str(FONT), 204)
    font.set_variation_by_axes([845])
    edge = Image.new("RGBA", image.size)
    ink = ImageDraw.Draw(edge)
    for x, char in zip((760, 1024, 1288), entry["text"], strict=True):
        ink.text((x, 1003), char, fill=(23, 15, 236, 255), font=font, anchor="mm")
    image.alpha_composite(edge)
    path = out / "images" / ORIGINAL.name
    path.parent.mkdir(parents=True, exist_ok=False)
    image.save(path)
    files = [dict(image_id=IMAGE_ID, path=path.relative_to(out).as_posix(), sha256=sha(path))]
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=[entry], files=files, cleanup_qa_snapshot=snapshot["snapshot_hash"],
                            font_sha256=sha(FONT)))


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
        parser.error("--clean needs --qa")
