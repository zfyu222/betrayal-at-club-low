"""Embed a licensed Chinese font in Club Low's Unity Resources registry."""
import argparse
from copy import copy
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from UnityPy import load
from UnityPy.classes import PPtr

FONT_NAME = "Club Low CJK"
RESOURCE_KEY = "club-low-localization/chinese"
RESOURCES_FILE = "resources.assets"
REGISTRY_FILE = "globalgamemanagers"


def clone(obj, path_id):
    result = copy(obj)
    result.path_id = path_id
    obj.assets_file.objects[path_id] = result
    return result


def build(data, font_source, output):
    output.mkdir(parents=True, exist_ok=True)
    font_stream = BytesIO()
    with TTFont(font_source) as variable:
        with instantiateVariableFont(variable, {"wght": 400}) as font:
            for record in font["name"].names:
                if record.nameID in (1, 3, 4, 6, 16, 21, 25):
                    record.string = ("ClubLowCJK-Regular" if record.nameID in (3, 6, 25)
                                     else FONT_NAME).encode(record.getEncoding())
            font.save(font_stream)
            cmap = font.getBestCmap()
            chars = set()
            for source in list(Path.cwd().glob("*_text_translated.csv")) + list(Path("TranslateFiles").glob("*/*_text_translated.csv")):
                chars.update(ord(c) for c in source.read_text(encoding="utf-8-sig") if "\u3400" <= c <= "\u9fff")
            missing = chars - cmap.keys()
            if missing:
                raise ValueError("Missing Chinese glyphs: " + "".join(map(chr, sorted(missing))))
    blob = font_stream.getvalue()
    resources = load(str(data / RESOURCES_FILE))
    table = resources.file
    original = table.objects[112]
    if original.type.name != "Font" or original.read().m_Name != "Roboto-Regular":
        raise ValueError("Unexpected font template")
    font_id = max(table.objects) + 1
    embedded = clone(original, font_id).read()
    embedded.m_Name = FONT_NAME
    embedded.m_FontNames = [FONT_NAME]
    embedded.m_FontData = list(blob)
    # Allocate independent dynamic font material and atlas objects.
    material = clone(table.objects[embedded.m_DefaultMaterial.m_PathID], font_id + 1).read()
    atlas = clone(table.objects[embedded.m_Texture.m_PathID], font_id + 2).read()
    atlas.m_Name = FONT_NAME + " Atlas"
    atlas.save()
    pointer = PPtr(m_FileID=0, m_PathID=font_id+2, assetsfile=table)
    material.m_Name = FONT_NAME + " Material"
    material.m_SavedProperties.m_TexEnvs = [
        (name, props) for name, props in material.m_SavedProperties.m_TexEnvs
    ]
    for name, tex_env in material.m_SavedProperties.m_TexEnvs:
        if name == "_MainTex":
            tex_env.m_Texture = pointer
    material.save()
    embedded.m_Texture = pointer
    embedded.m_DefaultMaterial = PPtr(m_FileID=0, m_PathID=font_id+1, assetsfile=table)
    embedded.save()
    (output / RESOURCES_FILE).write_bytes(table.save())

    game = load(str(data / REGISTRY_FILE))
    registry = game.file.objects[13].read()
    if any(name == RESOURCE_KEY for name, _ in registry.m_Container):
        raise ValueError("Chinese font already registered")
    file_id, = [i for i, ref in enumerate(game.file.externals, 1) if ref.path == RESOURCES_FILE]
    registry.m_Container = sorted([*registry.m_Container,
        (RESOURCE_KEY, PPtr(m_FileID=file_id, m_PathID=font_id, assetsfile=game.file))], key=lambda item: item[0])
    registry.save()
    (output / REGISTRY_FILE).write_bytes(game.file.save())

    saved_font = load(str(output / RESOURCES_FILE)).file.objects[font_id].read()
    saved_registry = load(str(output / REGISTRY_FILE)).file.objects[13].read()
    assert bytes(saved_font.m_FontData) == blob and saved_font.m_Name == FONT_NAME
    assert saved_font.m_Texture.m_PathID == font_id + 2
    assert dict(saved_registry.m_Container)[RESOURCE_KEY].m_PathID == font_id
    print(f"Embedded font at resources.assets#{font_id}; {len(chars)} translated Chinese characters covered")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.data, args.font, args.output)
