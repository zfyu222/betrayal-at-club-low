"""Localize the lettering on scene signs and the illustrated coffin advertisement."""
import argparse
import json
from pathlib import Path
import textwrap

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest

SERVICE_BOXES = [(220, 82, 774, 224), (157, 255, 844, 397), (78, 429, 926, 571)]
STUDIO_BOXES = {17: (1004, 3228, 3088, 3504), 50: (1320, 3590, 2778, 3720)}
POSTER_BOXES = {
    43: (88, 12, 947, 62), 44: (155, 228, 887, 262), 45: (63, 266, 991, 314),
    46: (61, 320, 996, 376), 47: (420, 406, 958, 434), 48: (199, 435, 820, 491),
}
TANK_BOXES = {12: (860, 938, 1318, 967), 13: (558, 1113, 1059, 1139)}
PREFIXES = {"b402": 1, "4a6b": 2, "1eb0": 6, "1f0b": 2}


def ink_mask(source, box, limit, extension):
    x1, y1, x2, y2 = box
    crop = source[y1:y2, x1:x2, :3].max(axis=2)
    ink = (crop < limit).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (extension, extension))
    return cv2.dilate(ink, kernel)


def repair_weathered_sign(rgb, mask):
    low_frequency = cv2.GaussianBlur(rgb.astype(np.float32), (0, 0), 4.0)
    texture = rgb.astype(np.float32) - low_frequency
    donor_rows = np.arange(rgb.shape[0])
    for y1, y2, guide in [(82, 224, 238), (255, 397, 245), (429, 571, 595)]:
        offset = np.arange(y2-y1) % 24 - 12
        donor_rows[y1:y2] = guide + offset
    selected = mask != 0
    mixed = rgb.astype(np.float32) * 0.33 + low_frequency * 0.67 + texture[donor_rows] * 0.82
    rgb[selected] = mixed[selected].clip(0, 255).astype(np.uint8)


def erase(image, prefix, entries):
    original = np.array(image)
    rgb = original[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    if prefix == "b402":
        regions, threshold, dilation = SERVICE_BOXES, 38, 11
    elif prefix == "4a6b":
        regions, threshold, dilation = list(STUDIO_BOXES.values()), 175, 13
    elif prefix == "1eb0":
        regions, threshold, dilation = list(POSTER_BOXES.values()), 250, 3
    else:
        regions, threshold, dilation = list(TANK_BOXES.values()), 70, 5
    for x1, y1, x2, y2 in regions:
        if prefix == "1f0b":
            patch = original[y1:y2, x1:x2, :3]
            ink = (patch[:, :, 1] < 46).astype(np.uint8)
            mask[y1:y2, x1:x2] = cv2.dilate(ink, np.ones((3, 3), dtype=np.uint8)) * 255
        else:
            mask[y1:y2, x1:x2] = ink_mask(original, (x1, y1, x2, y2), threshold, dilation)
    if prefix == "1eb0":
        # The surviving paper tone is sampled above the first line.
        rgb[mask != 0] = np.median(rgb[1:9], axis=(0, 1))
    elif prefix == "4a6b":
        for x1, y1, x2, y2 in regions:
            crop = rgb[y1:y2, x1:x2]
            selected = mask[y1:y2, x1:x2] != 0
            support = rgb[y1:y2, x1-22:x1-9]
            backdrop = np.median(support, axis=1)
            crop[selected] = np.broadcast_to(backdrop[:, None, :], crop.shape)[selected]
    else:
        rgb = cv2.inpaint(rgb, mask, 5, cv2.INPAINT_TELEA)
        if prefix == "b402":
            repair_weathered_sign(rgb, mask)
    original[:, :, :3] = rgb
    for entry in entries:
        row = entry["csv_row"]
        entry["source_box"] = entry["box"]
        entry["box"] = list({
            "b402": {row: (78, 82, 926, 571)},
            "4a6b": {17: (962, 2908, 3158, 3515), 50: STUDIO_BOXES[50]},
            "1eb0": POSTER_BOXES,
            "1f0b": TANK_BOXES,
        }[prefix][row])
    return Image.fromarray(original), Image.fromarray(mask)


def cleanup(seed, output, prefixes=PREFIXES):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    entries = [e for e in manifest["entries"] if e["image_id"][:4] in prefixes]
    ids = sorted({e["image_id"] for e in entries})
    for prefix in prefixes:
        count = PREFIXES[prefix]
        matches = [e for e in entries if e["image_id"].startswith(prefix)]
        if len(matches) != count or len({e["image_id"] for e in matches}) != 1:
            raise ValueError(f"Unexpected source entries for {prefix}")
    (output / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for key in ids:
        source = PROJECT / "ImageText/work/images" / f"{key}.png"
        original = Image.open(source).convert("RGBA")
        if pixel_hash(original) != key:
            raise ValueError(f"Unexpected original texture {key}")
        edited, mask = erase(original, key[:4], [e for e in entries if e["image_id"] == key])
        target = output / "images" / source.name
        mask_path = output / f"{key[:8]}-mask.png"
        edited.save(target)
        mask.save(mask_path)
        files.append(dict(image_id=key, path=target.relative_to(output).as_posix(), sha256=sha(target),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    save_manifest(output, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                               entries=entries, files=files, seed_manifest_sha256=sha(path)))


def draw_word(art, text, box, color, weight, shear=0, tracking=0, minimum_width=0, align="center",
              font_path=FONT):
    x1, y1, x2, y2 = box
    font = ImageFont.truetype(str(font_path), 96)
    font.set_variation_by_axes([weight])
    canvas = Image.new("L", (max(96, len(text) * (100+tracking)), 150))
    brush = ImageDraw.Draw(canvas)
    if tracking:
        for i, glyph in enumerate(text):
            brush.text((i*(96+tracking), 8), glyph, font=font, fill=255)
    else:
        brush.text((0, 8), text, font=font, fill=255)
    glyphs = canvas.crop(canvas.getbbox())
    height = y2-y1
    width = min(x2-x1, max(minimum_width, round(glyphs.width * height / glyphs.height * 1.08)))
    glyphs = glyphs.resize((width, height), Image.Resampling.LANCZOS)
    if shear:
        glyphs = glyphs.transform((width + 2*shear, height), Image.Transform.AFFINE,
                                  (1, shear / height, -shear, 0, 1, 0),
                                  resample=Image.Resampling.BICUBIC)
    ink = Image.new("RGBA", glyphs.size, color)
    ink.putalpha(glyphs)
    left = x1 if align == "left" else (x1+x2-glyphs.width)//2
    art.alpha_composite(ink, (left, y1))


def draw_entry(art, entry, prefix):
    row = entry["csv_row"]
    label = entry["text"]
    x1, y1, x2, y2 = entry["box"]
    lines = label.splitlines()
    if prefix == "4a6b":
        if row == 17:
            if lines[0] != "Cosmo D":
                raise ValueError("The retained studio wordmark no longer matches the approved text")
            draw_word(art, lines[1], (985, 3241, 3110, 3484), (4, 11, 9), 900, tracking=72)
        else:
            draw_word(art, label, (1235, 3608, 2860, 3695), (4, 11, 9), 830)
        return
    if prefix == "b402":
        tops = (94, 268, 443)
        for top, line in zip(tops, lines, strict=True):
            draw_word(art, line, (105, top, 919, top+113), (10, 10, 10), 750)
        return
    if prefix == "1f0b":
        draw_word(art, label, (x1+12, y1+4, x2-18, y2-3), (34, 14, 2), 890, 8,
                  minimum_width=330 if row == 12 else 448)
        return
    if row == 46:
        lines = textwrap.wrap(label, 37)
        for i in range(1, len(lines)):
            if lines[i][0] in "，。！）":
                lines[i-1] += lines[i][0]
                lines[i] = lines[i][1:]
    if row == 48:
        # Keep the approved address intact while moving its line break before the city name.
        lines = label.replace("\n", "").split("，", 1)
        lines[0] += "，"
    height = (y2-y1)//len(lines)
    for i, line in enumerate(lines):
        draw_word(art, line, (x1+3, y1+i*height+2, x2-3, y1+(i+1)*height-3),
                  (19, 17, 16), 890 if row in (43, 45) else 640, 7 if row == 43 else 0)


def draw(clean, qa, out, prefixes):
    from staged_patch import check_cleanup

    data = json.loads((clean / "IMAGE_PATCH_MANIFEST.json").read_text(encoding="utf-8"))
    ids = [file["image_id"] for file in data["files"] if file["image_id"][:4] in prefixes]
    manifest, snapshot = check_cleanup(clean, qa, ids)
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    entries = [entry for entry in manifest["entries"] if entry["image_id"] in ids]
    for file in manifest["files"]:
        key = file["image_id"]
        if key not in ids:
            continue
        image = Image.open(clean / file["path"]).convert("RGBA")
        art = Image.new("RGBA", image.size)
        for entry in entries:
            if entry["image_id"] == key:
                draw_entry(art, entry, key[:4])
        image.alpha_composite(art)
        target = out / file["path"]
        image.save(target)
        files.append(dict(image_id=key, path=file["path"], sha256=sha(target)))
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=entries, files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed", type=Path)
    route.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ids", nargs="+", choices=PREFIXES, default=list(PREFIXES))
    args = parser.parse_args()
    if args.seed:
        cleanup(args.seed, args.output, args.ids)
    elif args.qa:
        draw(args.clean, args.qa, args.output, args.ids)
    else:
        parser.error("--clean requires --qa")
