"""Localize the score graphic and curved record-label inscription."""
import argparse
import json
import math
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

SCORE = "4e30"
RECORD = "9b49"
BOXES = {
    2: (95, 410, 151, 420), 3: (111, 424, 196, 442), 4: (111, 447, 161, 465),
    20: (175, 510, 293, 531), 21: (49, 469, 110, 481), 22: (36, 425, 152, 536),
}
RECORD_CENTER = (78, 498)
FRACTION_FONT = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/Dengb.ttf"


def remove_letters(image, entries):
    pixels = np.asarray(image).copy()
    rgb = pixels[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    for entry in entries:
        row = entry["csv_row"]
        box = BOXES[row]
        x1, y1, x2, y2 = box
        patch = rgb[y1:y2, x1:x2].astype(np.int16)
        red, green, blue = patch.transpose(2, 0, 1)
        if row in (2, 3, 4):
            # Interpolate the panel's horizontal illumination over the glyph area.
            anchors = rgb[y1:y2, 220:236]
            right = np.median(anchors, axis=1).astype(np.float32)
            if row == 2:
                left = right + (0, 2, 14)
            else:
                left = right + (0, -19, -32)
            x = (np.arange(x1, x2) - x1) / (222 - x1)
            band = left[:, None, :] * (1-x[None, :, None]) + right[:, None, :] * x[None, :, None]
            if row == 2:
                ink = (red < 130) | ((blue > 43) & (green < 145))
            else:
                delta = patch - band
                ink = (delta[:, :, 0] > 13) | (delta[:, :, 1] > 17)
            alpha = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)) * 255
            mask[y1:y2, x1:x2] = alpha
            rgb[y1:y2, x1:x2][alpha > 0] = band[alpha > 0].clip(0, 255)
        elif row == 20:
            ink = (green > 62) | (red - blue > 100) & (green > 44)
            mask[y1:y2, x1:x2] = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)) * 255
        else:
            ink = (red - blue < 42) & (red < 210) & (blue > 92)
            if row == 22:
                y, x = np.ogrid[y1:y2, x1:x2]
                radius = np.hypot(x-RECORD_CENTER[0], y-RECORD_CENTER[1])
                angle = np.arctan2(y-RECORD_CENTER[1], x-RECORD_CENTER[0])
                arc = (radius >= 54) & (radius < 73) & (angle > -2.19) & (angle < 0.59)
                ink &= arc
            extended = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)) != 0
            patch[extended] = (248, 237, 187)
            rgb[y1:y2, x1:x2] = patch.astype(np.uint8)
            mask[y1:y2, x1:x2][extended] = 255
        entry["source_box"] = entry["box"]
        entry["box"] = list(box)
    if any(entry["csv_row"] == 20 for entry in entries):
        x1, y1, x2, y2 = BOXES[20]
        erase = np.zeros_like(mask)
        erase[y1:y2, x1:x2] = mask[y1:y2, x1:x2]
        rgb = cv2.inpaint(rgb, erase, 3, cv2.INPAINT_TELEA)
    pixels[:, :, :3] = rgb
    return Image.fromarray(pixels), Image.fromarray(mask)


def cleanup(seed, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    entries = [entry for entry in json.loads(path.read_text(encoding="utf-8"))["entries"]
               if entry["image_id"][:4] in (SCORE, RECORD)]
    ids = sorted({entry["image_id"] for entry in entries})
    if len(ids) != 2 or {entry["csv_row"] for entry in entries} != set(BOXES) or len(entries) != len(BOXES):
        raise ValueError("Expected the six approved score and record-label inscriptions")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for key in ids:
        source = PROJECT / f"ImageText/work/images/{key}.png"
        original = Image.open(source).convert("RGBA")
        if pixel_hash(original) != key:
            raise ValueError(f"Unexpected source texture {key}")
        result, mask = remove_letters(original, [e for e in entries if e["image_id"] == key])
        target = out / "images" / source.name
        mask_path = out / f"{key[:8]}-mask.png"
        result.save(target)
        mask.save(mask_path)
        files.append(dict(image_id=key, path=target.relative_to(out).as_posix(), sha256=sha(target),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=sha(path)))


def paint_arc(image, label):
    font = ImageFont.truetype(str(FONT), 11)
    font.set_variation_by_axes([775])
    fraction = ImageFont.truetype(str(FRACTION_FONT), 11)
    fonts = [fraction if glyph == "⅓" else font for glyph in label]
    widths = [face.getlength(glyph) + 2.5 for glyph, face in zip(label, fonts, strict=True)]
    radius = 62
    position = -2.09
    for glyph, width, face in zip(label, widths, fonts, strict=True):
        angle = position + width / (2 * radius)
        tile = Image.new("RGBA", (22, 22))
        ImageDraw.Draw(tile).text((11, 11), glyph, font=face, fill=(46, 81, 139, 255), anchor="mm")
        turn = tile.rotate(-math.degrees(angle) - 90, resample=Image.Resampling.BICUBIC)
        x = round(RECORD_CENTER[0] + radius*math.cos(angle) - turn.width/2)
        y = round(RECORD_CENTER[1] + radius*math.sin(angle) - turn.height/2)
        image.alpha_composite(turn, (x, y))
        position += width / radius


def draw(clean, qa, out, prefix):
    from staged_patch import check_cleanup

    data = json.loads((clean / "IMAGE_PATCH_MANIFEST.json").read_text(encoding="utf-8"))
    ids = [entry["image_id"] for entry in data["files"] if entry["image_id"][:4] in prefix]
    manifest, snapshot = check_cleanup(clean, qa, ids)
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for file in manifest["files"]:
        key = file["image_id"]
        original = Image.open(clean / file["path"]).convert("RGBA")
        art = Image.new("RGBA", original.size)
        for entry in manifest["entries"]:
            if entry["image_id"] != key:
                continue
            row = entry["csv_row"]
            if row == 22:
                paint_arc(art, entry["text"])
                continue
            x1, y1, x2, y2 = {
                2: (98, 411, 148, 418), 3: (112, 425, 191, 440), 4: (113, 448, 158, 462),
                20: (181, 518, 287, 528), 21: (51, 474, 109, 480),
            }[row]
            colors = {2: (48, 54, 16), 20: (178, 128, 69), 21: (54, 75, 105)}
            draw_word(art, entry["text"], (x1, y1, x2, y2), colors.get(row, (235, 239, 236)),
                      625 if row == 20 else 760, minimum_width=48 if row == 3 else 0)
        original.alpha_composite(art)
        target = out / file["path"]
        original.save(target)
        files.append(dict(image_id=key, path=file["path"], sha256=sha(target)))
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=manifest["entries"], files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT),
                            fraction_font_sha256=sha(FRACTION_FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed", type=Path)
    route.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--ids", nargs="+", choices=[SCORE, RECORD], default=[SCORE, RECORD])
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.seed:
        cleanup(args.seed, args.output)
    elif args.qa:
        draw(args.clean, args.qa, args.output, args.ids)
    else:
        parser.error("--clean requires --qa")
