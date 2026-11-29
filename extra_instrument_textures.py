"""Append verified instrument labels without re-rendering earlier texture patches."""
import argparse
import csv
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from prop_label_textures import document, WORK
from scene_sign_textures import draw_word
from staged_patch import check_cleanup
from translation_bridge import validate

PATCH = PROJECT/"ImagePatch"
PREVIOUS = PATCH/"PropLabelSupplement-verified-v1"/"IMAGE_PATCH_MANIFEST.json"
TABLES = {
    "instrument": PROJECT/"TranslateFiles/image-instrument",
    "props": PROJECT/"TranslateFiles/image-props",
    "labels": PROJECT/"TranslateFiles/image-labels",
    "atlas": PROJECT/"TranslateFiles/image-atlas",
}
ADDITIONS = {
    "ce79": ("PILOT",),
    "45ed": ("PHONO/LINE","CF CURVE","CH1","CH2"),
    "0f63": ("pitch adj.","Direct Drive Turntable System"),
}


def source_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        return [r[0] for r in csv.reader(stream)]


def formal(key):
    source, = TABLES[key].glob("*_text.csv")
    target=source.with_name(source.stem+"_translated.csv")
    result=TABLES[key]/"TranslateFiles/image-text/TranslateFiles/reports/final_validation.json"
    originals, targets, _ = validate(source,target,result)
    return originals, targets, sha(result)


def approved_entries(seed, visual_path, output):
    visual=document(visual_path)
    src=visual_path.with_name(visual_path.name.replace(".mapping.json",".csv"))
    if visual["csv_sha256"]!=sha(src):
        raise ValueError("Visual export differs from transcribed rows")
    words=source_rows(src)
    originals, approved, proof=formal("instrument")
    translations=list(approved)
    entries=[]
    for e in document(seed)["entries"]:
        row=e["csv_row"]
        if e["text"]!=approved[row-1]:
            raise ValueError("Unapproved new instrument label")
        entries.append(dict(e,source_text=originals[row-1]))
    proofs=[proof]
    for prefix,key in (("ce79","labels"),("45ed","props"),("0f63","atlas")):
        original,target,certificate=formal(key)
        proofs.append(certificate)
        for phrase in ADDITIONS[prefix]:
            variants=[e for e in visual["regions"] if e["image_id"].startswith(prefix) and words[e["csv_row"]-1]==phrase]
            expected=2 if phrase=="PHONO/LINE" else 1
            if len(variants)!=expected:
                raise ValueError(f"Expected {expected} confirmed locations for {phrase}")
            text=target[original.index(phrase)]
            translations.append(text)
            entries.extend(dict(v,source_text=phrase,text=text,csv_row=len(translations)) for v in variants)
    with output.open("x",encoding="utf-8-sig",newline="") as stream:
        csv.writer(stream).writerows([text] for text in translations)
    return entries,proofs


def before_image(original, key, previous):
    if key.startswith("0f63"):
        return original
    item, = (f for f in previous["files"] if f["image_id"]==key)
    path=PREVIOUS.parent/item["path"]
    if sha(path)!=item["sha256"]:
        raise ValueError("Earlier approved texture has changed")
    return Image.open(path).convert("RGBA")


def erase(original, entries):
    pixels=np.array(original)
    rgb=pixels[:,:,:3].copy()
    mask=np.zeros(rgb.shape[:2],np.uint8)
    for e in entries:
        box=tuple(round(v) for v in e["box"])
        if e["source_text"]=="RF-LEVEL":
            box=(105,450,115,478)
        x1,y1,x2,y2=box
        e["box"]=box
        key=e["image_id"][:4]
        e["rotation"]=90 if key=="ce79" else 0
        crop=rgb[y1:y2,x1:x2]
        gray=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
        if key=="ce79":
            ink=gray<min(145,np.percentile(gray,71)-7)
        else:
            r,_,b=crop.astype(np.int16).transpose(2,0,1)
            ink=(gray>max(51,np.percentile(gray,52)+5)) & (abs(r-b)<45)
        if not ink.any():
            raise ValueError(f"No glyph evidence in {key} at {box}")
        mask[y1:y2,x1:x2] |= cv2.dilate(ink.astype(np.uint8),np.ones((2,2),np.uint8))*255
    pixels[:,:,:3]=cv2.inpaint(rgb,mask,3,cv2.INPAINT_TELEA)
    return Image.fromarray(pixels),Image.fromarray(mask)


def cleanup(seed,visual,out):
    (out/"images").mkdir(parents=True,exist_ok=False)
    entries,proofs=approved_entries(seed,visual,out/"combined_approved_translations.csv")
    previous=document(PREVIOUS)
    files=[]
    for key in sorted({e["image_id"] for e in entries}):
        source=WORK/"images"/f"{key}.png"
        original=Image.open(source).convert("RGBA")
        if pixel_hash(original)!=key:
            raise ValueError("Inspected original texture has changed")
        base=before_image(original,key,previous)
        selected=[e for e in entries if e["image_id"]==key]
        clean,mask=erase(base,selected)
        dest=out/"images"/source.name
        mask_path=out/f"{key[:8]}-mask.png"
        clean.save(dest)
        mask.save(mask_path)
        files.append(dict(image_id=key,path=dest.relative_to(out).as_posix(),sha256=sha(dest),
                          source=str(source),source_sha256=sha(source),mask=mask_path.name,mask_sha256=sha(mask_path)))
    save_manifest(out,dict(schema=1,stage="cleanup",status="awaiting_cleanup_qa",
                           installed=False,entries=entries,files=files,validation_hashes=proofs,previous=sha(PREVIOUS)))


def draw(clean,qa,out):
    manifest,snapshot=check_cleanup(clean,qa)
    (out/"images").mkdir(parents=True,exist_ok=False)
    files=[]
    for item in manifest["files"]:
        image=Image.open(clean/item["path"]).convert("RGBA")
        for e in manifest["entries"]:
            key=e["image_id"]
            if key!=item["image_id"]:
                continue
            x1,y1,x2,y2=e["box"]
            w,h=x2-x1,y2-y1
            if key.startswith("ce79"):
                art=Image.new("RGBA",(h,w))
                text=e["text"]
                if e["source_text"]=="COMPOSITE OUTPUT" and text.endswith("输出"):
                    middle=w//2
                    draw_word(art,text[:-2],(0,0,h,middle),(34,31,27),730)
                    draw_word(art,text[-2:],(0,middle+1,h,w),(34,31,27),730)
                else:
                    draw_word(art,text,(0,1,h,w-1),(34,31,27),720)
                image.alpha_composite(art.transpose(Image.Transpose.ROTATE_270),(x1,y1))
            else:
                draw_word(image,e["text"],(x1,y1+1,x2,y2-1),(227,223,210),700)
        dest=out/item["path"]
        image.save(dest)
        files.append(dict(image_id=item["image_id"],path=item["path"],sha256=sha(dest)))
    save_manifest(out,dict(schema=1,stage="final",mode="texture",look="matched",
                           status="awaiting_final_qa",installed=False,entries=manifest["entries"],files=files,
                           cleanup_qa_snapshot=snapshot["snapshot_hash"],font_sha256=sha(FONT)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--seed",type=Path)
    group.add_argument("--clean",type=Path)
    parser.add_argument("--visual",type=Path)
    parser.add_argument("--qa",type=Path)
    parser.add_argument("--out",required=True,type=Path)
    a=parser.parse_args()
    if a.seed and a.visual:
        cleanup(a.seed,a.visual,a.out)
    elif a.clean and a.qa:
        draw(a.clean,a.qa,a.out)
    else:
        parser.error("Supply --seed and --visual, or --clean and --qa")
