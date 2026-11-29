"""Localize repeated carton print, cabinet warnings, and receiver labels."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

# The two receivers share a faceplate, but the secondary meter differs.
COUNTS = {"9043": 2, "9f31": 4, "9767": 25, "d925": 4, "7c02": 4}


def region_mask(patch, key, row):
    red, green = patch[:, :, :2].astype(np.int16).transpose(2, 0, 1)
    if key == "9767":
        paper = np.percentile(green, 82)
        core = (green < paper-16) & (red < 245)
    elif row == 58:
        core = green < 45
    elif row in (59, 60, 61):
        core = green > (32 if row == 59 else 15)
    elif row == 62:
        core = green < 203
    elif row in (29, 51, 52, 53, 54):
        threshold = np.percentile(green, 30) + (22 if row == 29 else 8)
        core = green > threshold
    else:
        core = green < 126
    return cv2.dilate(core.astype(np.uint8), np.ones((3, 3), np.uint8)) != 0


def layout(entry, key):
    row = entry.get("layout_row", entry["csv_row"])
    box = tuple(round(value) for value in entry["box"])
    if key == "9043":
        return {29: (333, 981, 387, 993), 30: (329, 994, 389, 1009)}[row]
    if key == "9f31":
        return {51: (116, 343, 123, 374), 52: (140, 343, 148, 373),
                53: (373, 331, 403, 339), 54: (373, 354, 403, 363)}[row]
    if key in ("d925", "7c02"):
        return {58: (705, 266, 801, 299), 59: (158, 718, 201, 736), 60: (530, 716, 798, 731),
                61: (888, 716, 975, 731), 62: (777, 501, 816, 514)}[row]
    return box


def erase(original, entries, key):
    pixels = np.asarray(original).copy()
    rgb = pixels[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    direct = []
    for entry in entries:
        x1, y1, x2, y2 = layout(entry, key)
        row = entry.get("layout_row", entry["csv_row"])
        crop = rgb[y1:y2, x1:x2]
        ink = region_mask(crop, key, row)
        if key == "9767" and (x1,y1) == (389,786):
            faint = (crop[:,:,0] < 252) & (crop[:,:,1] < 251)
            ink = cv2.dilate(faint.astype(np.uint8),np.ones((3,3),np.uint8)) != 0
        if key == "9043" and row == 29:
            # The dark warning band is printed solid, so use its darkest surviving ink tone.
            tone = np.percentile(crop.reshape(-1, 3), 16, axis=0)
            direct.append(((x1, y1, x2, y2), tone, ink))
        if key == "9f31":
            tone = np.percentile(crop.reshape(-1, 3), 24, axis=0)
            direct.append(((x1, y1, x2, y2), tone, ink))
        mask[y1:y2, x1:x2][ink] = 255
        entry["source_box"] = entry["box"]
        entry["box"] = [x1, y1, x2, y2]
    rgb = cv2.inpaint(rgb, mask, 3.1, cv2.INPAINT_TELEA)
    for (x1, y1, x2, y2), tone, ink in direct:
        rgb[y1:y2, x1:x2][ink] = tone
    if key in ("d925", "7c02"):
        # Rejoin the existing needle along its measured original centerline.
        cv2.line(rgb, (782, 266), (775, 298), (12, 13, 11), 2, cv2.LINE_AA)
    pixels[:, :, :3] = rgb
    return Image.fromarray(pixels), Image.fromarray(mask)


def cleanup(seeds, out, pilot=False, carton_audit=None):
    paths = [seed / "IMAGE_PATCH_MANIFEST.json" for seed in seeds]
    data = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    expected = {"7c02": 5} if pilot else ({"9767": 26} if carton_audit else COUNTS)
    entries = [entry for manifest in data for entry in manifest["entries"] if entry["image_id"][:4] in expected]
    if carton_audit:
        original = next(e for e in entries if e["csv_row"] == 53)
        audit = json.loads(carton_audit.read_text(encoding="utf-8"))["images"][original["image_id"]]
        box = [389, 786, 468, 835]
        if not any(r["text"] == "Premium\nBeer" and [round(n) for n in r["box"]] == box for r in audit["regions"]):
            raise ValueError("Missing visual approval of the extra carton print")
        entries.append(dict(original, box=box, confirmation=audit["package_hash"]))
    if pilot:
        offset = data[0]["approved_inputs"][-1]["row_offset"]
        if {e["csv_row"] for e in entries} != {58, 59, 60, 61, offset+9}:
            raise ValueError("Expected one approved pilot indication with the original faceplate strings")
        for entry in entries:
            if entry["csv_row"] == offset+9:
                entry["layout_row"] = 62
    ids = sorted({entry["image_id"] for entry in entries})
    if {key[:4] for key in ids} != set(expected):
        raise ValueError("Expected the approved carton, cabinet and receiver labels")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for key in ids:
        source = PROJECT / f"ImageText/work/images/{key}.png"
        original = Image.open(source).convert("RGBA")
        selected = [entry for entry in entries if entry["image_id"] == key]
        if pixel_hash(original) != key or len(selected) != expected[key[:4]]:
            raise ValueError(f"Incomplete equipment context {key}: {len(selected)}")
        result, mask = erase(original, selected, key[:4])
        target = out / "images" / source.name
        mask_path = out / f"{key[:8]}-mask.png"
        result.save(target)
        mask.save(mask_path)
        files.append(dict(image_id=key, path=target.relative_to(out).as_posix(), sha256=sha(target),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    for entry in entries:
        entry["translation_group"] = "labels" if pilot else (
            "followup" if entry["image_id"].startswith("9f31") else "expansion")
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=[sha(path) for path in paths]))


def draw_entry(art, entry, key):
    row, label = entry.get("layout_row", entry["csv_row"]), entry["text"]
    x1, y1, x2, y2 = entry["box"]
    if key == "9767":
        tone = (34, 39, 36) if row == 51 else (72, 65, 38)
        if y1 >= 888 or (x1 >= 375 and 715 <= y1 <= 738) or (x1,y1) == (389,786):
            tone = (97, 96, 76) if row == 51 else (135, 126, 69)
        if (x1,y1) == (389,786):
            tone = (191,184,107)
        lines = label.splitlines()
        spacing = (y2-y1) // len(lines)
        for i, line in enumerate(lines):
            draw_word(art, line, (x1+2, y1+2+i*spacing, x2-2, y1+(i+1)*spacing-2), tone, 620,
                      shear=2 if row == 53 else 0, tracking=18)
    elif key == "9f31":
        tone = (116, 157, 107)
        if row in (51, 52):
            temp = Image.new("RGBA", (y2-y1, x2-x1))
            draw_word(temp, label, (1, 1, temp.width-1, temp.height-1), tone, 700, tracking=18)
            art.alpha_composite(temp.transpose(Image.Transpose.ROTATE_270), (x1, y1))
        else:
            draw_word(art, label, (x1+2, y1+1, x2-2, y2-1), tone, 700, tracking=13)
    elif key == "9043":
        if row == 29:
            draw_word(art, label, (x1+3, y1+1, x2-3, y2-1), (178, 150, 24), 780, tracking=26)
        else:
            for i, line in enumerate(label.splitlines()):
                draw_word(art, line, (x1+2, y1+i*5, x2-2, y1+(i+1)*5), (70, 60, 12), 680)
    else:
        settings = {
            58: ((713, 272, 768, 293), (17, 18, 15)),
            59: ((159, 720, 198, 734), (33, 186, 132)),
            60: ((532, 719, 796, 729), (131, 118, 18)),
            61: ((891, 721, 972, 729), (98, 91, 24)),
            62: ((778, 503, 814, 512), (90, 98, 101)),
        }
        box, tone = settings[row]
        draw_word(art, label, box, tone, 735, tracking=0 if row == 60 else 24,
                  minimum_width=226 if row == 60 else 0)


def draw(clean, qa, out, ids, group):
    from staged_patch import check_cleanup

    source = json.loads((clean / "IMAGE_PATCH_MANIFEST.json").read_text(encoding="utf-8"))
    chosen = [file["image_id"] for file in source["files"] if file["image_id"][:4] in ids]
    manifest, snapshot = check_cleanup(clean, qa, chosen)
    if any(entry["translation_group"] != group for entry in manifest["entries"]):
        raise ValueError("Use one formally approved translation CSV per drawing manifest")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for file in manifest["files"]:
        key = file["image_id"]
        original = Image.open(clean / file["path"]).convert("RGBA")
        art = Image.new("RGBA", original.size)
        for entry in manifest["entries"]:
            if entry["image_id"] == key:
                draw_entry(art, entry, key[:4])
        target = out / file["path"]
        original.alpha_composite(art)
        original.save(target)
        files.append(dict(image_id=key, path=file["path"], sha256=sha(target)))
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=manifest["entries"], files=files,
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--seeds", type=Path, nargs="+")
    source.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--carton-audit", type=Path)
    parser.add_argument("--ids", nargs="+", choices=COUNTS)
    parser.add_argument("--group", choices=("expansion", "followup", "labels"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.seeds:
        cleanup(args.seeds, args.output, args.group == "labels", args.carton_audit)
    elif args.qa and args.ids and args.group:
        draw(args.clean, args.qa, args.output, args.ids, args.group)
    else:
        parser.error("--clean requires --qa, --ids, and --group")
