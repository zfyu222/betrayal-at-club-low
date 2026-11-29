"""Match the two lettering lines on the rotated pizza-carton UV island."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from logo_texture import sha
from prototype_texture import FONT, save_manifest

IMAGE_ID = "a7f8d5c9ac21f02eb9c84f306f137a2a6adac800da4dc4faa409c6dfa3b2891e"


def print_label(text, size, width, color, outline):
    scale = 3
    font = ImageFont.truetype(str(FONT), size * scale)
    font.set_variation_by_axes([850])
    canvas = Image.new("RGBA", (216 * scale, 65 * scale))
    ImageDraw.Draw(canvas).text((108 * scale, 32 * scale), text, font=font, anchor="mm",
                                fill=color, stroke_width=width * scale, stroke_fill=outline)
    return canvas.resize((216, 65), Image.Resampling.LANCZOS).transpose(Image.Transpose.ROTATE_270)


def draw(clean, qa, out):
    from staged_patch import check_cleanup

    manifest, snapshot = check_cleanup(clean, qa, [IMAGE_ID])
    entry, = (row for row in manifest["entries"] if row["image_id"] == IMAGE_ID)
    file, = (row for row in manifest["files"] if row["image_id"] == IMAGE_ID)
    title = entry["text"]
    if title != "文尼披萨店":
        raise ValueError("Carton render needs the confirmed brand wording.")
    image = Image.open(clean / file["path"]).convert("RGBA")
    large = print_label(title[:2], 44, 2, (226, 158, 65, 246), (106, 47, 37, 244))
    small = print_label(title[2:], 27, 0, (130, 44, 38, 230), None)
    image.alpha_composite(large, (1218 - large.width // 2, 1709 - large.height // 2))
    image.alpha_composite(small, (1174 - small.width // 2, 1726 - small.height // 2))
    path = out / "images" / f"{IMAGE_ID}.png"
    path.parent.mkdir(parents=True, exist_ok=False)
    image.save(path)
    files = [dict(image_id=IMAGE_ID, path=path.relative_to(out).as_posix(), sha256=sha(path))]
    save_manifest(out, dict(schema=1, stage="final", status="awaiting_final_qa", mode="texture", look="matched",
                            installed=False, entries=[entry], files=files, cleanup_qa_snapshot=snapshot["snapshot_hash"],
                            font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path, required=True)
    parser.add_argument("--qa", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    draw(args.clean, args.qa, args.output)
