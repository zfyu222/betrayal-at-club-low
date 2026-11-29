import json
from pathlib import Path
import sys

p = Path(__file__).resolve().parent
sys.path.insert(0, str(p.parents[1] / "Tools" / "localization"))
from translation_workflow import Workflow

def resolve_review_decisions(snapshot, decisions):
    quarantined={(r['table'],r['index']) for r in decisions['quarantine']}
    merged={}
    for row in decisions['edits']:
        key=(row['table'],row['index'])
        if key in quarantined:
            continue
        if key not in merged:
            merged[key]=row
            continue
        previous=merged[key]
        conflicting={k for k in row['patch'].keys() & previous['patch'].keys()
                     if row['patch'][k]!=previous['patch'][k]}
        if conflicting:
            raise ValueError(f'Conflicting edits for {key}: {conflicting}')
        previous['patch'].update(row['patch'])
        previous['evidence_rows']=sorted(set(previous['evidence_rows']+row['evidence_rows']))
        previous['reason']+=' '+row['reason']
    for i in (1,2):
        row=merged['non_translate',i]
        row['patch']['applicability']={
            'mode':'text','case_sensitive':True,
            'reason':'原文中以独立标记界定对白，RythmicTextDisplay 在渲染前删除这两个原样标记。'}
        row['reason']='仅保留用于对白边界的精确标签，程序按原样匹配，不限定邻接的英文单词。'
    decisions['edits']=list(merged.values())
    return decisions
print(json.dumps(Workflow(p).freeze_glossary(decision_transform=resolve_review_decisions),ensure_ascii=False))


