"""Collect the remaining traced UI phrases, target labels, and graph fallback."""
import csv
import json
from collections import defaultdict

from extract_text import PROJECT, GAME_DATA, environment, export_occurrences, source_text

LITERALS = {
    "System.String ActionButtonController::GetTargetStat(ActionSO,System.Collections.Generic.List`1<CoreDice>)": {
        34: "检定没有对手名称时的默认挑战标签"},
    "System.String SelectionMan::TargetName()": {27: "没有选中目标名称时的缺省标签"},
    "System.String ConditionRewardPreview::DiceTextFromCondition(ConditionSO,ConditionRewardPreview/ConditionSource)": {
        91: "玩家状态通知的主语；后接获得或保持、冒号和状态名"},
    "System.String ConditionRewardPreview::GainOrMaintain(ConditionSO)": {
        20: "接在 You 之后，表示保持状态", 26: "接在 You 之后，表示获得状态"},
    "System.Void UIItemDisplay::.ctor()": {
        9: "物品获取提示前缀", 20: "物品丢失提示前缀", 31: "使用物品提示前缀"},
    "System.String UIConditionDisplayMessage::TieCheck(SkillResult)": {4: "状态消息中的平局提示"},
    "System.Void UIConditionDisplayMessage::ConditionTimeGainedWithCountdownDisplay(Condition)": {
        167: "新增回合的固定前缀。原样保留已包含的富文本标签，后接数字及回合单位",
        365: "新增回合的固定前缀。原样保留已包含的富文本标签，后接数字及回合单位",
        189: "持续时间单位，前接数字，中文没有复数差别",
        387: "持续时间单位，前接数字，中文没有复数差别",
    },
}
GRAPH_FIELD = ("nest", "embed", "elements", 6, "value", "$content")
REUSED_LABELS = {"Unuspecting Dancers", "Fire Escape", "Audio Engineer", "The Masked Individual"}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [row[0] for row in csv.reader(stream, strict=True)]


def graph(obj):
    tree = obj.read_typetree()
    return tree, json.loads(tree["_data"]["_json"])


def gather():
    env = environment(GAME_DATA)
    labels = defaultdict(list)
    graph_row = None
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        if obj.assets_file.name == "level2" and obj.path_id == 8974:
            _, content = graph(obj)
            entry = content["nest"]["embed"]["elements"][6]
            if entry["guid"] != "30f8e1fc-ee17-4dd4-bd2b-8411a14bfd3b":
                raise ValueError("Unnamed-character literal moved")
            graph_row = (entry["value"]["$content"], {
                "kind": "graph", "resource": "level2#8974/_data/_json/unnamed-character",
                "file": "level2", "path_id": 8974, "fields": list(GRAPH_FIELD),
                "note": "未填写角色名的红色警告，保留富文本颜色标注",
            })
        ptr = obj.parse_monobehaviour_head().m_Script
        if not ptr.path_id or ptr.read().m_ClassName != "StatMan":
            continue
        value = obj.read_typetree().get("characterName")
        if source_text(value):
            labels[value].append(f"{obj.assets_file.name}#{obj.path_id}/characterName")
    if not graph_row:
        raise ValueError("Unnamed-character visual scripting graph not found")
    yield graph_row
    for value, locations in sorted(labels.items()):
        if value not in REUSED_LABELS:
            yield value, dict(kind="display_label", resource=locations[0], resources=locations,
                              note="对象名称，在状态通知和目标信息中显示；内部资源名与存档保留")
    literals = json.loads((PROJECT / "Extracted/il_strings.json").read_text(encoding="utf-8"))
    verified = {(m, i): note for m, values in LITERALS.items() for i, note in values.items()}
    for entry in literals:
        method, offset = entry["method"], entry["offset"]
        if (method, offset) not in verified:
            continue
        note = verified.pop((method, offset))
        yield entry["source"], dict(kind="il", resource=f"Assembly-CSharp.dll#{method}/{offset}",
                                    method=method, offset=offset, note=note)
    if verified:
        raise ValueError(f"Missing IL locations {sorted(verified)}")


def main():
    root = PROJECT / "TranslateFiles/interface-extras"
    root.mkdir(parents=True, exist_ok=True)
    entries = defaultdict(list)
    for source, occurrence in gather():
        entries[source].append(occurrence)
    rows = []
    context = {}
    for source, occurrences in entries.items():
        n = len(rows) + 1
        first = occurrences[0]
        rows.append(dict(source=source, resource=first["resource"]))
        context[str(n)] = dict(group="界面补译", text_type=first["kind"], resource=first["resource"], note=first["note"])
    stem = PROJECT / (PROJECT.name + "_interface_extras_text")
    export_occurrences(rows, stem.with_suffix(".csv"), stem.with_suffix(".mapping.json"))
    for name, data in (("interface_extra_context.json", context), ("interface_extra_locations.json", list(entries.values()))):
        (root / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(len(rows), "display strings")


if __name__ == "__main__":
    main()
