"""Erase baked tutorial captions while retaining each horizontal scanline."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import save_manifest

CAPTIONS = {
    "03ee": ((7, 23, 564, 89), (255, 222, 28, 255)),
    "14d8": (None, (255, 222, 28, 255)),
    "1c3d": (None, (144, 211, 232, 255)),
    "2957": (None, (150, 219, 235, 255)),
}
IMAGE_ROOT = PROJECT / "ImageText/work/images"


def patch_image(source, box):
    original = Image.open(source).convert("RGBA")
    if pixel_hash(original) != source.stem:
        raise ValueError("Tutorial source texture pixels changed.")
    y1 = max(0, int(box[1]) - 3)
    y2 = min(original.height, int(box[3]) + 3)
    x1 = max(0, int(box[0]) - 3)
    x2 = min(original.width, int(box[2]) + 3)
    pixels = np.asarray(original).copy()
    region = pixels[y1:y2, x1:x2, :3].astype(np.float32)
    ink = cv2.dilate((region[:, :, 1] > 70).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    # Per-row local estimates leave the scanline rhythm unchanged where it passes through the label.
    left = max(0, x1 - 5)
    right = x2 + 29
    background = pixels[y1:y2, left:right, :3].astype(np.float32)
    foreground = np.zeros(background.shape[:2], dtype=bool)
    foreground[:, x1-left:x2-left] = ink
    clean = ~foreground
    coverage = cv2.GaussianBlur(clean.astype(np.float32), (19, 1), 4)
    blurred = cv2.GaussianBlur(background * clean[:, :, None], (19, 1), 4)
    signal = blurred / np.maximum(coverage, .001)[:, :, None]
    columns = np.arange(x1, x2)
    mean = np.empty_like(region)
    for i, row in enumerate(clean):
        support = np.flatnonzero(row)
        for channel in range(3):
            mean[i, :, channel] = np.interp(columns, support + left, signal[i, support, channel])
    pixels[y1:y2, x1:x2, :3][ink] = mean[ink].clip(0, 255).astype(np.uint8)
    mask = np.zeros((original.height, original.width), dtype=np.uint8)
    mask[y1:y2, x1:x2][ink] = 255
    return Image.fromarray(pixels), Image.fromarray(mask), [x1, y1, x2, y2]


def cleanup(seed, output):
    manifest_path = seed / "IMAGE_PATCH_MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = [entry for entry in manifest["entries"] if entry["image_id"][:4] in CAPTIONS]
    if len(entries) != len(CAPTIONS) or {e["image_id"][:4] for e in entries} != set(CAPTIONS):
        raise ValueError("Tutorial cleanup requires the four approved captions")
    (output / "images").mkdir(parents=True, exist_ok=False)
    files = []
    styles = {}
    for entry in entries:
        key = entry["image_id"]
        override, inks = CAPTIONS[key[:4]]
        source = IMAGE_ROOT / f"{key}.png"
        edited, mask, bounds = patch_image(source, override or entry["box"])
        path = output / "images" / source.name
        edited.save(path)
        mask_path = output / f"{key[:8]}-mask.png"
        mask.save(mask_path)
        entry["source_box"] = entry["box"]
        entry["box"] = bounds
        entry["cleanup_style"] = dict(clear_transparent_bg=False, ink="light")
        styles[key] = dict(text_rgba=list(inks), font_weight=680, align="left", max_font_size=53,
                           halo={"alpha": 0}, blend="normal")
        files.append(dict(image_id=key, path=path.relative_to(output).as_posix(), sha256=sha(path),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    save_manifest(output, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                               entries=entries, files=files, seed_manifest_sha256=sha(manifest_path)))
    (output / "draw_styles.json").write_text(json.dumps(styles, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cleanup(args.seed, args.output)
