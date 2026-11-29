"""Extract display fields and retain stable Unity object and field locators."""
from collections import Counter
import json
from pathlib import Path
import re
import sys

import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

PROJECT = Path(__file__).resolve().parent
GAME_DATA = PROJECT / "Game" / "Betrayal At Club Low_Data"
sys.path.insert(0, str(PROJECT.parents[1] / "Tools" / "localization"))
from workflow_resource_occurrences import export_occurrences

FIELDS = {
    "ActionSO": ("overrideName", "availableAction.obstacleName", "results.succeed", "results.fail", "results.tie"),
    "ConditionSO": ("description", "notes"),
    "CustomPizzaMan": ("customDescription",),
    "DiceSideObserver2": ("coreDiceData.diceDescription",),
    "DiceSideSO": ("sideDescription", "sideFlavorText"),
    "FaceTextPreviewMan": ("baseString",),
    "InfoTextSource": ("message",),
    "IntSO": ("description",),
    "ItemPoolSO": ("gettableItems.*.acquiredMessage",),
    "ItemSO": ("description", "fullName"),
    "PizzaUpgradeMan": ("description",),
    "SkillSO": ("description",),
    "SOEventString": ("notes",),
    "StatMan": ("coreDice.*.diceDescription",),
    "TMP_Dropdown": ("m_Options.m_Options.*.m_Text",),
    "Text": ("m_Text",),
    "TextMeshPro": ("m_text",),
    "TextMeshProUGUI": ("m_text",),
}
COMMANDS = r"\[\[[^\]]+\]\]|\[/?(?:q[0-9]*|f|s|ms|d[0-9]*|c|CLUE|-)\]|\$Name|\bGrosso\b"

def walk(value, pattern, path=()):
    if not pattern:
        yield path, value
    elif pattern[0] == "*" and isinstance(value, list):
        for i, child in enumerate(value):
            yield from walk(child, pattern[1:], (*path, i))
    elif isinstance(value, dict) and pattern[0] in value:
        yield from walk(value[pattern[0]], pattern[1:], (*path, pattern[0]))

def environment(data):
    files = sorted(f for f in data.iterdir() if f.suffix == ".assets" or re.fullmatch(r"level\d+", f.name))
    env = UnityPy.load(*(str(f) for f in files))
    env.typetree_generator = TypeTreeGenerator("2021.2.14f1")
    env.typetree_generator.load_local_dll_folder(str(data / "Managed"))
    return env

def source_text(value):
    return isinstance(value, str) and re.search("[a-zA-Z]", re.sub(COMMANDS + r"|<[^>]+>", "", value))

def asset_fields(env, errors):
    for obj in env.objects:
        if obj.type.name == "TextAsset":
            asset = obj.read()
            raw = asset.m_Script
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8-sig")
            if not raw.lstrip("\ufeff \r\n\t").startswith("{"):
                continue
            doc = json.loads(raw.lstrip("\ufeff"))
            specs = (
                ("dialogEntries", ("dialogAndCommmand", "dialog"), "key", "剧情"),
                ("dialogEntries2", ("dialogs", "*"), "key", "备选对白"),
                ("dataList", ("content",), "id", "场景说明"),
            )
            for array, tail, key, kind in specs:
                for i, entry in enumerate(doc.get(array, [])):
                    for path, value in walk(entry, tail, (array, i)):
                        if source_text(value):
                            yield obj, doc, path, value, asset.m_Name, kind, str(entry.get(key, ""))
            continue
        if obj.type.name != "MonoBehaviour":
            continue
        script = obj.parse_monobehaviour_head().m_Script
        if not script.path_id:
            continue
        metadata = script.read()
        kind = metadata.m_ClassName
        if kind not in FIELDS:
            continue
        try:
            tree = obj.read_typetree()
        except (EOFError, ValueError) as exc:
            errors.append([obj.assets_file.name, obj.path_id, kind, str(exc)])
            continue
        name = tree.get("m_Name", "")
        gameobject = tree.get("m_GameObject", {})
        if not name and gameobject.get("m_PathID"):
            name = obj.parse_monobehaviour_head().m_GameObject.read().m_Name
        for pattern in FIELDS[kind]:
            for path, value in walk(tree, tuple(pattern.split("."))):
                if source_text(value):
                    yield obj, tree, path, value, name, kind, ""
        if kind == "ActionSO" and not tree["overrideName"] and source_text(name):
            yield obj, tree, ("overrideName",), name, name, "动作选项", "显示用动作名，原资源名作为索引"

def key_for(obj, path):
    return f"{obj.assets_file.name}#{obj.path_id}/" + "/".join(map(str, path))

def extract():
    rows = []
    context = {}
    errors = []
    counts = Counter()
    for obj, _, path, value, name, kind, note in asset_fields(environment(GAME_DATA), errors):
        resource = key_for(obj, path)
        rows.append({"resource": resource, "source": value})
        group = name if obj.type.name == "TextAsset" else obj.assets_file.name
        context[str(len(rows))] = {"group": group, "resource": resource, "text_type": kind,
                                   "note": " / ".join(x for x in (name, note) if x)}
        counts[kind] += 1
    stem = PROJECT / (PROJECT.name + "_text")
    export_occurrences(rows, stem.with_suffix(".csv"), stem.with_suffix(".mapping.json"))
    (PROJECT / "text_context.json").write_text(json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (PROJECT / "Extracted" / "text-errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
    print(len(rows), counts, "read errors", len(errors))

if __name__ == "__main__":
    extract()

