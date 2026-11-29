"""Render manuscript, tape, newspaper and device labels on approved scene props."""
import argparse
import json
from pathlib import Path

import cv2
from fontTools.ttLib import TTFont
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import FONT, save_manifest
from scene_sign_textures import draw_word
from staged_patch import check_cleanup

WORK = PROJECT/"ImageText/work"
CALLIGRAPHY = PROJECT.parents[1]/"Tools/Fonts/Handwriting/MaShanZheng-Regular.ttf"
TAPE_FONT = PROJECT.parents[1]/"Tools/Fonts/Handwriting/ZhiMangXing-Regular.ttf"
KEYS = ("a1a6","04f5","108e","45ed","0e37","ea75","ce79","c893","e46e")


def document(path):
    return json.loads(path.read_text(encoding="utf-8"))


def setup(entry):
    key = entry["image_id"][:4]
    row = entry["csv_row"]
    box = tuple(round(v) for v in entry["box"])
    # Tightly isolate ink in the warning. The lightning glyph occupies the adjacent left axis.
    if key == "e46e":
        box = (1653,1833,1701,1930)
    if key == "04f5":
        box = (1174,2352,2035,2528)
    if key == "ce79":
        box = {2:(127,391,137,410),30:(126,62,137,160),31:(111,43,118,74),
               32:(112,89,119,147),33:(121,160,129,190),34:(63,218,72,256),
               35:(86,389,94,420),37:(39,429,49,466)}[row]
    if key == "45ed":
        x1,y1,x2,y2=box
        if row==11 and x1>300:
            box=(x1,y1-4,x2,y2-4)
        if row==12 and x1>375:
            box=(x1-4,y1-3,x2,y2-3)
    entry.update(box=box, rotation=90 if key in ("c893","ce79") else -90 if key=="e46e" else 0)
    return key,row,box


def erase(rgb, entries, original):
    mask=np.zeros(rgb.shape[:2],np.uint8)
    for e in entries:
        key,row,(x1,y1,x2,y2)=setup(e)
        crop=rgb[y1:y2,x1:x2]
        gray=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
        r,g,b=crop.astype(np.int16).transpose(2,0,1)
        if key == "a1a6":
            core = ((r-g>38)&(b<165)) if row==21 else ((gray<199)&(r<228))
            if row!=21:
                # Preserve the paper's horizontal red ruling through the body.
                core &= ~((r-g>18)&(b>142)&(gray>154))
        elif key in ("108e","45ed","c893"):
            core=(gray>max(42 if key!="c893" else 44,np.percentile(gray,60)+6))
            core &= abs(r-b)<53
        elif key=="04f5":
            local = cv2.GaussianBlur(gray,(0,0),14)
            core = (gray<104) | ((gray<143)&(local.astype(np.int16)-gray>34))
        else:
            ceiling = 155 if key in ("ce79","e46e") else 125
            core = gray<min(ceiling,np.percentile(gray,77)-10)
        if not core.any():
            continue
        size=7 if key in ("04f5","ea75") else 5 if key=="a1a6" else 3 if key in ("ce79","e46e") else 1
        extended=cv2.dilate(core.astype(np.uint8),np.ones((size,size),np.uint8))
        if key=="a1a6":
            rules=((r-g>18)&(b>142)&(gray>154)) if row!=21 else (b>187)
            extended[rules]=0
        mask[y1:y2,x1:x2] |= extended*255
    cooked = cv2.inpaint(rgb,mask,5 if rgb.shape[1]>1700 else 3,cv2.INPAINT_TELEA)
    if entries[0]["image_id"].startswith("a1a6"):
        for e in entries:
            x1,y1,x2,y2=e["box"]
            crop=rgb[y1:y2,x1:x2]
            paper=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)>206
            wanted=mask[y1:y2,x1:x2]>0
            for i,selected in enumerate(wanted):
                lo,hi=max(0,i-3),i+4
                bleached=crop[lo:hi][paper[lo:hi]]
                if len(bleached)>18:
                    shade=np.quantile(bleached,.40,axis=0)
                    strip=cooked[y1+i,x1:x2]
                    strip[selected]=np.rint((strip[selected].astype(float)+shade*2)/3)
    if entries[0]["image_id"].startswith(("a1a6","04f5","ea75")):
        # Retain non-directional paper patina inside the repaired ink tracks.
        gray = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
        alt = np.roll(gray, -37 if rgb.shape[1]<1000 else -180,axis=0).astype(np.float32)
        grain = np.clip(alt-cv2.GaussianBlur(alt,(0,0),2),-13,13)
        selected = mask>0
        cooked[selected] = np.clip(cooked[selected].astype(float)+grain[selected,None]*.30,0,255).astype(np.uint8)
    pixels = np.array(original)
    pixels[:,:,:3] = cooked
    return Image.fromarray(pixels),Image.fromarray(mask)


def cleanup(seed,out):
    master=document(seed)
    # Manufacturer evidence identifies the tentative AUDIO OUTPUT as COMPOSITE OUTPUT.
    entries=[e for e in master["entries"] if e["csv_row"]!=36]
    if {e["image_id"][:4] for e in entries}!=set(KEYS):
        raise ValueError("Unexpected props in formally validated image seed")
    (out/"images").mkdir(parents=True,exist_ok=False)
    files=[]
    for key in sorted({e["image_id"] for e in entries}):
        found=[e for e in entries if e["image_id"]==key]
        src=WORK/"images"/f"{key}.png"
        original=Image.open(src).convert("RGBA")
        if pixel_hash(original)!=key:
            raise ValueError("The inspected prop source has changed")
        clean,mask=erase(np.array(original)[:,:,:3].copy(),found,original)
        dest=out/"images"/src.name
        erase_path=out/(key[:8]+"-mask.png")
        clean.save(dest)
        mask.save(erase_path)
        files.append(dict(image_id=key,path=dest.relative_to(out).as_posix(),sha256=sha(dest),
                          source=str(src),source_sha256=sha(src),mask=erase_path.name,mask_sha256=sha(erase_path)))
    save_manifest(out,dict(schema=1,stage="cleanup",status="awaiting_cleanup_qa",
                           installed=False,entries=entries,files=files,source_seed_sha256=sha(seed)))


def text_glyphs(text,box,style,fill):
    f=ImageFont.truetype(str(style),110)
    scratch=Image.new("L",(max(len(text)*122,210),150))
    brush=ImageDraw.Draw(scratch)
    with TTFont(style) as loaded:
        primary=loaded.getBestCmap()
    fallback=ImageFont.truetype(str(FONT),110)
    fallback.set_variation_by_axes([470])
    cursor=5
    for char in text:
        face=f if ord(char) in primary else fallback
        brush.text((cursor,104),char,font=face,fill=255,anchor="ls")
        cursor+=face.getlength(char)
    ink=scratch.crop(scratch.getbbox())
    w,h=box
    aspect_width=round(ink.width*h/ink.height)
    target_w=min(w,max(aspect_width,min(round(w*.70),round(aspect_width*1.18))))
    ink=ink.resize((max(1,target_w),h),Image.Resampling.LANCZOS)
    result=Image.new("RGBA",ink.size,fill)
    result.putalpha(ink.point(lambda x:round(x*.89)))
    return result


def manuscript_lines(text, count):
    semantic_breaks={
        "愿天主、我们主耶稣基督之父受颂赞，": ("愿","天主、","我们主","耶稣基督","之父","受颂赞，"),
        "慈悲之父、赐予一切安慰者；祂在我们遭遇的一切困苦中安慰我们。":
            ("慈悲之父、","赐予一切安慰者；","祂在我们遭遇的","一切困苦中","安慰我们。"),
        "哦，财富与智慧的深奥……": ("哦，财富与","智慧的深奥……"),
    }
    if text in semantic_breaks:
        return semantic_breaks[text]
    punctuation=set("，。；、……")
    splits=[]
    start=0
    for i in range(count):
        pending=count-i
        best=(len(text)-start+pending-1)//pending
        stop=min(len(text),start+best)
        if stop<len(text) and text[stop] in punctuation:
            stop+=1
        splits.append(text[start:stop])
        start=stop
    return [line for line in splits if line]


def place(art,e):
    key=e["image_id"][:4]
    row=e["csv_row"]
    x1,y1,x2,y2=e["box"]
    width,height=x2-x1,y2-y1
    angle=e["rotation"]
    if abs(angle)==90:
        width,height=height,width
    layer=Image.new("RGBA",(width,height))
    lines=e["text"].splitlines()
    if key=="a1a6":
        count={19:6,20:5,21:1,22:2}[row]
        lines=manuscript_lines(e["text"],count)
        tone=(167,43,29) if row==21 else (59,42,26)
        step=height/len(lines)
        for i,line in enumerate(lines):
            h=max(1,round(step*.67))
            glyph=text_glyphs(line,(width-16,h),CALLIGRAPHY,tone)
            layer.alpha_composite(glyph,((width-glyph.width)//2,round(i*step+(step-h)/2)))
    elif key in ("04f5","ea75"):
        font = TAPE_FONT if key=="04f5" else CALLIGRAPHY
        glyph=text_glyphs(lines[0],(round(width*.92),round(height*.72)),font,(49,45,43))
        if key=="04f5":
            glyph=glyph.rotate(3,Image.Resampling.BICUBIC,expand=True)
        layer.alpha_composite(glyph,((width-glyph.width)//2,(height-glyph.height)//2))
    else:
        tone = (231,226,213) if key in ("108e","45ed","c893") and row not in (15,16) else (36,34,29)
        step=height/len(lines)
        for i,line in enumerate(lines):
            top=round(i*step+step*.10)
            bottom=max(top+1,round((i+1)*step-step*.10))
            if width<3:
                raise ValueError("Not enough destination pixels to render text")
            draw_word(layer,line,(0,top,width,bottom),tone,730,tracking=0)
    if angle==90:
        layer=layer.transpose(Image.Transpose.ROTATE_270)
    elif angle==-90:
        layer=layer.transpose(Image.Transpose.ROTATE_90)
    art.alpha_composite(layer,(x1,y1))


def draw(clean,qa,out,prefixes):
    m=document(clean/"IMAGE_PATCH_MANIFEST.json")
    keys=[f["image_id"] for f in m["files"] if f["image_id"].startswith(tuple(prefixes))]
    manifest,snapshot=check_cleanup(clean,qa,keys)
    (out/"images").mkdir(parents=True,exist_ok=False)
    images=[]
    for f in manifest["files"]:
        im=Image.open(clean/f["path"]).convert("RGBA")
        for e in manifest["entries"]:
            if e["image_id"]==f["image_id"]:
                place(im,e)
        dest=out/f["path"]
        im.save(dest)
        images.append(dict(image_id=f["image_id"],path=f["path"],sha256=sha(dest)))
    save_manifest(out,dict(schema=1,stage="final",mode="texture",look="matched",
                           status="awaiting_final_qa",installed=False,entries=manifest["entries"],files=images,
                           cleanup_qa_snapshot=snapshot["snapshot_hash"],
                           font_checksums=[sha(path) for path in (FONT,CALLIGRAPHY,TAPE_FONT)]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    route=parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--seed",type=Path)
    route.add_argument("--clean",type=Path)
    parser.add_argument("--qa",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--prefixes",nargs="+",default=list(KEYS))
    opts=parser.parse_args()
    if opts.seed:
        cleanup(opts.seed,opts.out)
    elif opts.qa:
        draw(opts.clean,opts.qa,opts.out,opts.prefixes)
    else:
        parser.error("Drawing needs cleanup QA")
