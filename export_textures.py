from pathlib import Path
import json
import UnityPy

project = Path(__file__).resolve().parent
data = project / 'Game' / 'Betrayal At Club Low_Data'
out = project / 'Extracted' / 'Textures'
out.mkdir(parents=True, exist_ok=True)
provenance = {}
errors = []
empty_atlases = []
for filename in sorted({row[0] for row in json.loads((out.parent/'textures.json').read_text(encoding='utf-8'))}):
    env = UnityPy.load(str(data / filename))
    for obj in env.objects:
        if obj.type.name != 'Texture2D':
            continue
        try:
            tex = obj.read()
            if not tex.m_Width or not tex.m_Height:
                empty_atlases.append([filename, obj.path_id, tex.m_Name])
                continue
            name = f'{filename}_{obj.path_id}.png'
            tex.image.save(out / name)
            provenance[name] = {'asset_file': filename, 'path_id': obj.path_id, 'name': tex.m_Name}
        except Exception as exc:
            errors.append([filename,obj.path_id,str(exc)])
    print(filename, len(provenance), len(errors), flush=True)
(out.parent/'texture-provenance.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8')
(out.parent/'texture-errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2),encoding='utf-8')


(out.parent/'empty-textures.json').write_text(json.dumps(empty_atlases,ensure_ascii=False,indent=2),encoding='utf-8')
