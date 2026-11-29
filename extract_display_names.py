"""Collect dynamic display names without translating gameplay keys in place."""
from collections import Counter, defaultdict
import csv
import json

from extract_text import (
    GAME_DATA, PROJECT, environment, export_occurrences, key_for, source_text, walk,
)

FIELDS = {
    "SkillSO": ("m_Name",),
    "ConditionSO": ("fullName", "m_Name"),
    "DiceSideSO": ("sideName",),
    "StatMan": ("coreDice.*.diceID",),
    "DiceSideObserver2": ("coreDiceData.diceID",),
}
LABELS = {
    "SkillSO": "技能名",
    "ConditionSO": "状态名",
    "DiceSideSO": "骰面名",
    "StatMan": "对手或披萨骰名",
    "DiceSideObserver2": "检定骰名",
}
# Original static skill labels, corresponding status and actor labels, and the
# displayed action whose name is reused for a scene's sample check die.
APPROVED_ORDINALS = {
    "Observation": 609, "Deception": 606, "Wit": 605, "Physique": 608,
    "Music": 603, "Cooking": 604, "Wisdom": 607, "Unamused": 432,
    "Big Mo": 633, "Punch the laser with your fists.": 3111,
}


def approved_names():
    sources, targets = [
        list(csv.reader((PROJECT / f"{PROJECT.name}_{stem}.csv").open(encoding="utf-8-sig", newline="")))
        for stem in ("text", "text_translated")
    ]
    approved = {}
    for source, ordinal in APPROVED_ORDINALS.items():
        if sources[ordinal - 1] != [source] or len(targets[ordinal - 1]) != 1:
            raise ValueError(f"Approved text has changed at {ordinal}: {source}")
        approved[source] = dict(approved_ordinal=ordinal, target=targets[ordinal - 1][0])
    return approved


def collect():
    entries = defaultdict(list)
    for obj in environment(GAME_DATA).objects:
        if obj.type.name != "MonoBehaviour":
            continue
        script = obj.parse_monobehaviour_head().m_Script
        if not script.path_id:
            continue
        kind = script.read().m_ClassName
        if kind not in FIELDS:
            continue
        tree = obj.read_typetree()
        for field in FIELDS[kind]:
            for path, value in walk(tree, tuple(field.split("."))):
                if not source_text(value):
                    continue
                if kind == "SkillSO" and value.endswith(" DNU"):
                    continue
                if kind == "ConditionSO" and field == "m_Name" and (
                    tree["fullName"] or not (tree["dice"] or tree["description"])
                ):
                    continue
                description = tree.get("sideDescription") or tree.get("description") or ""
                if kind == "StatMan":
                    description = tree["coreDice"][path[1]].get("diceDescription", "")
                elif kind == "DiceSideObserver2":
                    description = tree["coreDiceData"].get("diceDescription", "")
                entries[value].append((key_for(obj, path), LABELS[kind], description.strip()))
    return entries


def main():
    output = PROJECT / "TranslateFiles" / "display-names"
    output.mkdir(parents=True, exist_ok=True)
    rows, context, aliases = [], {}, []
    approved = approved_names()
    for source, occurrences in sorted(collect().items(), key=lambda item: item[0].casefold()):
        resource = occurrences[0][0]
        labels = sorted({label for _, label, _ in occurrences})
        descriptions = list(dict.fromkeys(note for _, _, note in occurrences if note))[:2]
        paths = [path for path, _, _ in occurrences]
        if source in approved:
            aliases.append(dict(source=source, resources=paths, **approved[source]))
            continue
        rows.append(dict(resource=resource, source=source))
        ordinal = len(rows)
        context[str(ordinal)] = dict(
            resource=resource, group="运行时显示名称", text_type="／".join(labels),
            note="；".join(descriptions),
        )
        aliases.append(dict(ordinal=ordinal, resources=paths))
    stem = PROJECT / (PROJECT.name + "_display_names_text")
    export_occurrences(rows, stem.with_suffix(".csv"), stem.with_suffix(".mapping.json"))
    for name, content in (("display_name_context.json", context), ("display_name_occurrences.json", aliases)):
        (output / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(len(rows), "distinct names", sum(len(item["resources"]) for item in aliases), "resource occurrences")
    print(Counter(item["text_type"] for item in context.values()))


if __name__ == "__main__":
    main()
