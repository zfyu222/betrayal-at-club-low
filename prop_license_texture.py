"""Localize the printed fields on the game's redacted license prop."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

LICENSE = "2741f7de"
HEADING_FONT = FONT.with_name("NotoSerifSC-variable.ttf")


def erase(image, entries):
    pixels = np.asarray(image).copy()
    rgb = pixels[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    for entry in entries:
        row = entry["layout_row"]
        x1, y1, x2, y2 = [round(v) for v in entry["box"]]
        patch = rgb[y1:y2, x1:x2].astype(np.int16)
        red, green, blue = patch.transpose(2, 0, 1)
        if row == 22:
            ink = (red < 157) & (green < 158)
        elif row in (24, 25, 32):
            ink = (red - green > 36) & (green < 158)
        elif row in (2, 3, 4):
            backdrop = cv2.morphologyEx(green.astype(np.uint8), cv2.MORPH_CLOSE,
                                        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 13)))
            ink = ((backdrop.astype(np.int16) - green) > 7) & (red - green < 43)
        else:
            ink = (green < 162) & (red < 210)
        dilation = 13 if row == 22 else 7
        ink = cv2.dilate(ink.astype(np.uint8), np.ones((dilation, dilation), dtype=np.uint8))
        mask[y1:y2, x1:x2] = ink * 255
    pixels[:, :, :3] = cv2.inpaint(rgb, mask, 9, cv2.INPAINT_TELEA)
    return Image.fromarray(pixels), Image.fromarray(mask)


def cleanup(seed, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    seed_manifest = json.loads(path.read_text(encoding="utf-8"))
    offset = seed_manifest["approved_inputs"][-1]["row_offset"]
    earlier = set(range(22, 33))
    supplements = {offset+n: n for n in (2, 3, 4)}
    entries = [e for e in seed_manifest["entries"] if e["image_id"].startswith(LICENSE)]
    ids = {e["image_id"] for e in entries}
    expected = earlier | supplements.keys()
    if len(ids) != 1 or len(entries) != len(expected) or {e["csv_row"] for e in entries} != expected:
        raise ValueError("Expected the approved license prop fields and corrections")
    for entry in entries:
        number = entry["csv_row"]
        entry["layout_row"] = supplements.get(number, number)
        if entry["layout_row"] == 4:
            # The category abbreviation lies just to the right of the value of Sex.
            entry["source_box"] = entry["box"]
            entry["box"] = [1157, 845, 1217, 888]
    key = ids.pop()
    source = PROJECT / f"ImageText/work/images/{key}.png"
    original = Image.open(source).convert("RGBA")
    if pixel_hash(original) != key:
        raise ValueError("License prop artwork changed")
    result, mask = erase(original, entries)
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / "images" / source.name
    mask_path = out / "license-mask.png"
    result.save(target)
    mask.save(mask_path)
    files = [dict(image_id=key, path=target.relative_to(out).as_posix(), sha256=sha(target),
                  source=str(source), source_sha256=sha(source), mask=mask_path.name, mask_sha256=sha(mask_path))]
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=sha(path)))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa)
    file = manifest["files"][0]
    original = Image.open(clean / file["path"]).convert("RGBA")
    ink = Image.new("RGBA", original.size)
    for entry in manifest["entries"]:
        row = entry["layout_row"]
        x1, y1, x2, y2 = [round(v) for v in entry["box"]]
        if row == 22:
            draw_word(ink, entry["text"], (x1+8, y1+3, x2-8, y2-5), (43, 67, 64), 880,
                      tracking=54, minimum_width=940, font_path=HEADING_FONT)
        elif row in (24, 25, 32):
            draw_word(ink, entry["text"], (x1+9, y1+7, x2-7, y2-7), (132, 70, 39), 570,
                      tracking=12, align="left")
        elif row == 2:
            for i, line in enumerate(entry["text"].splitlines()):
                draw_word(ink, line, (x1+7, y1+5+i*31, x2-9, y1+25+i*31), (129, 108, 67), 570,
                          align="left")
        else:
            draw_word(ink, entry["text"], (x1+9, y1+8, x2-10, y2-8), (93, 75, 44), 585,
                      tracking=18, align="center" if row == 23 else "left")
    original.alpha_composite(ink)
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / file["path"]
    original.save(target)
    files = [dict(image_id=file["image_id"], path=file["path"], sha256=sha(target))]
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=manifest["entries"], files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT),
                            heading_font_sha256=sha(HEADING_FONT)))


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
