"""Inventory Unity sprite crops and their backing textures for visual review."""
import json
from pathlib import Path

from extract_text import PROJECT, GAME_DATA, environment

env = environment(GAME_DATA)
sprites = []
unresolved = []
for obj in env.objects:
    if obj.type.name != "Sprite":
        continue
    sprite = obj.read()
    texture = sprite.m_RD.texture
    if not texture.path_id:
        unresolved.append([obj.assets_file.name, obj.path_id, sprite.m_Name])
        continue
    try:
        target = texture.deref()
    except (KeyError, FileNotFoundError, ValueError):
        unresolved.append([obj.assets_file.name, obj.path_id, sprite.m_Name])
        continue
    box = sprite.m_RD.textureRect
    sprites.append({
        "asset_file": obj.assets_file.name,
        "path_id": obj.path_id,
        "name": sprite.m_Name,
        "texture_asset_file": target.assets_file.name,
        "texture_path_id": target.path_id,
        "rect_x_y_w_h_bottom_left": [box.x, box.y, box.width, box.height],
        "has_atlas_reference": bool(sprite.m_SpriteAtlas and sprite.m_SpriteAtlas.path_id),
    })
output = PROJECT / "Extracted" / "sprite-provenance.json"
output.write_text(json.dumps({"sprites": sprites, "unresolved": unresolved}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"{len(sprites)} sprite references, {len(unresolved)} unresolved")

