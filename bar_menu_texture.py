"""Repair individually printed elements on the bar door atlas."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

IMAGE_ID = "8fd7a627c1dca0557f18d225e1c405980a8ecd7486e01f5b8bef8d46274fc314"
ORIGINAL = PROJECT / "ImageText/work/images" / f"{IMAGE_ID}.png"
LIGHT_INK = {7, 8, 9, 13, 14, 45, 46, 47, 48}
BREWERY = {45, 46, 47, 48}
DRINK_BOXES = {
    35: (900, 1760, 977, 1776), 36: (900, 1774, 961, 1791),
    37: (900, 1788, 973, 1805), 38: (900, 1802, 965, 1819),
}


def brewery_mask(row, box, rgb):
    x1, y1, x2, y2 = box
    y, x = np.ogrid[y1:y2, x1:x2]
    radius = np.sqrt(((x - 1236) / 87.5) ** 2 + ((y - 290) / 86) ** 2)
    if row == 45:
        return (radius >= .65) & (radius <= .918)
    lit = rgb[:, :, 1] > 149
    allowed = (radius < .924) if row != 47 else np.ones_like(lit)
    if row == 47:
        # The bottom of the beer glass and the right rim sit near the script.
        glass = ((x > 1221) & (x < 1242) & (y < 322))
        outside_word = ((x > 1292) & (y < 324)) | ((x < 1174) & (y > 350))
        allowed &= ~glass & ~outside_word
    selected = cv2.dilate((lit & allowed).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return selected & allowed


def menu_mask(row, rgb, rect):
    intensity = rgb[:, :, 1]
    y1 = rect[1]
    if row in LIGHT_INK:
        ink = intensity > (119 if row == 13 else 91)
    elif row == 6:
        ink = intensity < 107
        y, x = np.ogrid[y1:rect[3], rect[0]:rect[2]]
        # Preserve the engraved outline of the spoon and the plaque frame.
        ink &= ((y > 1462) | ((x > 951) & (x < 987)))
    else:
        threshold = 144 if row in DRINK_BOXES else (118 if row < 31 else 120)
        ink = intensity < threshold
    padding = 3 if row in {6, 12, 13, 14} else 2
    return cv2.dilate(ink.astype(np.uint8), np.ones((2 * padding + 1, 2 * padding + 1), np.uint8)).astype(bool)


def repair(region, mask, donor, exhibit):
    clean = (~mask).astype(np.float32)
    low = cv2.GaussianBlur(region.astype(np.float32) * clean[:, :, None], (39, 13), 9, sigmaY=3)
    coverage = cv2.GaussianBlur(clean, (39, 13), 9, sigmaY=3)
    local = low / np.maximum(coverage, .001)[:, :, None]
    backdrop = np.where(coverage[:, :, None] >= .14, local, donor)
    fine = donor.astype(np.float32) - cv2.GaussianBlur(donor.astype(np.float32), (7, 7), 1.5)
    if exhibit:
        backdrop = .30 * backdrop + .70 * donor
    return (backdrop + .48 * fine).clip(0, 255).astype(np.uint8)


def cleanup(clean, out):
    path = clean / "IMAGE_PATCH_MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    item, = (row for row in manifest["files"] if row["image_id"] == IMAGE_ID)
    previous = clean / item["path"]
    if sha(previous) != item["sha256"]:
        raise ValueError("Previous cleanup pixels changed.")
    original = Image.open(ORIGINAL).convert("RGBA")
    if original.size != (2048, 2048) or pixel_hash(original) != IMAGE_ID:
        raise ValueError("Unexpected source bar atlas")
    source = np.asarray(original)
    altered = np.array(original)
    prior = np.array(Image.open(previous).convert("RGBA"))
    entries = [e for e in manifest["entries"] if e["image_id"] == IMAGE_ID]
    mask_image = np.zeros((2048, 2048), dtype=np.uint8)
    for entry in entries:
        row = entry["csv_row"]
        x1, y1, x2, y2 = [round(value) for value in entry["box"]]
        if row == 6:
            x1, y1, x2 = 911, 1440, 1037
        if row in DRINK_BOXES:
            x1, y1, x2, y2 = DRINK_BOXES[row]
        if row == 45:
            x1, y1, x2, y2 = 1180, 203, 1287, 235
        rect = (x1, y1, x2, y2)
        rgb = source[y1:y2, x1:x2, :3]
        mask = brewery_mask(row, rect, rgb) if row in BREWERY else menu_mask(row, rgb, rect)
        revised = repair(rgb, mask, prior[y1:y2, x1:x2, :3], row in BREWERY)
        if row == 45:
            donor = source[270:286, 1174:1194, :3]
            paper = np.median(donor, axis=(0, 1))
            noise = np.tile(donor.astype(np.float32) - cv2.GaussianBlur(donor.astype(np.float32),
                            (5, 5), 1.15), (3, 6, 1))
            revised = (paper + noise[:y2-y1, :x2-x1] * .74).clip(0, 255).astype(np.uint8)
        if row in DRINK_BOXES:
            # Sample the original unprinted paper above and below the letters.
            band = source[y1-2:y2+1, x1:x2, :3]
            sample = np.percentile(band, 81, axis=0).astype(np.float32)
            sample = cv2.GaussianBlur(sample[None, :, :], (15, 1), 4)[0]
            grains = source[np.arange(y2-y1)%7+1820, x1:x2, :3].astype(np.float32)
            grain = grains - cv2.GaussianBlur(grains, (7, 3), 1.2)
            revised = (sample[None, :, :] + grain * 0.85).clip(0, 255).astype(np.uint8)
        if row == 47:
            # The logo had been printed over the rim. Continue the surviving
            # edge only where the old painted letters crossed it.
            y, x = np.ogrid[y1:y2, x1:x2]
            ring = np.sqrt(((x - 1236) / 87.5) ** 2 + ((y - 290) / 86) ** 2)
            on_ring = np.abs(ring - .985) < .019
            revised[on_ring] = np.array((235, 210, 173))
            under_glass = (x >= 1218) & (x <= 1249) & (y >= 319) & (y <= 354)
            correction = prior[y1:y2, x1+34:x2+34, :3]
            revised[under_glass] = correction[under_glass]
        altered[y1:y2, x1:x2, :3][mask] = revised[mask]
        mask_image[y1:y2, x1:x2][mask] = 255
        entry["source_box"] = entry["box"]
        entry["box"] = list(rect)
    target = out / "images" / ORIGINAL.name
    target.parent.mkdir(parents=True, exist_ok=False)
    Image.fromarray(altered).save(target)
    mask = out / "menu-erase-mask.png"
    Image.fromarray(mask_image).save(mask)
    record = dict(image_id=IMAGE_ID, path=target.relative_to(out).as_posix(), sha256=sha(target),
                  source=str(ORIGINAL), source_sha256=sha(ORIGINAL), mask=mask.name, mask_sha256=sha(mask))
    save_manifest(out, dict(manifest, files=[record], entries=entries, parent_cleanup_sha256=sha(path)))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa, [IMAGE_ID])
    file = manifest["files"][0]
    original = Image.open(clean / file["path"]).convert("RGBA")
    art = Image.new("RGBA", original.size)
    for entry in manifest["entries"]:
        n = entry["csv_row"]
        label = entry["text"]
        x1, y1, x2, y2 = entry["box"]
        tone = (231, 184, 138) if n in LIGHT_INK else (49, 26, 18)
        if n in BREWERY:
            tone = (238, 210, 168)
        if n == 6:
            draw_word(art, label, (908, 1464, 1039, 1514), tone, 880, tracking=18)
        elif n == 14:
            for i, line in enumerate(label.splitlines()):
                draw_word(art, line, (1079, 1464+i*16, 1159, 1477+i*16), tone, 720)
        elif n == 45:
            draw_word(art, label, (1198, 213, 1274, 229), tone, 680, tracking=11)
        else:
            width = 0
            body = 31 <= n <= 44 or n == 49
            if body:
                width = min(x2-x1-12, len(label)*11)
            margin = 3 if n in BREWERY else 2
            if n == 47:
                y1, y2 = 319, 352
            draw_word(art, label, (x1+margin, y1+margin, x2-margin, y2-margin), tone,
                      865 if n < 15 or n == 47 else 730, minimum_width=width,
                      align="left" if body else "center")
    out.mkdir(exist_ok=False)
    target = out / file["path"]
    target.parent.mkdir()
    original.alpha_composite(art)
    original.save(target)
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=manifest["entries"],
                            files=[dict(image_id=IMAGE_ID, path=file["path"], sha256=sha(target))],
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path, required=True)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.qa:
        draw(args.clean, args.qa, args.output)
    else:
        cleanup(args.clean, args.output)
