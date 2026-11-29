"""Keep overlapping atlases in one render using independently validated translations."""
import argparse
import csv
from pathlib import Path
import json
import sys

from logo_texture import PROJECT, sha

sys.path.insert(0, str(PROJECT.parents[1] / "Tools/image_text"))
from translation_bridge import rows


def merge(inputs, out):
    entries, approvals, combined = [], [], []
    for manifest_path, csv_path in inputs:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (manifest["status"] != "validated_regions_only" or manifest["translation_sha256"] != sha(csv_path)):
            raise ValueError(f"Validated texture seed does not match {csv_path}")
        targets = rows(csv_path)
        offset = len(combined)
        for row in manifest["entries"]:
            ordinal = row["csv_row"]
            if targets[ordinal - 1] != row["text"]:
                raise ValueError(f"Texture entry does not match validated translation: {ordinal}")
            entries.append(dict(row, csv_row=offset + ordinal))
        combined += targets
        approvals.append(dict(seed=str(manifest_path.resolve()), sha256=sha(manifest_path),
                              translation_sha256=sha(csv_path), row_offset=offset))
    out.mkdir(parents=True, exist_ok=False)
    target = out / "combined_approved_translations.csv"
    with target.open("x", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows([text] for text in combined)
    manifest = dict(schema=1, status="validated_regions_only", mode="texture", look="matched",
                    installed=False, files=[], entries=entries, approved_inputs=approvals,
                    translation_sha256=sha(target))
    (out / "IMAGE_PATCH_MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", nargs=2, required=True, type=Path, metavar=("MANIFEST", "CSV"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    merge(args.input, args.out)
