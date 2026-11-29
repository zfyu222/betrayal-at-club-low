"""Derive an incremental image corpus from a visually confirmed export."""
import argparse
import csv
import json
from pathlib import Path
import sys

from extract_text import PROJECT

sys.path.insert(0, str(PROJECT.parents[1] / "Tools/image_text"))
from core import digest
from translation_bridge import rows


def prepare(reviewed, output, prior_corpora, reused_names, retranslate=()):
    base = PROJECT / f"{PROJECT.name}_images_text.csv"
    approved = set(rows(base))
    for prior in prior_corpora:
        approved.update(rows(prior))
    if reused_names:
        from extract_display_names import approved_names

        runtime_source = PROJECT / f"{PROJECT.name}_display_names_text.csv"
        runtime_labels = set(rows(runtime_source)) | set(approved_names())
        if unknown := set(reused_names) - runtime_labels:
            raise ValueError(f"Unrecognized reused names: {sorted(unknown)}")
        approved.update(reused_names)
    expanded = rows(reviewed)
    if invalid := set(retranslate) - (approved & set(expanded)):
        raise ValueError(f"Retranslation requires previously approved, visibly confirmed strings: {sorted(invalid)}")
    approved.difference_update(retranslate)
    mapping = json.loads(reviewed.with_suffix(".mapping.json").read_text(encoding="utf-8"))
    if mapping["csv_sha256"] != digest(reviewed.read_bytes()) or mapping["records"] != len(expanded):
        raise ValueError("Reviewed source differs from its mapping.")
    retained = {i: source for i, source in enumerate(expanded, 1) if source not in approved}
    ordinals = {old: new for new, old in enumerate(retained, 1)}
    regions = [dict(region, csv_row=ordinals[region["csv_row"]])
               for region in mapping["regions"] if region["csv_row"] in ordinals]
    if set(ordinals.values()) != {region["csv_row"] for region in regions}:
        raise ValueError("Incremental rows lack visual evidence.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows([source] for source in retained.values())
    mapping.update(csv_sha256=digest(output.read_bytes()), records=len(retained), regions=regions,
                   base_csv_sha256=digest(base.read_bytes()),
                   prior_csv_sha256=[digest(p.read_bytes()) for p in prior_corpora], reused_names=reused_names)
    if retranslate:
        mapping["retranslate"] = list(retranslate)
    with output.with_suffix(".mapping.json").open("x", encoding="utf-8") as stream:
        json.dump(mapping, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"{len(retained)} new strings across {len(regions)} confirmed locations.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prior-corpus", action="append", type=Path, default=[])
    parser.add_argument("--reuse-name", action="append", default=[])
    parser.add_argument("--retranslate-csv", type=Path)
    args = parser.parse_args()
    prepare(args.reviewed, args.output, args.prior_corpus, args.reuse_name,
            rows(args.retranslate_csv) if args.retranslate_csv else ())
