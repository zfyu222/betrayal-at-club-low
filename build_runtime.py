"""Apply validated supplemental events and code strings on top of the existing patch."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess

import UnityPy
from build_assets import PROJECT, GAME_DATA, get_value, set_value
from extract_text import environment
from workflow_resource_occurrences import ResourceResolver, sha

def build(data, out):
    name = PROJECT.name + "_runtime_text"
    source = PROJECT / (name + ".csv")
    workspace = PROJECT / "TranslateFiles/runtime-text"
    translated = workspace / (name + "_translated.csv")
    report = json.loads((workspace / "TranslateFiles/reports/final_validation.json").read_text(encoding="utf-8"))
    if (report["status"], report["semantic_review"], report["source_sha256"], report["translation_sha256"]) != (
            "passed", "full", sha(source), sha(translated)):
        raise ValueError("Supplemental translations must pass formal export validation.")
    mapping = source.with_suffix(".mapping.json")
    resources = ResourceResolver(source, translated, mapping_path=mapping)
    env = environment(data)
    objects = {(obj.assets_file.name, obj.path_id): obj for obj in env.objects}
    il_edits = []
    events = defaultdict(list)
    for row in json.loads(mapping.read_text(encoding="utf-8"))["records"]:
        where = row["resource"]
        file_id, *fields = where.split("/")
        filename, path_id = file_id.rsplit("#", 1)
        path_id = int(path_id)
        if filename == "Assembly-CSharp.dll":
            before = resources.sources[row["ordinal"] - 1]
            il_edits.append(dict(token=path_id, offset=int(fields[0]), source=before,
                                 translation=resources.resolve(where, before)))
            continue
        obj = objects[filename, path_id]
        path = tuple(int(field) if field.isdecimal() else field for field in fields)
        tree = obj.read_typetree()
        before = get_value(tree, path)
        events[(filename, path_id)].append((path, resources.resolve(where, before)))
    resources.finish()
    output_data = out / data.name
    output_data.mkdir(parents=True, exist_ok=False)
    checks = defaultdict(dict)
    for (filename, path_id), fields in events.items():
        obj = objects[filename, path_id]
        tree = obj.read_typetree()
        for path, translation in fields:
            set_value(tree, path, translation)
        obj.save_typetree(tree)
        checks[filename][path_id] = fields
    for name, fields in checks.items():
        original = objects[name, next(iter(fields))].assets_file
        dest = output_data / name
        dest.write_bytes(original.save())
        readback = {obj.path_id: obj for obj in UnityPy.load(str(dest)).objects}
        if set(readback) != set(original.objects):
            raise ValueError(f"Asset IDs changed: {name}")
        for path_id, edits in fields.items():
            tree = readback[path_id].read_typetree(nodes=objects[name, path_id]._get_typetree_node())
            if any(get_value(tree, path) != text for path, text in edits):
                raise ValueError(f"Event text did not survive repack: {name}#{path_id}")
    managed = output_data / "Managed"
    managed.mkdir()
    patch = out.parent / (out.name + "-il-edits.json")
    with patch.open("x", encoding="utf-8") as stream:
        json.dump(il_edits, stream, ensure_ascii=False, indent=2)
    subprocess.run(["dotnet", "run", "--project", str(PROJECT / "RuntimePatch/SurveyStrings.csproj"),
                    "--", str(data / "Managed/Assembly-CSharp.dll"), str(patch),
                    str(managed / "Assembly-CSharp.dll")], check=True)
    print(f"Verified {sum(len(edits) for edits in events.values())} scene fields in {len(checks)} assets.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=GAME_DATA)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.data.resolve(), args.output.resolve())

