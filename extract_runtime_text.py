"""Prepare the supplemental event and IL display corpus without modifying the base corpus."""
from collections import Counter
import json
from pathlib import Path

from extract_text import PROJECT, export_occurrences

# Method metadata tokens and ldstr offsets verified against the stated display call.
IL_DISPLAY = {
    100664207: (150,), 100664213: (36,), 100664215: (90,),
    100664216: (142,), 100664218: (63,), 100664255: (69,),
    100664325: (96,), 100664376: (65, 101), 100664497: (41,),
    100664506: (126,), 100664962: (43,), 100665367: (328,),
    100665561: (66, 136), 100665631: (136,),
    100664712: (4, 20, 36, 52, 68, 80), 100665492: (33,),
    100665533: (9, 20, 31, 42, 53), 100665845: (58, 101, 144),
    100665846: (39,),
}
DISPLAY_EVENTS = {
    ("SetText", "RythmicTextDisplay, Assembly-CSharp"),
    ("SetText", "InfoTextSource, Assembly-CSharp"),
    ("SetText", "UIEventMan, Assembly-CSharp"),
    ("set_text", "TMPro.TMP_Text, Unity.TextMeshPro"),
}

def read(name):
    return json.loads((PROJECT / "Extracted" / name).read_text(encoding="utf-8"))

def candidates():
    for item in read("event_display_candidates.json"):
        if (item["method"], item["target"]) not in DISPLAY_EVENTS:
            continue
        path = "/".join(map(str, item["path"]))
        resource = f'{item["file"]}#{item["path_id"]}/{path}'
        yield resource, item["source"], item["class"], item["target"], "序列化显示事件"
    expected = {(token, offset) for token, offsets in IL_DISPLAY.items() for offset in offsets}
    for item in read("il_strings.json"):
        key = item["token"], item["offset"]
        if key not in expected:
            continue
        expected.remove(key)
        resource = f'Assembly-CSharp.dll#{key[0]}/{key[1]}'
        yield resource, item["source"], item["method"].split("::")[0].split(" ")[-1], item["method"], "运行时界面文案"
    if expected:
        raise ValueError(f"Missing IL locations: {sorted(expected)}")

def main():
    output = PROJECT / "TranslateFiles" / "runtime-text"
    output.mkdir(parents=True, exist_ok=True)
    rows, context = [], {}
    for resource, source, group, note, kind in candidates():
        rows.append(dict(resource=resource, source=source))
        context[str(len(rows))] = dict(resource=resource, group=kind, note=f"{group} / {note}", text_type=kind)
    stem = PROJECT / (PROJECT.name + "_runtime_text")
    export_occurrences(rows, stem.with_suffix(".csv"), stem.with_suffix(".mapping.json"))
    (output / "runtime_context.json").write_text(json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(Counter(value["text_type"] for value in context.values()))

if __name__ == "__main__":
    main()

