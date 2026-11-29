"""Build approved labels, UI defaults, and the unnamed-character graph message."""
import argparse
import json
from pathlib import Path
import subprocess

import UnityPy
from build_display_names import FULL, FULL_FIELD, NAME, PROTECTED_SITES, SITES, checked_names
from build_runtime import get_value, set_value, sha
from extract_interface_extras import REUSED_LABELS, graph, read_csv
from extract_text import GAME_DATA, PROJECT, environment

CHARACTER = "System.String StatMan::characterName"
LABEL_READS = {
    "System.Void DispositionManager::BroadcastDisposition(System.Int32,Disposition)": [(6, CHARACTER)],
    "System.String SelectionMan::TargetName()": [(21, CHARACTER)],
    "System.String CharacterSheetItem::NameCheck()": [(29, FULL_FIELD), (41, NAME)],
    "System.Void UIItemDisplay::ItemGainedDisplay(ItemSO)": [(61, FULL)],
    "System.Void UIItemDisplay::ItemAdjustedAmount(ItemSO,System.Int32)": [(46, FULL), (131, FULL)],
}
ITEM_LINKS = {
    "System.Void UIItemDisplay::ItemGainedDisplay(ItemSO)": [(17, FULL)],
    "System.Void UIItemDisplay::ItemAdjustedAmount(ItemSO,System.Int32)": [(18, FULL), (103, FULL)],
}


def receipt(path, source, target):
    doc = json.loads(path.read_text(encoding="utf-8"))
    if (doc["status"], doc["semantic_review"], doc["source_sha256"], doc["translation_sha256"]) != (
            "passed", "full", sha(source), sha(target)):
        raise ValueError(f"Missing valid approval for {source.name}")
    return doc


def add_existing_names(names):
    base_source = PROJECT / f"{PROJECT.name}_text.csv"
    base_target = PROJECT / f"{PROJECT.name}_text_translated.csv"
    receipt(PROJECT / "TranslateFiles/reports/final_validation.json", base_source, base_target)
    originals, translations = read_csv(base_source), read_csv(base_target)
    for wanted in (*sorted(REUSED_LABELS), "Intimidating Jacket"):
        if wanted in names:
            continue
        available = {target for source, target in zip(originals, translations, strict=True) if source == wanted}
        if len(available) != 1:
            raise ValueError(f"No unambiguous previous translation for {wanted!r}")
        names[wanted], = available


def graph_patch(obj, occurrence, source, target, output_data):
    fields = occurrence["fields"]
    tree, doc = graph(obj)
    if get_value(doc, fields) != source:
        raise ValueError("Unnamed-character graph source changed.")
    set_value(doc, fields, target)
    tree["_data"]["_json"] = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    obj.save_typetree(tree)
    asset = obj.assets_file
    path = output_data / asset.name
    path.write_bytes(asset.save())
    objects = {entry.path_id: entry for entry in UnityPy.load(str(path)).objects}
    if set(objects) != set(asset.objects) or objects[obj.path_id].read_typetree(nodes=obj._get_typetree_node()) != tree:
        raise ValueError("Visual scripting graph did not survive repack.")


def build(data, base_assembly, output):
    names = checked_names(data)
    add_existing_names(names)
    workspace = PROJECT / "TranslateFiles/interface-extras"
    stem = PROJECT.name + "_interface_extras_text"
    original_file = PROJECT / (stem + ".csv")
    target_file = PROJECT / (stem + "_translated.csv")
    report = receipt(workspace / "TranslateFiles/reports/final_validation.json", original_file, target_file)
    originals, targets = read_csv(original_file), read_csv(target_file)
    locations = json.loads((workspace / "interface_extra_locations.json").read_text(encoding="utf-8"))
    index = json.loads(original_file.with_suffix(".mapping.json").read_text(encoding="utf-8"))
    if index["source_sha256"] != sha(original_file) or len(index["records"]) != report["records"]:
        raise ValueError("Approved source and resource index differ.")
    if len(locations) != report["records"]:
        raise ValueError("Unexpected number of resource positions.")
    env = environment(data)
    objects = {(obj.assets_file.name, obj.path_id): obj for obj in env.objects}
    literal_edits = []
    output_data = output / data.name
    managed = output_data / "Managed"
    managed.mkdir(parents=True, exist_ok=False)
    for source, target, occurrences, row in zip(originals, targets, locations, index["records"], strict=True):
        if not target.strip() or occurrences[0]["resource"] != row["resource"]:
            raise ValueError("Mismatch between approved strings and resource locations.")
        for seen in occurrences:
            if seen["kind"] == "il":
                if source.endswith(" for +") and not target.endswith("+"):
                    raise ValueError("Countdown translation must preserve its plus sign.")
                literal_edits.append(dict(method=seen["method"], offset=seen["offset"], source=source, translation=target))
            elif seen["kind"] == "graph":
                graph_patch(objects[seen["file"], seen["path_id"]], seen, source, target, output_data)
            elif seen["kind"] == "display_label":
                for resource in seen["resources"]:
                    name, path = resource.split("#")
                    pid, field = path.split("/")
                    if field != "characterName" or objects[name, int(pid)].read_typetree()[field] != source:
                        raise ValueError(f"Character-name resource changed: {resource}")
                if source in names:
                    raise ValueError(f"Unresolved duplicate display name: {source}")
                names[source] = target
            else:
                raise ValueError(f"Unknown occurrence type {seen['kind']}")
    literal_edits.append(dict(method="System.String UIConditionDisplayMessage::DurationCheck(System.Int32)",
                              offset=10, source="s", translation=""))
    sites = [dict(method=method, offset=offset, member=member, translate=translate)
             for group, translate in ((SITES, True), (LABEL_READS, True), (PROTECTED_SITES, False), (ITEM_LINKS, False))
             for method, entries in group.items() for offset, member in entries]
    inputs = []
    for filename, content in (("names", names), ("sites", sites), ("literals", literal_edits)):
        path = output.parent / (filename + ".json")
        with path.open("x", encoding="utf-8") as stream:
            json.dump(content, stream, ensure_ascii=False, indent=2)
        inputs.append(str(path))
    subprocess.run(["dotnet", "run", "--project", str(PROJECT / "RuntimePatch/DisplayNames.csproj"),
                    "--", str(base_assembly), *inputs, str(managed / "Assembly-CSharp.dll")], check=True)
    print(f"Verified {len(literal_edits)} IL replacements and the Visual Scripting message.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=GAME_DATA)
    parser.add_argument("--assembly", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.data.resolve(), args.assembly.resolve(), args.output.resolve())
