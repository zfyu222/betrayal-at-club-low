"""Remove the three letter fields from the cube logo while retaining the cube."""
import argparse
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont
import numpy as np

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT.parents[1] / "Tools" / "image_text"))
from core import digest, pixel_hash

def sha(path):
    return digest(path.read_bytes())

TITLE_ID = "7549f92e7e59fa368d813b9f58eae69d465f9e02cdfcf0e2a00227fe3c50e475"

def clear_lettering(original):
    result = original.copy()
    top = Image.new("L", original.size)
    ImageDraw.Draw(top).polygon([(0, 0), (1920, 0), (1920, 364), (1350, 364),
                                 (1000, 210), (610, 336), (0, 336)], fill=255)
    result.paste((0, 0, 0, 0), (0, 0), top)

    pixels = np.asarray(result).copy()
    mask = np.asarray(top).copy()
    left = pixels[521:650, 812:918]
    y, x = np.ogrid[521:650, 812:918]
    inside_left_face = y >= 373 + (x - 630) * 0.60 + 3
    neutral_ink = (left[:, :, :3].max(axis=2) > 30) & inside_left_face
    left[neutral_ink, :3] = (30, 30, 30)
    mask[521:650, 812:918][neutral_ink] = 255

    right = pixels[444:900, 974:1312]
    rgb = right[:, :, :3].astype(np.int16)
    red_ink = (rgb[:, :, 0] > rgb[:, :, 1]) & (rgb[:, :, 0] > rgb[:, :, 2])
    right[red_ink, :3] = (0, 0, 0)
    mask[444:900, 974:1312][red_ink] = 255
    return Image.fromarray(pixels), Image.fromarray(mask)

def cleanup(seed, output):
    source_path = PROJECT / "ImageText/work/images" / f"{TITLE_ID}.png"
    original = Image.open(source_path).convert("RGBA")
    if original.size != (1920, 1080) or pixel_hash(original) != TITLE_ID:
        raise ValueError("Unexpected original title artwork")
    manifest = json.loads(seed.read_text(encoding="utf-8"))
    entries = [entry for entry in manifest["entries"] if entry["image_id"] == TITLE_ID]
    if len(entries) != 1:
        raise ValueError("Expected one validated title region")
    cleaned, erase_mask = clear_lettering(original)
    output.mkdir(parents=True, exist_ok=False)
    clean_path = output / "images" / f"{TITLE_ID}.png"
    clean_path.parent.mkdir()
    mask_path = output / "title-mask.png"
    cleaned.save(clean_path)
    erase_mask.save(mask_path)
    file = dict(image_id=TITLE_ID, path=clean_path.relative_to(output).as_posix(), sha256=sha(clean_path),
                source=str(source_path), source_sha256=sha(source_path), mask=mask_path.name,
                mask_sha256=sha(mask_path))
    result = dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                  seed_manifest_sha256=sha(seed), entries=entries, files=[file])
    (output / "IMAGE_PATCH_MANIFEST.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                                      encoding="utf-8")

def word_shape(text, font_path, vertical=False):
    font = ImageFont.truetype(str(font_path), 190)
    font.set_variation_by_axes([900])
    label = "\n".join(text) if vertical else text
    scratch = Image.new("L", (1050, 680))
    ink = ImageDraw.Draw(scratch)
    ink.multiline_text((20, 0), label, font=font, fill=255, spacing=1, align="center")
    return scratch.crop(scratch.getbbox())

def paint_face(image, label, font, quad, rgb, vertical=False):
    import cv2
    glyph = word_shape(label, font, vertical)
    width, height = glyph.size
    source = np.float32([(0, 0), (width-1, 0), (width-1, height-1), (0, height-1)])
    matrix = cv2.getPerspectiveTransform(source, np.float32(quad))
    alpha = cv2.warpPerspective(np.asarray(glyph), matrix, image.size, flags=cv2.INTER_LINEAR)
    # Use the existing roof's concrete mottling to vary the density within the letters.
    stone = np.asarray(image.crop((946, 302, 1101, 432)).convert("L"), dtype=np.int16)
    source_values = np.tile(stone, (1 + image.height // stone.shape[0], 1 + image.width // stone.shape[1]))
    density = (.84 + source_values[:image.height, :image.width] / 1000).clip(.88, 1.0)
    toned = np.empty((image.height, image.width, 4), dtype=np.uint8)
    toned[:, :, :3] = np.asarray(rgb)[None, None, :] * density[:, :, None]
    toned[:, :, 3] = alpha
    image.alpha_composite(Image.fromarray(toned))

def draw(clean, qa, output):
    from staged_patch import check_cleanup
    from fontTools.ttLib import TTFont

    manifest, snapshot = check_cleanup(clean, qa, [TITLE_ID])
    item = manifest["files"][0]
    entry = manifest["entries"][0]
    text = entry["text"]
    if text != "低调俱乐部的背叛":
        raise ValueError("Title translation changed; review the artwork layout before drawing")
    font = PROJECT.parents[1] / "Tools/Fonts/NotoSC/NotoSansSC-variable.ttf"
    with TTFont(font) as ft:
        if any(ord(c) not in ft.getBestCmap() for c in text):
            raise ValueError("Title font is missing a glyph")
    image = Image.open(clean / item["path"]).convert("RGBA")
    faces = [
        (text[:2], [(624,175),(985,61),(987,188),(628,306)], (240,240,236), False),
        (text[2:5], [(1013,68),(1332,209),(1332,333),(1013,193)], (187,184,181), False),
        (text[5], [(778,526),(901,589),(901,705),(784,633)], (220,219,216), False),
        (text[6:], [(1044,554),(1283,451),(1273,743),(1045,868)], (235,9,4), True),
    ]
    for label, quad, rgb, vertical in faces:
        paint_face(image, label, font, quad, rgb, vertical)
    output.mkdir(parents=True, exist_ok=False)
    dest = output / "images" / f"{TITLE_ID}.png"
    dest.parent.mkdir()
    image.save(dest)
    files = [dict(path=dest.relative_to(output).as_posix(), image_id=TITLE_ID, sha256=sha(dest))]
    drawing = dict(background_mode="perspective_text", faces=[dict(text=a, quad=b) for a,b,_,_ in faces])
    data = dict(schema=1, stage="final", look="matched", mode="texture", status="awaiting_final_qa",
                installed=False, entries=[dict(entry, rendering=drawing)], files=files,
                cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(font))
    (output / "IMAGE_PATCH_MANIFEST.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                                      encoding="utf-8")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed", type=Path)
    route.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seed:
        cleanup(args.seed.resolve(), args.output.resolve())
    else:
        if not args.qa:
            parser.error("--clean requires --qa")
        draw(args.clean.resolve(), args.qa.resolve(), args.output.resolve())

