"""Localize lyric lines and credits while leaving the engraved music in place."""
import argparse
import json
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image

from book_cover_textures import COLOR
from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word

EMISSIVE = "5ae3b852c7b6d6f311dd77822684bfed3bc2e99645faa6a7860614fd8786b756"
SERIF = FONT.with_name("NotoSerifSC-variable.ttf")
SYSTEMS = {
    1: [(335, 279, 886, 304), (292, 370, 867, 398), (102, 467, 304, 490)],
    2: [(214, 554, 885, 580), (88, 647, 878, 674), (88, 737, 517, 763)],
    3: [(315, 1017, 879, 1044), (284, 1114, 887, 1138), (88, 1208, 856, 1234),
        (102, 1300, 860, 1326), (88, 1395, 881, 1420), (89, 1490, 430, 1516)],
}


def fields(entry):
    if entry["score_row"] in SYSTEMS:
        return SYSTEMS[entry["score_row"]]
    return [tuple(round(value) for value in entry["box"])]


def cleanup(seed, out):
    path = seed / "IMAGE_PATCH_MANIFEST.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    offset = data["approved_inputs"][-1]["row_offset"]
    entries = [dict(entry, score_row=entry["csv_row"]-offset) for entry in data["entries"]
               if entry["image_id"] in (COLOR, EMISSIVE) and entry["csv_row"] > offset]
    if len(entries) != 20 or {entry["score_row"] for entry in entries} != set(range(1, 8)):
        raise ValueError("Expected the twenty approved score regions")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for image_id in (COLOR, EMISSIVE):
        source = PROJECT / f"ImageText/work/images/{image_id}.png"
        image = Image.open(source).convert("RGBA")
        if pixel_hash(image) != image_id:
            raise ValueError("Original music print changed")
        pixels = np.array(image)
        rgb = pixels[:, :, :3].copy()
        mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
        for entry in entries:
            if entry["image_id"] != image_id:
                continue
            for x1, y1, x2, y2 in fields(entry):
                area = rgb[y1:y2, x1:x2]
                ink = area.max(axis=2) > 17 if image_id == EMISSIVE else area[:, :, 1] < 170
                mask[y1:y2, x1:x2] = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)) * 255
        fixed = cv2.inpaint(rgb, mask, 4, cv2.INPAINT_TELEA)
        pixels[:, :, :3] = fixed
        target = out / "images" / source.name
        mask_path = out / f"{image_id[:8]}-mask.png"
        Image.fromarray(pixels).save(target)
        Image.fromarray(mask).save(mask_path)
        files.append(dict(image_id=image_id, path=target.relative_to(out).as_posix(), sha256=sha(target),
                          source=str(source), source_sha256=sha(source), mask=mask_path.name,
                          mask_sha256=sha(mask_path)))
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=entries, files=files, seed_manifest_sha256=sha(path)))


def balance_second_song(text):
    words = "".join(text.splitlines())
    segments = re.findall(r"[^，。；！]+[，。；！]?", words)
    options = []
    for first in range(1, len(segments)-1):
        for last in range(first+1, len(segments)):
            lines = ["".join(segments[:first]), "".join(segments[first:last]), "".join(segments[last:])]
            cost = max(len(line) / width for line, width in zip(lines, (671, 790, 429), strict=True))
            options.append((cost, lines))
    if not options:
        raise ValueError("Cannot balance the lyric across the three original systems")
    result = min(options)[1]
    if "".join(result) != words:
        raise ValueError("Lyric reflow changed the approved words")
    return result


def draw_score(art, entry, fill):
    row = entry["score_row"]
    text = entry["text"]
    if row == 7:
        x1, y1, x2, y2 = fields(entry)[0]
        label = Image.new("RGBA", (y2-y1, x2-x1))
        draw_word(label, text, (2, 3, label.width-1, label.height-2), fill, 700, align="left",
                  font_path=SERIF, tracking=20)
        art.alpha_composite(label.transpose(Image.Transpose.ROTATE_270), (x1, y1))
        return
    lines = balance_second_song(text) if row == 2 else text.splitlines()
    for line, (x1, y1, x2, y2) in zip(lines, fields(entry), strict=True):
        draw_word(art, line, (x1, y1+3, x2-3, y2-3), fill, 600,
                  font_path=SERIF, align="left", tracking=7 if row <= 3 else 25)


def draw(clean, qa, seed, cover, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa)
    seed_data = json.loads((seed / "IMAGE_PATCH_MANIFEST.json").read_text(encoding="utf-8"))
    older_path = cover / "IMAGE_PATCH_MANIFEST.json"
    older = json.loads(older_path.read_text(encoding="utf-8"))
    original_title, = [file for file in older["files"] if file["image_id"] == COLOR]
    title_source = cover / original_title["path"]
    title_rows = [item for item in seed_data["entries"] if item["image_id"] == COLOR and item["csv_row"] in (9, 10, 11)]
    earlier_title = [item for item in older["entries"] if item["image_id"] == COLOR]
    if (older["visual_review"]["status"] != "static_pass" or sha(title_source) != original_title["sha256"]
            or not original_title.get("visual_evidence") or len(title_rows) != 3
            or [(x["csv_row"], x["text"]) for x in title_rows] != [(x["csv_row"], x["text"]) for x in earlier_title]):
        raise ValueError("Missing approved title art")
    (out / "images").mkdir(parents=True, exist_ok=False)
    files = []
    for file in manifest["files"]:
        key = file["image_id"]
        paper = Image.open(clean / file["path"]).convert("RGBA")
        art = Image.new("RGBA", paper.size)
        fill = (42, 48, 65) if key == COLOR else (196, 196, 196)
        for entry in manifest["entries"]:
            if entry["image_id"] == key:
                draw_score(art, entry, fill)
        if key == COLOR:
            title = Image.open(title_source).convert("RGBA")
            extent = (1128, 138, 1563, 470)
            paper.paste(title.crop(extent), extent[:2])
            if paper.crop((1126, 0, paper.width, paper.height)).tobytes() != title.crop(
                    (1126, 0, title.width, title.height)).tobytes():
                raise ValueError("The previous cover artwork differs outside the copied title area")
        paper.alpha_composite(art)
        target = out / file["path"]
        paper.save(target)
        files.append(dict(image_id=key, path=file["path"], sha256=sha(target)))
    for entry, rendered in zip(title_rows, earlier_title, strict=True):
        entry["box"] = rendered["box"]
    save_manifest(out, dict(schema=1, stage="final", mode="texture", look="matched",
                            status="awaiting_final_qa", installed=False, files=files,
                            entries=manifest["entries"] + title_rows, font_sha256=sha(SERIF),
                            earlier_cover_sha256=sha(older_path), cleanup_qa_snapshot=snapshot["snapshot_hash"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--cover", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.clean and args.qa and args.cover:
        draw(args.clean, args.qa, args.seed, args.cover, args.output)
    elif not (args.clean or args.qa or args.cover):
        cleanup(args.seed, args.output)
    else:
        parser.error("Drawing requires --clean, --qa, and --cover together")
