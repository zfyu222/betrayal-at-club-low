from pathlib import Path
from collections import Counter, defaultdict
import json, re, sys
import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

project = Path(__file__).resolve().parent
data = project/'Game'/'Betrayal At Club Low_Data'
files = sorted(f for f in data.iterdir() if f.suffix=='.assets' or re.fullmatch(r'level\d+',f.name))
env = UnityPy.load(*(str(f) for f in files))
env.typetree_generator=TypeTreeGenerator('2021.2.14f1')
env.typetree_generator.load_local_dll_folder(str(data/'Managed'))
report=defaultdict(lambda: [0, Counter(), {}])
errors=Counter()
def visit(x,path=()):
    if isinstance(x,dict):
        for k,v in x.items():
            yield from visit(v,path+(k,))
    elif isinstance(x,list):
        for i,v in enumerate(x):
            yield from visit(v,path+('*',))
    elif isinstance(x,str) and re.search(r'[a-zA-Z]',x):
        yield '.'.join(path),x
for ob in env.objects:
    if ob.type.name!='MonoBehaviour':
        continue
    cls='?'
    try:
        _, ms = ob.parse_monobehaviour_head(), None
        ms=_.m_Script.read()
        cls=ms.m_ClassName
        if ms.m_AssemblyName not in ['Assembly-CSharp.dll','Unity.TextMeshPro.dll','UnityEngine.UI.dll','Assembly-CSharp-firstpass.dll','ZoinksBurger.dll','ScoobyD.dll']:
            continue
        row=report[cls]
        row[0]+=1
        tree=ob.read_typetree()
        for path,x in visit(tree):
            if path=='m_Name': continue
            row[1][path]+=1
            a=row[2].setdefault(path,[])
            if len(a)<5 and x not in a: a.append(x)
    except Exception as exc: errors[(cls,type(exc).__name__,str(exc))]+=1
(project/'Extracted'/'serialized-strings.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
print('classes',len(report),'errors',errors.most_common(14))

