"""Build the display-name supplement over the installed translated assembly."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

from build_runtime import get_value, sha
from extract_display_names import approved_names
from extract_text import GAME_DATA, PROJECT, environment

NAME = "System.String UnityEngine.Object::get_name()"
FULL = "System.String StatModifier::FullName()"
FULL_FIELD = "System.String StatModifier::fullName"
DIE = "System.String CoreDice::diceID"
SIDE = "System.String DiceSideSO::sideName"

# Read positions confirmed in the installed assembly's display call sites.
# The other reads in those methods may compare keys or index a dictionary.
SITES = {
    "System.Void CharacterSheetCondition::InitCondition()": [(51, FULL_FIELD), (75, NAME)],
    "System.Void RollPreviewPanel::SetPlayerRollText(SkillSO,UnityEngine.Color)": [(52, NAME)],
    "System.Void RollPreviewPanel::DisplaySecondaryDice(RollPreviewPanel/DiceUI[],System.Collections.Generic.List`1<CoreDice>,System.Boolean,UnityEngine.Gradient,System.Collections.Generic.List`1<DiceSideSO>,ColorPaletteSO)": [(504, DIE), (666, DIE)],
    "System.String ActionButtonController::GetCoreStat(System.Collections.Generic.List`1<CoreDice>)": [(136, DIE)],
    "System.String ActionButtonController::GetConditionDice(System.Collections.Generic.List`1<CoreDice>,System.Boolean)": [(92, DIE), (254, DIE)],
    "System.String ConditionRewardPreview::DiceTextFromCondition(ConditionSO,ConditionRewardPreview/ConditionSource)": [(59, FULL_FIELD), (146, FULL_FIELD)],
    "System.Boolean ConditionsHUDMan/<HUDInstertWithDelay>d__13::MoveNext()": [(319, FULL_FIELD), (348, NAME)],
    "System.Void InfoPanel::DisplayConditionInfo(ConditionSO,UnityEngine.GameObject,System.Boolean)": [(111, FULL)],
    "System.Void InfoPanel::DisplaySkillInfo(SkillSO,SkillUpgradeMan,UnityEngine.GameObject)": [(248, NAME)],
    "System.Void InfoPanel::DisplayDiceInfo(DiceSideObserver2,DiceTower/DiceTowerState)": [(368, DIE), (524, DIE), (637, DIE)],
    "System.String InfoPanel::ModifyStringWithColor(System.String,SkillAffected,System.Boolean,TargetSource)": [(40, NAME)],
    "System.String InfoPanel::DisplayAllModifiers(StatMan,SkillSO)": [(270, FULL)],
    "System.Void InfoPanel::DisplayConditionDetails()": [(416, NAME)],
    "System.Void InfoPanelDiceFace::DisplayPizzeSideInfoPurchase(DiceFaceInfoDisplay)": [(93, SIDE)],
    "System.Void InfoPanelDiceFace::DisplayPizzaSideInfo(PizzaUpgradeMan,System.Int32)": [(96, SIDE)],
    "System.Void InfoPanelDiceFace::DisplaySideInfo(CharSheetObject,System.Int32)": [(142, SIDE)],
    "System.Void InfoPanelDiceFace::DisplaySideInfoFromDie(DiceSideObserver2)": [(162, SIDE)],
    "System.Void UIConditionDisplayMessage::ConditionGainedDisplay(ConditionSO,System.Int32,SkillResult)": [(170, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionGainedTarget(Condition)": [(73, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionTimeGainedWithCountdownDisplay(Condition)": [(159, FULL), (357, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionDiscoveredDisplay(ConditionSO)": [(182, FULL), (363, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionTimedOutDisplay(Condition)": [(106, FULL)],
}
PROTECTED_SITES = {
    # The same values also name sprites or links used by the game.
    "System.Void RollPreviewPanel::SetPlayerRollText(SkillSO,UnityEngine.Color)": [(69, NAME), (95, NAME)],
    "System.String ActionButtonController::GetConditionDice(System.Collections.Generic.List`1<CoreDice>,System.Boolean)": [(161, DIE)],
    "System.Void InfoPanel::DisplayDiceInfo(DiceSideObserver2,DiceTower/DiceTowerState)": [(190, DIE), (237, DIE), (309, DIE)],
    "System.Void UIConditionDisplayMessage::ConditionGainedDisplay(ConditionSO,System.Int32,SkillResult)": [(125, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionGainedTarget(Condition)": [(51, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionTimeGainedWithCountdownDisplay(Condition)": [(104, FULL), (302, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionDiscoveredDisplay(ConditionSO)": [(137, FULL), (318, FULL)],
    "System.Void UIConditionDisplayMessage::ConditionTimedOutDisplay(Condition)": [(51, FULL)],
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [row[0] for row in csv.reader(stream, strict=True)]


def checked_names(data):
    stem = PROJECT.name + "_display_names_text"
    source = PROJECT / (stem + ".csv")
    translated = PROJECT / (stem + "_translated.csv")
    workspace = PROJECT / "TranslateFiles/display-names"
    report = json.loads((workspace / "TranslateFiles/reports/final_validation.json").read_text(encoding="utf-8"))
    if (report["status"], report["semantic_review"], report["source_sha256"], report["translation_sha256"]) != (
            "passed", "full", sha(source), sha(translated)):
        raise ValueError("Display names must pass formal export validation.")
    originals = read_csv(source)
    targets = read_csv(translated)
    if len(originals) != len(targets) or len(originals) != report["records"]:
        raise ValueError("Display-name row counts differ.")
    approved = approved_names()
    mapping = json.loads((workspace / "display_name_occurrences.json").read_text(encoding="utf-8"))
    assets = {(obj.assets_file.name, obj.path_id): obj for obj in environment(data).objects}
    names = {}
    checked = set()
    for entry in mapping:
        if "ordinal" in entry:
            index = entry["ordinal"] - 1
            original, target = originals[index], targets[index]
        else:
            original = entry["source"]
            target = approved[original]["target"]
        if not target or original in names:
            raise ValueError(f"Missing or duplicate translation: {original}")
        for resource in entry["resources"]:
            identifier, *fields = resource.split("/")
            file, pid = identifier.rsplit("#", 1)
            path = tuple(int(field) if field.isdecimal() else field for field in fields)
            actual = get_value(assets[file, int(pid)].read_typetree(), path)
            if actual != original or resource in checked:
                raise ValueError(f"Invalid display-name resource: {resource}")
            checked.add(resource)
        names[original] = target
    if set(names) != set(originals) | set(approved):
        raise ValueError("Display-name corpus and occurrences are inconsistent.")
    print(f"Verified {len(checked)} original resource values.")
    return names


def build(data, payload, assembly=None):
    names = checked_names(data)
    managed = payload / data.name / "Managed"
    managed.mkdir(parents=True, exist_ok=False)
    sites = [dict(method=method, offset=offset, member=member, translate=translate)
             for locations, translate in ((SITES, True), (PROTECTED_SITES, False))
             for method, entries in locations.items() for offset, member in entries]
    names_path = payload.parent / "names.json"
    sites_path = payload.parent / "sites.json"
    for path, content in ((names_path, names), (sites_path, sites)):
        with path.open("x", encoding="utf-8") as stream:
            json.dump(content, stream, ensure_ascii=False, indent=2)
    source = assembly or data / "Managed/Assembly-CSharp.dll"
    subprocess.run(["dotnet", "run", "--project", str(PROJECT / "RuntimePatch/DisplayNames.csproj"),
                    "--", str(source), str(names_path), str(sites_path), str(managed / source.name)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=GAME_DATA)
    parser.add_argument("--assembly", type=Path, help="Use the prior translated assembly when rebuilding this supplement.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.data.resolve(), args.output.resolve(), args.assembly.resolve() if args.assembly else None)
