"""Extract and replace Unity phrase lists and recipe notifications."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from struct import pack, unpack_from

import UnityPy

from build_runtime import get_value, set_value, sha
from extract_interface_extras import read_csv
from extract_text import GAME_DATA, PROJECT, environment, export_occurrences, key_for, source_text

WORK = PROJECT / "TranslateFiles/scene-followup"
STEM = WORK / (PROJECT.name + "_scene_followup_text")
PHRASE_OFFSETS = {"TextBlockRandom": 0, "TextBubbleControl": 28}


def aligned_string(raw, start):
    length, = unpack_from("<I", raw, start)
    data_end = start + 4 + length
    end = (data_end + 3) & ~3
    if end > len(raw) or any(raw[data_end:end]):
        raise ValueError("Invalid aligned Unity string")
    return raw[start + 4:data_end].decode("utf-8"), end


def phrase_array(raw, kind):
    _, header_end = aligned_string(raw, 28)
    start = header_end + PHRASE_OFFSETS[kind]
    count, = unpack_from("<I", raw, start)
    if count > 1024:
        raise ValueError(f"Unexpected {kind} phrase count")
    end = start + 4
    spans = []
    for _ in range(count):
        start_text = end
        text, end = aligned_string(raw, start_text)
        spans.append((start_text, end, text))
    return spans


def align(value):
    data = value.encode("utf-8")
    return pack("<I", len(data)) + data + bytes((-len(data)) % 4)


def gather(data):
    for obj in environment(data).objects:
        if obj.type.name != "MonoBehaviour":
            continue
        head = obj.parse_monobehaviour_head()
        ptr = head.m_Script
        if not ptr.path_id:
            continue
        kind = ptr.read().m_ClassName
        if kind not in (*PHRASE_OFFSETS, "BooleanComparisonActions"):
            continue
        name = head.m_GameObject.read().m_Name if head.m_GameObject.path_id else ""
        if kind in PHRASE_OFFSETS:
            for index, (_, _, text) in enumerate(phrase_array(obj.get_raw_data(), kind)):
                if source_text(text):
                    yield obj, kind, ("phrases", index), text, name
        else:
            if b"Pizza Recipe Discovered!" not in obj.get_raw_data():
                continue
            tree = obj.read_typetree()
            for i, entry in enumerate(tree["boolComparisonEvents"]):
                for branch in ("trueEvents", "falseEvents"):
                    for j, call in enumerate(entry[branch]["m_PersistentCalls"]["m_Calls"]):
                        text = call["m_Arguments"]["m_StringArgument"]
                        if call["m_MethodName"] == "RaiseWithID" and text.endswith("Pizza Recipe Discovered!"):
                            yield obj, kind, ("boolComparisonEvents", i, branch, "m_PersistentCalls", "m_Calls",
                                              j, "m_Arguments", "m_StringArgument"), text, name


def extract(data):
    WORK.mkdir(parents=True, exist_ok=True)
    rows = []
    context = {}
    quote_resources = {}
    reuse = {}
    for obj, kind, path, text, name in gather(data):
        resource = key_for(obj, path)
        if kind == "TextBlockRandom":
            canonical = quote_resources.setdefault((path[-1], text), resource)
            if canonical != resource:
                reuse[resource] = canonical
                continue
        rows.append({"resource": resource, "source": text})
        context[str(len(rows))] = {"resource": resource, "group": kind, "speaker": name, "text_type": kind,
                                  "note": "已定译名：查德·布鲁普林特；红披萨、白披萨、奶奶的披萨。按语境复用。"}
    export_occurrences(rows, STEM.with_suffix(".csv"), STEM.with_suffix(".mapping.json"))
    (WORK / "scene_context.json").write_text(json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (WORK / "identical_quote_occurrences.json").write_text(json.dumps(reuse, indent=2) + "\n", encoding="utf-8")
    print(f"Extracted {len(rows)} records and {len(reuse)} identical quote placements")


def build(data, output):
    source = STEM.with_suffix(".csv")
    target = STEM.with_name(STEM.name + "_translated.csv")
    report = json.loads((WORK / "TranslateFiles/reports/final_validation.json").read_text(encoding="utf-8"))
    if (report["status"], report["source_sha256"], report["translation_sha256"]) != ("passed", sha(source), sha(target)):
        raise ValueError("Approved export required")
    mapping = json.loads(STEM.with_suffix(".mapping.json").read_text(encoding="utf-8"))
    before, after = read_csv(source), read_csv(target)
    approved = {entry["resource"]: (old, new) for entry, old, new in zip(mapping["records"], before, after, strict=True)}
    if mapping["source_sha256"] != sha(source) or len(approved) != len(before):
        raise ValueError("Resource mapping changed")
    reuse = json.loads((WORK / "identical_quote_occurrences.json").read_text(encoding="utf-8"))
    if not set(reuse.values()) <= set(approved) or set(reuse) & set(approved):
        raise ValueError("Invalid duplicated quote binding")
    approved.update({resource: approved[canonical] for resource, canonical in reuse.items()})
    grouped = defaultdict(list)
    changed = {}
    for obj, kind, path, source_value, _ in gather(data):
        expected, translation = approved.pop(key_for(obj, path))
        if expected != source_value or not translation.strip():
            raise ValueError(f"Source or target changed at {key_for(obj, path)}")
        grouped[obj.assets_file.name, obj.path_id].append((obj, kind, path, translation))
    if approved:
        raise ValueError("Missing expected resource occurrences")

    output.mkdir(parents=True, exist_ok=True)
    for (file, _), edits in grouped.items():
        obj, kind, _, _ = edits[0]
        if kind in PHRASE_OFFSETS:
            raw = obj.get_raw_data()
            spans = phrase_array(raw, kind)
            for _, _, (_, i), value in reversed(edits):
                start, end, _ = spans[i]
                raw = raw[:start] + align(value) + raw[end:]
            obj.set_raw_data(raw)
        else:
            tree = obj.read_typetree()
            for _, _, path, value in edits:
                set_value(tree, path, value)
            obj.save_typetree(tree)
        changed[file] = obj.assets_file

    for name, asset in changed.items():
        path = output / name
        path.write_bytes(asset.save())
        check = UnityPy.load(str(path)).file.objects
        if set(check) != set(asset.objects):
            raise ValueError(f"Object IDs changed in {name}")
        for (filename, path_id), edits in grouped.items():
            if filename != name:
                continue
            obj = check[path_id]
            kind = edits[0][1]
            if kind in PHRASE_OFFSETS:
                phrases = phrase_array(obj.get_raw_data(), kind)
                if any(phrases[p[1]][2] != value for _, _, p, value in edits):
                    raise ValueError(f"Phrase verification failed at {name}#{path_id}")
            else:
                tree = obj.read_typetree(nodes=edits[0][0]._get_typetree_node())
                if any(get_value(tree, p) != value for _, _, p, value in edits):
                    raise ValueError(f"Recipe verification failed at {name}#{path_id}")
    print(f"Verified {len(before) + len(reuse)} text placements in {', '.join(changed)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=GAME_DATA)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        build(args.data, args.output)
    else:
        extract(args.data)
