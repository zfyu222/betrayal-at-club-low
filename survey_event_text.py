import json,re,sys
from pathlib import Path
p=Path(__file__).resolve().parent
from extract_text import environment,GAME_DATA
env=environment(GAME_DATA)
methods={'set_text','SetText','SetInfoText','SetDisplayedText','SetNarration','SetDescription','DisplayMessage','DisplayText'}
records=[]
failures=[]
def calls(node,path=()):
    if isinstance(node,dict):
        if node.get('m_MethodName') in methods:
            value=node.get('m_Arguments',{}).get('m_StringArgument')
            if isinstance(value,str) and re.search('[A-Za-z]',value):
                yield path+('m_Arguments','m_StringArgument'),value,node['m_MethodName'],node.get('m_TargetAssemblyTypeName')
        for key,value in node.items():
            yield from calls(value,path+(key,))
    elif isinstance(node,list):
        for index,value in enumerate(node):
            yield from calls(value,path+(index,))
for obj in env.objects:
    if obj.type.name!='MonoBehaviour':
        continue
    head=obj.parse_monobehaviour_head()
    if not head.m_Script.path_id: continue
    script=head.m_Script.read()
    if script.m_AssemblyName not in ('Assembly-CSharp.dll','UnityEngine.UI.dll','Unity.TextMeshPro.dll'):
        continue
    if not any(name.encode() in obj.get_raw_data() for name in methods):
        continue
    try:
        tree=obj.read_typetree()
    except (EOFError, ValueError) as error:
        failures.append([obj.assets_file.name,obj.path_id,script.m_ClassName,str(error)])
        continue
    for path,value,method,target in calls(tree):
        records.append({'file':obj.assets_file.name,'path_id':obj.path_id,'path':path,'source':value,
                        'class':script.m_ClassName,'method':method,'target':target})
(p/'Extracted/event_display_candidates.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
print('Candidates:',len(records),'Read failures:',failures)
for x in records[:45]: print(x['file'],x['path_id'],x['class'],x['method'],x['target'],repr(x['source'])[:140])

