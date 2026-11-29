"""Bind visually confirmed new placements to already approved matching words."""
import argparse
import csv
import json
from pathlib import Path

from merge_texture_seeds import PROJECT, rows, sha
from translation_bridge import validate

BASE = PROJECT / f"{PROJECT.name}_images_text.csv"
DISPLAY = PROJECT / f"{PROJECT.name}_display_names_text.csv"
GENERAL = PROJECT / f"{PROJECT.name}_text.csv"
BASE_ROOT = PROJECT / "TranslateFiles/image-text/TranslateFiles/reports"
DISPLAY_ROOT = PROJECT / "TranslateFiles/display-names/TranslateFiles/reports"
REUSE_IMAGE = {"TEST PRESSINGS", "BROOKLYN, NYC", "CAUTION", "VS"}
REUSE_DISPLAY = {"Tense", "Refreshed", "Deception", "Wisdom", "Determined", "Unabashedly Honest"}


def approved_pair(source, report_folder):
    target = source.with_name(source.stem + "_translated.csv")
    validation = report_folder / "final_validation.json"
    original, translated, _ = validate(source, target, validation)
    return dict(zip(original, translated)), sha(validation)


def build(reviewed, out):
    base, base_report = approved_pair(BASE, BASE_ROOT)
    runtime, runtime_report = approved_pair(DISPLAY, DISPLAY_ROOT)
    from extract_display_names import approved_names

    base_images = {}
    base_sources = rows(BASE)
    mapping = json.loads(BASE.with_suffix(".mapping.json").read_text(encoding="utf-8"))
    if mapping["csv_sha256"] != sha(BASE):
        raise ValueError("Base image mapping does not match its CSV")
    for region in mapping["regions"]:
        base_images.setdefault(base_sources[region["csv_row"] - 1], set()).add(region["image_id"])
    approved = {source: (base[source], base_report) for source in REUSE_IMAGE}
    original_labels = approved_names()
    general_validation = PROJECT / "TranslateFiles/reports/final_validation.json"
    validate(GENERAL, GENERAL.with_name(GENERAL.stem + "_translated.csv"), general_validation)
    general_report = sha(general_validation)
    for source in REUSE_DISPLAY:
        approved[source] = ((runtime[source], runtime_report) if source in runtime else
                            (original_labels[source]["target"], general_report))
    source_rows = rows(reviewed)
    discovered = json.loads(reviewed.with_suffix(".mapping.json").read_text(encoding="utf-8"))
    if discovered["csv_sha256"] != sha(reviewed):
        raise ValueError("Reviewed image inputs have changed")
    entries = []
    targets = []
    for region in discovered["regions"]:
        source = source_rows[region["csv_row"] - 1]
        if source not in approved or region["image_id"] in base_images.get(source, set()):
            continue
        text, evidence = approved[source]
        targets.append(text)
        entries.append(dict(region, csv_row=len(targets), text=text, approved_source=source, approval_report_sha256=evidence))
    if {r["approved_source"] for r in entries} != set(approved):
        raise ValueError("A reused placement is missing from the reviewed source")
    out.mkdir(parents=True, exist_ok=False)
    target = out / "reused_translations.csv"
    with target.open("x", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows([text] for text in targets)
    manifest = dict(schema=1, mode="texture", status="validated_regions_only", look="matched", installed=False,
                    files=[], entries=entries, translation_sha256=sha(target),
                    source_mapping_sha256=sha(reviewed.with_suffix(".mapping.json")))
    (out / "IMAGE_PATCH_MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.reviewed, args.out)
