"""Localize small packaging marks on the prop-can atlas, retaining the drips."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

ATLAS = "da671177"


def preserve_paint(rgb):
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    # Opaque pink and yellow drips run across the white print on the can.
    return ((r-g > 32) & (r > 155)) | ((g-b > 38) & (g > 145))


def ink_mask(patch, row, x):
    r, g, b = patch.astype(np.int16).transpose(2, 0, 1)
    if row in (64, 65, 10, 11, 12, 13):
        ink = (patch.max(axis=2) > 117) & (~preserve_paint(patch))
    elif row == 63 and x < 500:
        ink = (r - g > 30) & (r - b > 30)
    elif row == 67:
        ink = (g > 126) & (b > 115)
    else:
        ink = (g < 90) & (b < 82)
    mask = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)) != 0
    if row in (64, 65, 10, 11, 12, 13):
        mask &= ~preserve_paint(patch)
    return mask


def cleanup(seed, audit, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    offset = data["approved_inputs"][-1]["row_offset"]
    entries = [entry for entry in data["entries"] if entry["image_id"].startswith(ATLAS)]
    ids = {entry["image_id"] for entry in entries}
    if len(ids) != 1 or len(entries) != 17:
        raise ValueError(f"Expected approved labels on the can atlas: {len(entries)}")
    image_id = ids.pop()
    visual = json.loads(audit.read_text(encoding="utf-8"))["images"][image_id]
    soda, = (entry for entry in entries if entry["csv_row"] == 67)
    mirrored, = (region for region in visual["regions"] if region["text"] == "Soda" and region["box"][0] > 900)
    if visual["sources"] != soda["sources"] or visual["reviewer_type"] not in ("conversation_agent", "human"):
        raise ValueError("Missing visual evidence for the inverted soda label")
    entries.append(dict(soda, box=mirrored["box"], inverted=True, repeated_label_proof=visual["package_hash"]))
    source = PROJECT / f"ImageText/work/images/{image_id}.png"
    original = Image.open(source).convert("RGBA")
    if pixel_hash(original) != image_id:
        raise ValueError("Can atlas source changed")
    pixels = np.array(original)
    rgb = pixels[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    for entry in entries:
        row = entry["csv_row"]
        row = row-offset if row > offset else row
        entry["layout_row"] = row
        x1, y1, x2, y2 = [round(v) for v in entry["box"]]
        mask[y1:y2, x1:x2][ink_mask(rgb[y1:y2, x1:x2], row, x1)] = 255
    surface = cv2.inpaint(rgb, mask, 3, cv2.INPAINT_TELEA)
    rect = (slice(807, 912), slice(271, 304))
    samples = rgb[807:912, 231:264].astype(np.float32)
    grain = samples - cv2.GaussianBlur(samples, (7, 7), 1.5)
    selected = mask[rect] != 0
    repaired = surface[rect].astype(np.float32) + grain * 0.6
    surface[rect][selected] = repaired.clip(0, 255)[selected].astype(np.uint8)
    pixels[:, :, :3] = surface
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / "images" / source.name
    mask_path = out / "cans-mask.png"
    Image.fromarray(pixels).save(target)
    Image.fromarray(mask).save(mask_path)
    files = [dict(image_id=image_id, path=target.relative_to(out).as_posix(), sha256=sha(target),
                  source=str(source), source_sha256=sha(source), mask=mask_path.name, mask_sha256=sha(mask_path))]
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=sha(path),
                            repeated_label_audit_sha256=sha(audit)))


def print_label(art, original, entry):
    row = entry["layout_row"]
    label = entry["text"]
    x1, y1, x2, y2 = [round(v) for v in entry["box"]]
    rotated = row == 63 or ((row in (64, 65, 10, 12)) and x2-x1 < y2-y1)
    ink = (226, 225, 214)
    if row == 63:
        ink = (167, 22, 18) if x1 < 500 else (63, 31, 15)
    elif row in (62, 66):
        ink = (50, 44, 29)
    size = (y2-y1, x2-x1) if rotated else (x2-x1, y2-y1)
    tile = Image.new("RGBA", size)
    lines = label.splitlines()
    for i, line in enumerate(lines):
        y_min = round(i*tile.height/len(lines))+1
        y_max = round((i+1)*tile.height/len(lines))-1
        draw_word(tile, line, (1, y_min, tile.width-1, y_max), ink, 790 if row in (63, 64, 65) else 620)
    if rotated:
        tile = tile.transpose(Image.Transpose.ROTATE_90 if row == 63 else Image.Transpose.ROTATE_270)
    if row == 66 or entry.get("inverted"):
        tile = tile.transpose(Image.Transpose.ROTATE_180)
    if row in (64, 65, 10, 11, 12, 13):
        pixels = np.asarray(tile).copy()
        underlying = np.asarray(original.crop((x1, y1, x2, y2)))[:, :, :3]
        pixels[:, :, 3][preserve_paint(underlying)] = 0
        tile = Image.fromarray(pixels)
    art.alpha_composite(tile, (x1, y1))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa)
    file = manifest["files"][0]
    original = Image.open(clean / file["path"]).convert("RGBA")
    art = Image.new("RGBA", original.size)
    for entry in manifest["entries"]:
        print_label(art, original, entry)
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
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.seed and args.audit:
        cleanup(args.seed, args.audit, args.output)
    elif args.clean and args.qa:
        draw(args.clean, args.qa, args.output)
    else:
        parser.error("Supply --seed and --audit or --clean and --qa")
