"""Localize beverage and condiment text on the bottle-label atlas."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

ATLAS = "91c82de0"
BASE_ROWS = set(range(5, 20)) - {8}
ADDITIONS = {5: 25, 6: 26, 7: 27, 8: 28}
BOUNDS = {
    5: (82, 630, 184, 723), 7: (488, 738, 530, 758), 9: (456, 1355, 562, 1379),
    10: (463, 1428, 554, 1478), 11: (462, 1482, 554, 1582),
    12: (849, 1516, 949, 1638), 13: (1225, 1454, 1325, 1567),
    14: (106, 1843, 185, 1942), 15: (464, 1713, 537, 1744), 16: (473, 1843, 550, 1874),
    17: (470, 1918, 550, 1978), 18: (880, 1723, 925, 1924), 19: (1228, 1802, 1314, 1905),
}

COLORS = {
    5: (224, 217, 183), 6: (240, 228, 193), 7: (236, 222, 187), 9: (39, 51, 89),
    10: (186, 52, 19), 11: (61, 39, 24), 12: (61, 52, 35), 13: (199, 69, 29),
    14: (51, 61, 35), 15: (131, 44, 22), 16: (71, 28, 19), 17: (95, 51, 17),
    18: (90, 32, 28), 19: (60, 57, 42), 25: (233, 222, 185), 26: (236, 225, 193),
    27: (160, 83, 48), 28: (52, 61, 27),
}


def select_ink(patch, box, row):
    r, g, b = patch.astype(np.int16).transpose(2, 0, 1)
    if row == 5:
        x1, y1, x2, y2 = box
        y, x = np.ogrid[y1:y2, x1:x2]
        small_title = (x >= 99) & (x < 164) & (y >= 636) & (y <= 662)
        large_title = (x >= 86) & (x <= 180) & (y >= 684-.25*(x-86)) & (y <= 725-.24*(x-86))
        ink = (g > 99) & (r > 112) & (small_title | large_title)
    elif row in (6, 7, 25, 26):
        ink = (g > 98) & (r > 104)
    elif row == 9:
        ink = (r < 178) & (g < 168)
    elif row == 10:
        ink = (r > 143) & (b < 167)
    elif row == 11:
        ink = ((g < 49) & (r < 135)) | ((r > 181) & (g > 131))
    elif row in (13, 27):
        ink = (r-g > 43) & (g < 148)
    elif row == 14:
        x1, y1, x2, y2 = box
        y, x = np.ogrid[y1:y2, x1:x2]
        stylized_lines = (((y >= 1848) & (y < 1897)) | ((y >= 1901) & (y < 1939))) & (x < 182)
        local = cv2.GaussianBlur(g.astype(np.float32), (13, 11), 3.2)
        ink = ((g < 70) | ((g-local > 18) & (r > 105))) & stylized_lines
    elif row == 16:
        ink = (g < 52) & (r < 139)
    elif row == 18:
        local = cv2.GaussianBlur(r.astype(np.float32), (11, 13), 3.3)
        ink = (r < 160) | ((local-r > 8) & (r < 187))
    else:
        local = cv2.GaussianBlur(g.astype(np.float32), (13, 9), 3.2)
        ink = (local-g > 13) & (g < 155)
    return cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)) * 255


def cleanup(seed, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    offset = data["approved_inputs"][-1]["row_offset"]
    names = {offset+ordinal: number for ordinal, number in ADDITIONS.items()}
    entries = [entry for entry in data["entries"] if entry["image_id"].startswith(ATLAS)]
    expected = BASE_ROWS | names.keys()
    ids = {entry["image_id"] for entry in entries}
    if len(ids) != 1 or len(entries) != len(expected) or {entry["csv_row"] for entry in entries} != expected:
        raise ValueError("Expected the approved bottle labels")
    image_id = ids.pop()
    source = PROJECT / f"ImageText/work/images/{image_id}.png"
    original = Image.open(source).convert("RGBA")
    if pixel_hash(original) != image_id:
        raise ValueError("Bottle atlas source changed")
    pixels = np.asarray(original).copy()
    rgb = pixels[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    for entry in entries:
        position = entry["csv_row"]
        row = names.get(position, position)
        entry["layout_row"] = row
        box = BOUNDS.get(row, tuple(round(v) for v in entry["box"]))
        x1, y1, x2, y2 = box
        patch = rgb[y1:y2, x1:x2]
        mask[y1:y2, x1:x2] |= select_ink(patch, box, row)
        entry["source_box"] = entry["box"]
        entry["box"] = list(box)
    fixed = cv2.inpaint(rgb, mask, 4, cv2.INPAINT_TELEA)
    x1, y1, x2, y2 = BOUNDS[10]
    patch = rgb[y1:y2, x1:x2]
    paper = (patch[:, :, 0] > 176) & (patch[:, :, 1] > 166) & (patch[:, :, 2] > 166)
    cream = np.median(patch[paper], axis=0)
    fixed[y1:y2, x1:x2][mask[y1:y2, x1:x2] != 0] = cream
    x1, y1, x2, y2 = BOUNDS[18]
    top = np.median(rgb[1707:1721, x1:x2], axis=0)
    bottom = np.median(rgb[1930:1944, x1:x2], axis=0)
    vertical = np.linspace(0, 1, y2-y1)[:, None, None]
    gradient = top[None, :, :] * (1-vertical) + bottom[None, :, :] * vertical
    where = mask[y1:y2, x1:x2] != 0
    fixed[y1:y2, x1:x2][where] = gradient[where]
    pixels[:, :, :3] = fixed
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / "images" / source.name
    mask_path = out / "bottles-mask.png"
    Image.fromarray(pixels).save(target)
    Image.fromarray(mask).save(mask_path)
    files = [dict(image_id=image_id, path=target.relative_to(out).as_posix(), sha256=sha(target),
                  source=str(source), source_sha256=sha(source), mask=mask_path.name, mask_sha256=sha(mask_path))]
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=sha(path)))


def draw_caption(art, entry):
    n = entry["layout_row"]
    text = entry["text"]
    x1, y1, x2, y2 = entry["box"]
    lines = text.splitlines()
    spacing = (y2-y1) / len(lines)
    if n == 18:
        top = (y1+y2)//2 - 32
        draw_word(art, text, (x1+3, top, x2-3, top+56), COLORS[n], 650, shear=2)
        return
    for i, line in enumerate(lines):
        pad = max(1, round(spacing*.12))
        top = round(y1+i*spacing)+pad
        bottom = round(y1+(i+1)*spacing)-pad
        shade = (218, 166, 50) if n == 11 and i in (0, 2) else COLORS[n]
        draw_word(art, line, (x1+3, top, x2-3, bottom), shade,
                  760 if n in (6, 10, 13) else 665, shear=3 if n in (12, 19) else 0)


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa)
    file = manifest["files"][0]
    original = Image.open(clean / file["path"]).convert("RGBA")
    art = Image.new("RGBA", original.size)
    for entry in manifest["entries"]:
        draw_caption(art, entry)
    original.alpha_composite(art)
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / file["path"]
    original.save(target)
    files = [dict(image_id=file["image_id"], path=file["path"], sha256=sha(target))]
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=manifest["entries"], files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed", type=Path)
    route.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.seed:
        cleanup(args.seed, args.output)
    elif args.qa:
        draw(args.clean, args.qa, args.output)
    else:
        parser.error("--clean requires --qa")
