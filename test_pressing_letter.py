"""Lay out the approved test pressing letter with consistent paper typography."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest

IMAGE_ID = "1c707fbb4d8e75decb9e81905afb108bde760841c064af8fbd6c775ea89f43a4"
SERIF = PROJECT.parents[1] / "Tools/Fonts/NotoSC/NotoSerifSC-variable.ttf"


def clean_header(clean, output):
    import cv2

    manifest = json.loads((clean / "IMAGE_PATCH_MANIFEST.json").read_text(encoding="utf-8"))
    file, = (row for row in manifest["files"] if row["image_id"] == IMAGE_ID)
    entries = [row for row in manifest["entries"] if row["image_id"] == IMAGE_ID]
    backdrop = clean / file["path"]
    previous_mask = clean / file["mask"]
    source = Path(file["source"])
    if sha(backdrop) != file["sha256"] or sha(previous_mask) != file["mask_sha256"] or sha(source) != file["source_sha256"]:
        raise ValueError("Letter cleanup inputs have changed.")
    original = Image.open(source).convert("RGBA")
    if pixel_hash(original) != IMAGE_ID:
        raise ValueError("Unexpected source letter")
    pixels = np.array(Image.open(backdrop).convert("RGBA"))
    mask = np.array(Image.open(previous_mask).convert("L"))
    source_pixels = np.asarray(original)
    title = source_pixels[105:159, 242:800, :3]
    ink = cv2.dilate((title.max(axis=2) > 40).astype(np.uint8), np.ones((11, 11), np.uint8)).astype(bool)
    # Recover the stock's original dark mottling from the blank parts of the same rule.
    donor_left = source_pixels[105:159, 115:241, :3].astype(np.float32)
    donor_right = source_pixels[105:159, 812:934, :3].astype(np.float32)
    x = np.arange(558)
    mix = x[None, :, None] / (len(x) - 1)
    texture = donor_left[:, x % 126] * (1 - mix) + donor_right[:, x % 122] * mix
    detail = texture - cv2.GaussianBlur(texture, (17, 11), 3)
    valid = (~ink).astype(np.float32)
    coverage = cv2.GaussianBlur(valid, (121, 37), 25, sigmaY=9)
    mean = cv2.GaussianBlur(title.astype(np.float32) * valid[:, :, None], (121, 37), 25, sigmaY=9)
    colors = (mean / np.maximum(coverage, .001)[:, :, None] + detail).clip(0, 255)
    pixels[105:159, 242:800, :3][ink] = colors[ink]
    mask[105:159, 242:800][ink] = 255
    file_path = output / "images" / f"{IMAGE_ID}.png"
    file_path.parent.mkdir(parents=True, exist_ok=False)
    Image.fromarray(pixels).save(file_path)
    mask_path = output / "letter-erase-mask.png"
    Image.fromarray(mask).save(mask_path)
    file.update(path=file_path.relative_to(output).as_posix(), sha256=sha(file_path),
                mask=mask_path.name, mask_sha256=sha(mask_path))
    save_manifest(output, dict(manifest, entries=entries, files=[file], parent_cleanup_sha256=sha(
        clean / "IMAGE_PATCH_MANIFEST.json")))


def union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def wrap_letters(text, font, width):
    out = []
    for line in text.split("\n"):
        current = ""
        for char in line:
            pending = current + char
            if current and font.getlength(pending) > width:
                out.append(current)
                current = char
            else:
                current = pending
        out.append(current)
    return out


def draw(clean, qa, output):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa, [IMAGE_ID])
    entries = [row for row in manifest["entries"] if row["image_id"] == IMAGE_ID]
    heading, = (row for row in entries if row.get("approved_source") == "TEST PRESSINGS")
    body = sorted((row for row in entries if row is not heading), key=lambda item: item["csv_row"])
    if [row["csv_row"] for row in body] != list(range(1, 9)):
        raise ValueError("Expected the eight approved parts of the letter.")
    image = Image.open(clean / manifest["files"][0]["path"]).convert("RGBA")
    art = Image.new("RGBA", image.size)
    painter = ImageDraw.Draw(art)
    title_font = ImageFont.truetype(str(FONT), 50)
    title_font.set_variation_by_axes([850])
    painter.text((521, 130), heading["text"], anchor="mm", font=title_font, fill=(237, 235, 229, 245))
    paper_font = ImageFont.truetype(str(SERIF), 19)
    paper_font.set_variation_by_axes([640])
    x0, y = 225, 278
    for item in body:
        x = x0 + 30 if item["csv_row"] == 6 else x0
        top = y
        width = 566 - (x - x0)
        color = (37, 29, 28, 235)
        for line in wrap_letters(item["text"], paper_font, width):
            painter.text((x, y), line, font=paper_font, fill=color, anchor="lt")
            y += 22
        prior = item["box"]
        item["source_box"] = prior
        item["box"] = union(prior, [x, top - 2, x0 + 574, y + 2])
        y += 11 if item["csv_row"] != 5 else 4
    if y > 783:
        raise ValueError("Letter text exceeds the paper area.")
    image.alpha_composite(art)
    path = output / "images" / f"{IMAGE_ID}.png"
    path.parent.mkdir(parents=True, exist_ok=False)
    image.save(path)
    files = [dict(image_id=IMAGE_ID, path=path.relative_to(output).as_posix(), sha256=sha(path))]
    save_manifest(output, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                               installed=False, entries=entries, files=files, cleanup_qa_snapshot=snapshot["snapshot_hash"],
                               font_sha256=[sha(FONT), sha(SERIF)]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--qa", type=Path)
    mode.add_argument("--repair-header", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repair_header:
        clean_header(args.clean, args.output)
    else:
        draw(args.clean, args.qa, args.output)
