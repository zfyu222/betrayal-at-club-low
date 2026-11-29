"""Replace the DJ poster lettering while retaining the technical drawing and grid."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

POSTER = "ac49732e"
BOXES = {14: (13, 246, 2040, 560), 15: (1350, 794, 1539, 900), 16: (53, 2896, 2032, 4048)}


def recover_grid(rgb, mask, box, support):
    x1, y1, x2, y2 = box
    patch = rgb[y1:y2, x1:x2].copy()
    reference = rgb[support[0]:support[1], x1:x2].astype(np.float32)
    row_levels = np.median(reference, axis=1)
    vertical = np.median(reference - row_levels[:, None, :], axis=0)
    nameplate = y1 > 2000
    if nameplate:
        clear = mask[y1:y2, x1:x2] == 0
        clean_background = np.where(clear[:, :, None], patch.astype(np.float32), np.nan)
        row_level = np.nanmedian(clean_background, axis=1)
        strength = np.clip(row_level[:, 1] / 116, 0.2, 1.3)
        local_profile = np.nanmedian((clean_background - row_level[:, None, :]) / strength[:, None, None], axis=0)
        local_profile = np.where(np.isfinite(local_profile), local_profile, vertical)
        vertical = vertical * .18 + local_profile * .82
    columns = np.arange(x2-x1)
    for row in range(y2-y1):
        gap = mask[y1+row, x1:x2] != 0
        if not gap.any():
            continue
        original = patch[row].astype(np.float32)
        baseline = np.median(original[~gap], axis=0)
        strength = np.clip(baseline[1] / 116, 0.2, 1.3)
        grid = vertical * strength
        flat = (original - grid).clip(baseline-13, baseline+13)
        depth = cv2.GaussianBlur((~gap).astype(np.float32)[None, :], (81, 1), 14)[0]
        smoothed = cv2.GaussianBlur((flat * (~gap)[:, None])[None, :, :], (81, 1), 14)[0]
        valid = depth > .26
        restored = baseline
        if valid.any():
            local = smoothed[valid] / depth[valid, None]
            restored = np.stack([np.interp(columns, columns[valid], local[:, ch]) for ch in range(3)], axis=-1)
        weight = cv2.GaussianBlur(gap.astype(np.float32)[None, :], (11, 1), 1.8)[0]
        mixture = original * (1 - weight[:, None]) + (restored + grid) * weight[:, None]
        patch[row] = mixture.clip(0, 255).astype(np.uint8)
    rgb[y1:y2, x1:x2] = patch


def cleanup(seed, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    entries = [e for e in json.loads(path.read_text(encoding="utf-8"))["entries"]
               if e["image_id"].startswith(POSTER)]
    keys = {e["image_id"] for e in entries}
    if len(keys) != 1 or len(entries) != 3 or {e["csv_row"] for e in entries} != set(BOXES):
        raise ValueError("Expected the three approved blue poster inscriptions")
    key = keys.pop()
    source = PROJECT / f"ImageText/work/images/{key}.png"
    original = Image.open(source).convert("RGBA")
    if original.size != (2048, 4096) or pixel_hash(original) != key:
        raise ValueError("Unexpected poster artwork")
    pixels = np.asarray(original).copy()
    rgb = pixels[:, :, :3].copy()
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    for entry in entries:
        i = entry["csv_row"]
        box = BOXES[i]
        x1, y1, x2, y2 = box
        patch = rgb[y1:y2, x1:x2]
        green = patch[:, :, 1]
        red = patch[:, :, 0]
        if i == 14:
            ink = (red > 38) & (green > 150)
        elif i == 15:
            ink = (red > 35) & (green > 148)
        else:
            ink = (green > 147) & (red > 8)
        span = 11 if i == 16 else 7
        mask[y1:y2, x1:x2] = cv2.dilate(ink.astype(np.uint8), np.ones((span, span), dtype=np.uint8)) * 255
        if i == 15:
            rgb = cv2.inpaint(rgb, mask * (np.arange(rgb.shape[0])[:, None] >= y1)
                              * (np.arange(rgb.shape[0])[:, None] < y2), 6, cv2.INPAINT_TELEA)
        else:
            recover_grid(rgb, mask, box, (124, 234) if i == 14 else (2720, 2840))
        entry["source_box"] = entry["box"]
        entry["box"] = list(box)
    pixels[:, :, :3] = rgb
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / "images" / source.name
    mask_path = out / "poster-mask.png"
    Image.fromarray(pixels).save(target)
    Image.fromarray(mask).save(mask_path)
    files = [dict(image_id=key, path=target.relative_to(out).as_posix(), sha256=sha(target),
                  source=str(source), source_sha256=sha(source), mask=mask_path.name, mask_sha256=sha(mask_path))]
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=sha(path)))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa)
    file = manifest["files"][0]
    rgb = Image.open(clean / file["path"]).convert("RGBA")
    art = Image.new("RGBA", rgb.size)
    labels = {entry["csv_row"]: entry["text"] for entry in manifest["entries"]}
    draw_word(art, labels[14], (56, 262, 1993, 548), (240, 250, 255), 890, tracking=34)
    draw_word(art, labels[15], (1368, 805, 1527, 885), (148, 213, 245), 570)
    first, second = labels[16].splitlines()
    draw_word(art, first, (70, 2920, 1976, 3644), (86, 250, 251), 900, tracking=18)
    draw_word(art, second, (83, 3670, 1970, 4035), (137, 250, 255), 900)
    pixels = np.asarray(art).copy()
    cyan = pixels[2896:4048, :, :3].astype(np.float32)
    backdrop = np.asarray(rgb)[2896:4048, :, 1].astype(np.float32)
    lines = (backdrop - cv2.GaussianBlur(backdrop, (0, 0), 3)).clip(-12, 28)
    cyan += lines[:, :, None] * np.array([2.1, 0.45, 0.28])
    pixels[2896:4048, :, :3] = cyan.clip(0, 255).astype(np.uint8)
    rgb.alpha_composite(Image.fromarray(pixels))
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / file["path"]
    rgb.save(target)
    files = [{k: file[k] for k in ("image_id", "path")} | {"sha256": sha(target)}]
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
