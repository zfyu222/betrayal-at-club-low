"""Apply the approved VS translation to the monochrome display variant."""
import argparse
import json
from pathlib import Path

from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word
from translation_bridge import validate

IMAGE_ID = "97e5dcb136acab7be93856002438410f50417625e779adb5fa2323b6be8bd3b4"
WORK = PROJECT / "ImageText/full-audit"
TEXT = PROJECT / f"{PROJECT.name}_images_text.csv"
TARGET = TEXT.with_name(TEXT.stem + "_translated.csv")
REPORT = PROJECT / "TranslateFiles/image-text/TranslateFiles/reports/final_validation.json"


def cleanup(out):
    original_text, target_text, _ = validate(TEXT, TARGET, REPORT)
    ordinal = original_text.index("VS")
    record = json.loads((WORK / "tiered/decisions.json").read_text(encoding="utf-8"))["images"][IMAGE_ID]
    item, = record["regions"]
    if record["unreadable"] or item["text"] != "VS":
        raise ValueError("This additional VS variant needs a visual confirmation")
    source = WORK / "images" / f"{IMAGE_ID}.png"
    original = Image.open(source).convert("RGBA")
    if pixel_hash(original) != IMAGE_ID or original.getextrema()[3] != (255, 255):
        raise ValueError("Unexpected monochrome source pixels")
    backdrop = Image.new("RGBA", original.size, (0, 0, 0, 255))
    mask = original.convert("L").point(lambda pixel: 255 if pixel else 0)
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / "images" / source.name
    mask_path = out / "letter-mask.png"
    backdrop.save(target)
    mask.save(mask_path)
    entry = dict(image_id=IMAGE_ID, text=target_text[ordinal], csv_row=ordinal+1, box=item["box"],
                 sources=record["sources"], confirmation=record["package_hash"])
    file = dict(image_id=IMAGE_ID, path=target.relative_to(out).as_posix(), sha256=sha(target),
                source=str(source), source_sha256=sha(source), mask=mask_path.name, mask_sha256=sha(mask_path))
    save_manifest(out, dict(schema=1, stage="cleanup", status="awaiting_cleanup_qa", installed=False,
                            entries=[entry], files=[file], translation_validation_sha256=sha(REPORT)))


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa, [IMAGE_ID])
    entry, = manifest["entries"]
    first, second = entry["text"]
    file, = manifest["files"]
    art = Image.open(clean / file["path"]).convert("RGBA")
    draw_word(art, first, (45, 39, 203, 201), (173, 173, 173), 830)
    draw_word(art, second, (169, 209, 352, 393), (173, 173, 173), 880)
    (out / "images").mkdir(parents=True, exist_ok=False)
    target = out / file["path"]
    art.save(target)
    save_manifest(out, dict(schema=1, stage="final", mode="texture", look="matched",
                            status="awaiting_final_qa", installed=False, entries=[entry],
                            files=[dict(image_id=IMAGE_ID, path=file["path"], sha256=sha(target))],
                            cleanup_qa_snapshot=snapshot["snapshot_hash"], font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path)
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.clean and args.qa:
        draw(args.clean, args.qa, args.out)
    elif not (args.clean or args.qa):
        cleanup(args.out)
    else:
        parser.error("Drawing requires --clean and --qa together")
