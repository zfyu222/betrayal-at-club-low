"""Render scene decals and prop labels from reviewed image translations."""
import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word
from staged_patch import check_cleanup
from translation_bridge import validate


FOLDERS = {
    "atlas": PROJECT / "TranslateFiles/image-atlas",
    "followup": PROJECT / "TranslateFiles/image-followup",
    "expansion": PROJECT / "TranslateFiles/image-expansion",
    "scene_labels": PROJECT / "TranslateFiles/image-scene-labels",
}
IDs = ("6253", "1c9d", "7434", "235b", "4b63", "161f", "a801")
HAZARD_BOXES = {
    1: (582, 3401, 867, 3467), 2: (1615, 3631, 1769, 3661),
    3: (2554, 3777, 3022, 3889), 4: (2510, 3906, 3053, 3984),
    5: (3798, 3471, 3941, 3577), 6: (140, 3903, 395, 3936),
    7: (105, 671, 381, 767), 8: (3411, 775, 3628, 888),
}
MK2_BOXES = {
    "on": ((49, 1694, 84, 1709), 6),
    "off": ((118, 1722, 148, 1751), -45),
    "pitch adj.": ((1844, 1848, 1936, 1870), 0),
    "Direct Drive Turntable System": ((1378, 1962, 1667, 1981), 0),
    "Power": ((31, 1763, 104, 1811), 138),
}
CURRENCY_BOXES = {
    9: (258, 23, 755, 45), 10: (198, 122, 391, 150),
    12: (164, 558, 855, 590), 13: (343, 699, 672, 844),
}
SPICE_COLORS = {
    25: (57, 17, 8), 26: (249, 223, 170), 27: (53, 64, 16), 28: (56, 57, 37),
    29: (73, 84, 58), 30: (64, 38, 25), 31: (238, 223, 183), 32: (232, 201, 156),
    33: (248, 216, 151), 34: (249, 225, 116), 35: (154, 55, 70), 36: (37, 70, 42),
    37: (37, 70, 42), 38: (60, 65, 41), 39: (108, 78, 45), 40: (46, 51, 47),
}


def read_dump(path):
    return json.loads(path.read_text(encoding="utf-8"))


def csv_inputs(key):
    folder = FOLDERS[key]
    source, = folder.glob("*_text.csv")
    target = source.with_name(source.stem + "_translated.csv")
    report = folder / "TranslateFiles/image-text/TranslateFiles/reports/final_validation.json"
    original, translated, _ = validate(source, target, report)
    return original, translated, report


def render_entries(seed, work_export, full_export, out, labels):
    data = read_dump(seed)
    original, translations, report = csv_inputs("atlas")
    if data["translation_sha256"] != sha(FOLDERS["atlas"] / "betrayal-at-club-low_images_atlas_text_translated.csv"):
        raise ValueError("Unverified atlas translation seed")
    entries = [dict(e, layout_row=e["csv_row"], source_text=original[e["csv_row"]-1])
               for e in data["entries"]]
    proof = [sha(report)]
    subsets = [(full_export, "6253", ("STAY BACK", "UMWI NANO RESEARCH INC"), "followup")]
    if not labels:
        subsets.append((work_export, "7434", ("Power",), "expansion"))
    for export_path, prefix, reused, prior in subsets:
        visual = read_dump(export_path)
        source_path = export_path.with_name(export_path.name.replace(".mapping.json", ".csv"))
        if visual["csv_sha256"] != sha(source_path):
            raise ValueError("Visual confirmation snapshot was changed")
        with source_path.open(encoding="utf-8-sig", newline="") as stream:
            texts = [row[0] for row in csv.reader(stream)]
        old, target, certificate = csv_inputs(prior)
        proof.append(sha(certificate))
        for label in reused:
            evidence, = (e for e in visual["regions"]
                         if e["image_id"].startswith(prefix) and texts[e["csv_row"]-1] == label)
            translations.append(target[old.index(label)])
            entries.append(dict(evidence, source_text=label, text=translations[-1],
                                csv_row=len(translations), layout_row=0))
    if labels:
        manifest = read_dump(labels)
        actual, translated, validated = csv_inputs("scene_labels")
        validation = read_dump(validated)
        if manifest["translation_sha256"] != validation["translation_sha256"]:
            raise ValueError("Scene label seed differs from final approved translation")
        offset = len(translations)
        translations.extend(translated)
        for e in manifest["entries"]:
            row = e["csv_row"]
            label = actual[row-1]
            if label == "COCKTAILS":
                continue
            if e["text"] != translated[row-1]:
                raise ValueError("Scene label entry differs from final approved translation")
            layout_row = 45 if e["image_id"].startswith("161f") else 0
            entries.append(dict(e, source_text=label, csv_row=offset+row, layout_row=layout_row))
        proof.append(sha(validated))
    with (out / "combined_approved_translations.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows([text] for text in translations)
    return entries, proof


def setup(e):
    prefix = e["image_id"][:4]
    row, source = e["layout_row"], e["source_text"]
    box = tuple(round(x) for x in e["box"])
    angle, flip = 0, False
    if prefix == "6253":
        box = HAZARD_BOXES.get(row, box)
        if source == "STAY BACK":
            box = (377, 942, 762, 1015)
        elif source == "UMWI NANO RESEARCH INC":
            box = (253, 1307, 508, 1337)
    if prefix == "7434":
        box, angle = MK2_BOXES[source]
    if prefix == "4b63":
        box = CURRENCY_BOXES.get(row, box)
    if prefix == "1c9d":
        flip = row < 23
        box = {
            21: (371, 993, 453, 1010), 22: (375, 960, 447, 983),
            23: (678, 391, 705, 453), 24: (681, 319, 697, 360),
        }.get(row, box)
    if prefix == "161f":
        flip = True
        left, top, right, bottom = box
        if row == 14:
            box = (left+5, top+2, right-5, bottom-3)
        if row == 15:
            box = (left+16, top-7, right+32, bottom-9)
        if row == 18:
            x = left+107
            box = (x, top-7, x+22, top+12)
        if row == 19:
            x = left+69
            box = (x, top-7, x+29, top+12)
        if row == 45:
            box = (700, 693, 866, 733)
    if prefix == "a801":
        angle = -90
    if prefix == "235b":
        box = {
            25: (54, 179, 175, 243), 26: (358, 160, 452, 182),
            27: (347, 182, 452, 194), 28: (328, 582, 427, 591),
            29: (345, 590, 412, 603), 30: (599, 484, 684, 497),
            31: (609, 508, 696, 541), 35: (88, 922, 158, 942),
            38: (336, 905, 412, 921), 39: (599, 901, 683, 913), 40: (848, 900, 929, 928),
        }.get(row,box)
    e.update(box=box, flip=flip, angle=angle)


def ink(rgb, e):
    key, row, label = e["image_id"][:4], e["layout_row"], e["source_text"]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    if key == "6253":
        mask = gray > 133 if row in (5, 8) else gray < 111
        if row == 7:
            y,x = np.indices(gray.shape)
            left = np.maximum(0, (y-44)*1.07)
            mask &= (x >= left) & (x <= gray.shape[1]-left)
        return mask
    if key == "7434":
        return gray > 2
    if key == "4b63":
        if row == 9:
            return gray < 177
        if row == 11:
            return gray > np.percentile(gray, 42)+3
        if row == 12:
            return gray > 121
        if row == 13:
            return gray < 186
        return gray < 139
    if key == "1c9d":
        if row == 20:
            return gray < 112
        if row in (21,22):
            return gray > 106
        if row == 23:
            return (gray > 185) | ((gray < 123) & (np.abs(r-g) < 55))
        return gray < 101
    if key == "161f":
        if row == 17:
            y,x = np.indices(gray.shape)
            medallion = ((x-gray.shape[1]*.80)/17)**2 + ((y-8)/16)**2 < 1.25
            return (r-g>15) & (g-b>7) & ~medallion
        if row == 14:
            return ((gray > 148) | (gray < 101)) & (g>r+1)
        if row == 15:
            return (r>g+8) & (r>b+17)
        if row == 16:
            return (b>r+6) & (gray>np.percentile(gray,58)+8)
        if row == 45:
            y,x = np.indices(gray.shape)
            return (gray>175) & (x<38) & (y>2) & (y<40)
        return gray < np.percentile(gray, 62)-10
    if key == "a801":
        return gray > np.percentile(gray,53)+5
    if row == 26:
        return (r > g+9) | (gray>179)
    if row == 30:
        return gray < 94
    if row in (31,32,34):
        return (gray > np.percentile(gray,64)+12)
    if row == 33:
        return (gray>157) & ((g-r+50>0) | (r-b>65))
    if row == 35:
        return (r-g>29) & (gray<188)
    return gray < np.percentile(gray, 72)-14


def clean_image(original, entries):
    pixels = np.array(original)
    rgb = pixels[:,:,:3].copy()
    mask = np.zeros(rgb.shape[:2],np.uint8)
    for e in entries:
        setup(e)
        x1,y1,x2,y2 = e["box"]
        local = ink(rgb[y1:y2,x1:x2], e)
        if not local.any():
            raise ValueError(f"No glyph pixels in {e['source_text']} at {(x1,y1,x2,y2)}")
        size = 5 if e["image_id"].startswith("4b63") and e["layout_row"] == 13 else 3
        mask[y1:y2,x1:x2] |= cv2.dilate(local.astype(np.uint8)*255, np.ones((size,size),np.uint8))
        if e["image_id"].startswith("a801"):
            tone = np.percentile(rgb[y1:y2,x1:x2][local],82,axis=0)
            e["ink_color"] = tuple(round(c) for c in tone)
    result = cv2.inpaint(rgb,mask,3,cv2.INPAINT_TELEA)
    for e in entries:
        key, row = e["image_id"][:4], e["layout_row"]
        if not ((key=="161f" and row in (14,15)) or (key=="4b63" and row in (11,12))):
            continue
        x1,y1,x2,y2 = e["box"]
        crop = rgb[y1:y2,x1:x2]
        changed = mask[y1:y2,x1:x2]>0
        light = cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
        if key=="161f" and row==14:
            r,g = crop[:,:,:2].astype(np.int16).transpose(2,0,1)
            donor = (g>r+18) & (light>70) & (light<146)
        else:
            donor = light<np.percentile(light,42)
        for j, row_mask in enumerate(changed):
            palette=crop[max(j-2,0):j+3][donor[max(j-2,0):j+3]]
            if len(palette)>5:
                tone=np.median(palette,axis=0)
                recover = result[y1+j,x1:x2][row_mask]
                result[y1+j,x1:x2][row_mask] = np.rint((recover.astype(np.float32)+tone*2)/3)
    pixels[:,:,:3] = result
    return Image.fromarray(pixels), Image.fromarray(mask)


def cleanup(seed, work_export, full_export, out, labels=None):
    (out / "images").mkdir(parents=True, exist_ok=False)
    entries, proof = render_entries(seed, work_export, full_export, out, labels)
    files = []
    for key in sorted({e["image_id"] for e in entries}):
        if not key.startswith(IDs):
            raise ValueError(f"Unexpected atlas: {key}")
        source = PROJECT / "ImageText/work/images" / f"{key}.png"
        original = Image.open(source).convert("RGBA")
        if pixel_hash(original) != key:
            raise ValueError("Source pixel hash changed")
        selected = [e for e in entries if e["image_id"] == key]
        clean, mask = clean_image(original, selected)
        dest = out / "images" / source.name
        mask_path = out / (key[:8]+"-mask.png")
        clean.save(dest)
        mask.save(mask_path)
        files.append(dict(image_id=key, path=dest.relative_to(out).as_posix(), sha256=sha(dest),
                          source=str(source), source_sha256=sha(source),
                          mask=mask_path.name, mask_sha256=sha(mask_path)))
    save_manifest(out, dict(schema=1, mode="texture", stage="cleanup", installed=False,
                            status="awaiting_cleanup_qa", entries=entries, files=files,
                            proofs=proof, source_seed_sha256=sha(seed)))


def appearance(entry):
    key, row = entry["image_id"][:4], entry["layout_row"]
    if key == "6253":
        return ((251,251,250) if row in (5,8) else (13,13,11)), (790 if row not in (2,4) else 620)
    if key == "7434":
        return (245,244,244), 720
    if key == "1c9d":
        return ((22,20,18) if row in (20,24) else (219,225,214)), 740
    if key == "4b63":
        if row in (11,12):
            return (219,210,174), 790
        return ((72,91,66) if row == 13 else (40,44,32)), 750
    if key == "161f":
        return {14:(212,224,168),15:(224,184,135),16:(134,181,197),
                17:(215,77,38),18:(49,45,28),19:(70,50,31),45:(37,54,113)}[row], 760
    if key == "a801":
        return tuple(entry.get("ink_color",(188,162,137))), 730
    return SPICE_COLORS[row], 720


def place(art, entry):
    key, row = entry["image_id"][:4], entry["layout_row"]
    x1,y1,x2,y2 = entry["box"]
    color, weight = appearance(entry)
    width, height = x2-x1, y2-y1
    if key == "a801":
        layer = Image.new("RGBA", (height,width))
        draw_word(layer,entry["text"],(1,2,height-1,width-2),color,weight,tracking=13)
        art.alpha_composite(layer.transpose(Image.Transpose.ROTATE_90),(x1,y1))
        return
    layer = Image.new("RGBA",(width,height))
    lines = entry["text"].splitlines()
    if key == "161f" and row == 14:
        line, = lines
        lines = [line[:4], line[4:]]
    if key == "161f" and row == 17:
        height = round(height*.76)
        layer = Image.new("RGBA", (width,height))
    stretched = {9:0.48, 11:0.43, 12:0.48, 13:0.48}.get(row,0) if key=="4b63" else 0
    if key == "1c9d" and row in (23,24):
        lines = list(lines[0])
    line_height = height / len(lines)
    for i, line in enumerate(lines):
        top = round(i*line_height+line_height*.13)
        bottom = round((i+1)*line_height-line_height*.10)
        if bottom<=top:
            bottom = top+1
        tracking = 35 if key == "6253" and row in (1, 6, 7, 8) else 10
        if entry["source_text"] == "UMWI NANO RESEARCH INC":
            tracking = 0
        draw_word(layer,line,(1,top,width-1,bottom),color,weight,tracking=tracking,
                  minimum_width=round(width*stretched))
    if key == "4b63" and row == 13:
        pixels = np.asarray(layer).copy()
        yy,xx = np.indices(pixels.shape[:2])
        stripe = ((xx*.8+yy*.6).astype(int)%4 == 0) & (pixels[:,:,3]>0)
        pixels[stripe,3] = (pixels[stripe,3]*0.68).astype(np.uint8)
        layer = Image.fromarray(pixels)
    if entry["angle"]:
        layer = layer.rotate(entry["angle"],resample=Image.Resampling.BICUBIC,expand=True)
        layer.thumbnail((width,height),Image.Resampling.LANCZOS)
    if entry["flip"]:
        layer = layer.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    y = y1 + (y2-y1-layer.height)//2
    if key == "161f" and row == 17:
        y = y2 - layer.height
    art.alpha_composite(layer,(x1+(width-layer.width)//2,y))


def draw(clean, qa, out, prefixes):
    manifest = read_dump(clean / "IMAGE_PATCH_MANIFEST.json")
    keys = [f["image_id"] for f in manifest["files"] if f["image_id"].startswith(tuple(prefixes))]
    if not keys:
        raise ValueError("No atlas selected")
    manifest, snapshot = check_cleanup(clean,qa,keys)
    (out / "images").mkdir(parents=True, exist_ok=False)
    files=[]
    for f in manifest["files"]:
        source=clean/f["path"]
        art=Image.open(source).convert("RGBA")
        for e in manifest["entries"]:
            if e["image_id"]==f["image_id"]:
                place(art,e)
        dest=out/f["path"]
        art.save(dest)
        files.append(dict(image_id=f["image_id"],path=f["path"],sha256=sha(dest)))
    save_manifest(out,dict(schema=1,stage="final",mode="texture",look="matched",installed=False,
                           status="awaiting_final_qa",entries=manifest["entries"],files=files,
                           cleanup_qa_snapshot=snapshot["snapshot_hash"],font_sha256=sha(FONT)))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="stage",required=True)
    clean_parser=sub.add_parser("cleanup")
    clean_parser.add_argument("--seed",required=True,type=Path)
    clean_parser.add_argument("--work-export",required=True,type=Path)
    clean_parser.add_argument("--full-export",required=True,type=Path)
    clean_parser.add_argument("--labels",type=Path)
    clean_parser.add_argument("--out",required=True,type=Path)
    draw_parser=sub.add_parser("draw")
    draw_parser.add_argument("--clean",required=True,type=Path)
    draw_parser.add_argument("--qa",required=True,type=Path)
    draw_parser.add_argument("--out",required=True,type=Path)
    draw_parser.add_argument("--prefixes",nargs="+",default=list(IDs))
    args=vars(parser.parse_args())
    {"cleanup":cleanup,"draw":draw}[args.pop("stage")](**args)
