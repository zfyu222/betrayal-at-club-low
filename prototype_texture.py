"""Replace the lettering of the prototype card while retaining its CRT texture."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha

IMAGE_ID = "33437b246e40639b2b95bac574825f33e5f6c866ebd91cfd5a3f7aa57221a343"
ORIGINAL = PROJECT / "ImageText/work/images" / f"{IMAGE_ID}.png"
FONT = PROJECT.parents[1] / "Tools/Fonts/NotoSC/NotoSansSC-variable.ttf"


def cleanup(seed, out):
    image = Image.open(ORIGINAL).convert("RGBA")
    if pixel_hash(image) != IMAGE_ID or image.size != (1920, 1080):
        raise ValueError("Unexpected source texture")
    entries = [e for e in json.loads(seed.read_text(encoding="utf-8"))["entries"] if e["image_id"] == IMAGE_ID]
    if [e["text"] for e in entries] != ["测试压片", "错峰城故事", "RPG原型"]:
        raise ValueError("Layout requires the confirmed prototype text")
    pixels = np.array(image)
    mask = np.zeros(pixels.shape[:2], dtype=np.uint8)
    # Match local brightness using horizontal samples so the CRT scanlines
    # keep their intensity. Recover the fine grain from clean donor columns.
    regions = [
        ((568, 97, 1374, 171), lambda r, g, b: (np.minimum(np.minimum(r, g), b) > 25), 9, (434, 547)),
        ((611, 265, 1310, 855), lambda r, g, b: ((r > 178) & (r - b > 77))
         | ((g > 132) & (g - b > 72) & (r > 144)), 15, (175, 413)),
        ((670, 922, 1254, 1010), lambda r, g, b: ((r + g + b) > 480) &
         (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) < 73), 9, (248, 494)),
    ]
    for box, select, width, donor_range in regions:
        x1, y1, x2, y2 = box
        rgb = pixels[y1:y2, x1:x2, :3].astype(np.int16)
        erase = cv2.dilate(select(*np.moveaxis(rgb, -1, 0)).astype(np.uint8),
                           np.ones((width, width), np.uint8)).astype(bool)
        clean = (~erase).astype(np.float32)
        colors = rgb.astype(np.float32) * clean[:, :, None]
        local = cv2.GaussianBlur(colors, (441, 5), 99, sigmaY=.8)
        coverage = cv2.GaussianBlur(clean, (441, 5), 99, sigmaY=.8)
        mean = local / np.maximum(coverage, .001)[:, :, None]
        sparse = coverage < .015
        if sparse.any():
            wide = cv2.GaussianBlur(colors, (441, 17), 99, sigmaY=4)
            wide_coverage = cv2.GaussianBlur(clean, (441, 17), 99, sigmaY=4)
            mean[sparse] = wide[sparse] / np.maximum(wide_coverage[sparse], .001)[:, None]
        donor = pixels[y1:y2, donor_range[0]:donor_range[1], :3].astype(np.float32)
        grain = donor - cv2.GaussianBlur(donor, (21, 1), 5)
        grain = grain[:, np.arange(x2 - x1) % grain.shape[1]]
        repaired = (mean + grain).clip(0, 255).astype(np.uint8)
        pixels[y1:y2, x1:x2, :3][erase] = repaired[erase]
        mask[y1:y2, x1:x2][erase] = 255
    path = out / "images" / ORIGINAL.name
    path.parent.mkdir(parents=True, exist_ok=False)
    Image.fromarray(pixels).save(path)
    mask_path = out / "erase-mask.png"
    Image.fromarray(mask).save(mask_path)
    files = [dict(image_id=IMAGE_ID, path=path.relative_to(out).as_posix(), sha256=sha(path),
                  source=str(ORIGINAL), source_sha256=sha(ORIGINAL), mask=mask_path.name, mask_sha256=sha(mask_path))]
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            seed_manifest_sha256=sha(seed), entries=entries, files=files))


def label(layer, text, center, size, weight, fill, outlines=()):
    font = ImageFont.truetype(str(FONT), size)
    font.set_variation_by_axes([weight])
    painter = ImageDraw.Draw(layer)
    if not outlines:
        painter.text(center, text, font=font, fill=fill, anchor="mm")
        return
    step = size * 1.09
    for dx, dy, width, color in (*outlines, (0, 0, 0, fill)):
        for index, char in enumerate(text):
            x = center[0] + step * (index - (len(text) - 1) / 2)
            painter.text((x + dx, center[1] + dy), char, font=font, fill=color,
                         stroke_width=width, stroke_fill=color, anchor="mm")


def draw(clean, qa, out):
    from staged_patch import check_cleanup
    manifest, snapshot = check_cleanup(clean, qa, [IMAGE_ID])
    entries = manifest["entries"]
    image = Image.open(clean / manifest["files"][0]["path"]).convert("RGBA")
    layer = Image.new("RGBA", image.size)
    label(layer, entries[0]["text"], (960, 128), 75, 900, (158, 154, 149, 240))
    title = entries[1]["text"]
    outline = ((-17, 18, 13, (111, 194, 68, 210)), (-12, 12, 11, (255, 199, 20, 242)),
               (-7, 7, 7, (255, 134, 9, 255)))
    label(layer, title[:3], (922, 431), 165, 890, (255, 30, 3, 255), outline)
    label(layer, title[3:], (1004, 664), 215, 890, (255, 30, 3, 255), outline)
    label(layer, entries[2]["text"], (961, 967), 70, 540, (193, 194, 187, 198))
    image.alpha_composite(layer)
    path = out / "images" / ORIGINAL.name
    path.parent.mkdir(parents=True, exist_ok=False)
    image.save(path)
    files = [dict(image_id=IMAGE_ID, path=path.relative_to(out).as_posix(), sha256=sha(path))]
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=entries, files=files, cleanup_qa_snapshot=snapshot["snapshot_hash"],
                            font_sha256=sha(FONT)))


def save_manifest(out, data):
    (out / "IMAGE_PATCH_MANIFEST.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")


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
