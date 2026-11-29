from pathlib import Path
from collections import Counter
import json,re,UnityPy
p=Path(__file__).resolve().parent
d=p/'Game'/'Betrayal At Club Low_Data'
out=p/'Extracted'
files=[f for f in sorted(d.iterdir()) if f.suffix=='.assets' or re.fullmatch(r'level\d+',f.name)]
env=UnityPy.load(*(str(f) for f in files))
print(UnityPy.__version__,Counter((o.assets_file.unity_version,o.type.name) for o in env.objects).most_common(20),flush=True)
idx=[]; textures=[]
for o in env.objects:
    if o.type.name=='TextAsset':
        x=o.read()
        t=x.m_Script
        (out/'TextAssets').mkdir(exist_ok=True)
        (out/'TextAssets'/f'{o.assets_file.name}_{o.path_id}.txt').write_bytes(t.encode('utf-8','surrogateescape') if isinstance(t,str) else bytes(t))
        idx.append([o.assets_file.name,o.path_id,x.m_Name,len(t)])
    elif o.type.name=='Texture2D':
        x=o.read()
        textures.append([o.assets_file.name,o.path_id,x.m_Name,x.m_Width,x.m_Height])
(out/'textassets.json').write_text(json.dumps(idx,ensure_ascii=False,indent=2),encoding='utf-8')
(out/'textures.json').write_text(json.dumps(textures,ensure_ascii=False,indent=2),encoding='utf-8')
print(len(idx),len(textures))

