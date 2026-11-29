"""Prepare validated region inputs for staged cleanup without pre-rendering Chinese."""
import argparse
import json
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT.parents[1] / "Tools" / "image_text"))
from image_patch import build

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--source", type=Path, default=PROJECT / (PROJECT.name + "_images_text.csv"))
parser.add_argument("--validation", type=Path,
                    default=PROJECT / "TranslateFiles/image-text/TranslateFiles/reports/final_validation.json")
parser.add_argument("--font", type=Path,
                    default=PROJECT.parents[1] / "Tools/Fonts/NotoSC/NotoSansSC-variable.ttf")
args = parser.parse_args()
output = args.out.resolve()
source = args.source.resolve()
validated = build(PROJECT / "ImageText" / "work", source,
                  source.with_name(source.stem + "_translated.csv"), args.validation.resolve(),
                  args.font.resolve(),
                  output / "validated_regions", mode="overlay")
seed = dict(validated, mode="texture", status="validated_regions_only",
            note="Source-bound translated regions for staged cleanup. No texture has been rendered or approved.")
folder = output / "cleanup_input"
folder.mkdir()
(folder / "IMAGE_PATCH_MANIFEST.json").write_text(
    json.dumps(seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
