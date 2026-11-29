"""Rebuild raised lettering on the book and crate from their approved color art."""
import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from logo_texture import PROJECT, pixel_hash, sha
from prototype_texture import save_manifest
from staged_patch import check_cleanup

PATCH = PROJECT / "ImagePatch"
WORK = PROJECT / "ImageText/work"
MATERIALS = {
    "cd903": ("book-clean-v2", "book-verified-v1", "3d3c", 14, 2.7),
    "342b": ("mixed-clean-v1", "crate-verified-v2", "23c3", 9, 0.85),
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def file_for(manifest, prefix):
    file, = (f for f in manifest["files"] if f["image_id"].startswith(prefix))
    return file


def bound(path, digest):
    if sha(path) != digest:
        raise ValueError(f"Texture authority changed: {path}")
    return Image.open(path).convert("RGBA")


def cleanup(out):
    (out / "images").mkdir(parents=True, exist_ok=False)
    entries, files, translations = [], [], []
    audit = load(WORK / "tiered/decisions.json")["images"]
    for prefix, (clean_dir, verified_dir, color_prefix, padding, height) in MATERIALS.items():
        source, = (WORK/"images").glob(prefix+"*.png")
        key = source.stem
        original = Image.open(source).convert("RGBA")
        if pixel_hash(original) != key or audit[key]["status"] not in ("unreadable","agent_visual_confirmed"):
            raise ValueError("Normal source is unverified")
        clean_manifest = load(PATCH/clean_dir/"IMAGE_PATCH_MANIFEST.json")
        verified = load(PATCH/verified_dir/"IMAGE_PATCH_MANIFEST.json")
        color_clean = file_for(clean_manifest, color_prefix)
        color_final = file_for(verified, color_prefix)
        clean_art = bound(PATCH/clean_dir/color_clean["path"], color_clean["sha256"])
        final_art = bound(PATCH/verified_dir/color_final["path"], color_final["sha256"])
        erase_path = PATCH/clean_dir/color_clean["mask"]
        if sha(erase_path) != color_clean["mask_sha256"] or clean_art.size != original.size:
            raise ValueError("Normal UV and clean color binding mismatch")
        formal = Path(verified["translation_csv"])
        if sha(formal) != verified["translation_csv_sha256"]:
            raise ValueError("Translation authority changed")
        with formal.open(encoding="utf-8-sig",newline="") as f:
            approved = [item[0] for item in csv.reader(f)]
        delta = np.max(np.abs(np.asarray(final_art,dtype=np.int16)-np.asarray(clean_art,dtype=np.int16))[:,:,:3],axis=2)
        alpha = np.zeros(delta.shape,np.uint8)
        pixels = np.array(original)
        orig_mask = np.array(Image.open(erase_path).convert("L"))
        mask = np.zeros(orig_mask.shape,np.uint8)
        for item in verified["entries"]:
            if item["image_id"] != color_final["image_id"]:
                continue
            if approved[item["csv_row"]-1] != item["text"]:
                raise ValueError("Approved color label drifted")
            translations.append(item["text"])
            x1,y1,x2,y2 = map(round,item["box"])
            ys,xs = slice(y1,y2),slice(x1,x2)
            selected = delta[ys,xs]
            scale = max(np.percentile(selected[selected>0],85),1)
            alpha[ys,xs] = np.maximum(alpha[ys,xs], np.minimum(255,selected*255/scale).astype(np.uint8))
            ymax, xmax = mask.shape
            bounds = [max(0,x1-padding),max(0,y1-padding),min(x2+padding,xmax),min(y2+padding,ymax)]
            a,b,c,d = bounds
            mask[b:d,a:c] |= orig_mask[b:d,a:c]
            entries.append(dict(item, image_id=key, csv_row=len(translations), box=bounds,
                                sources=audit[key]["sources"], source_box=item["box"]))
        mask = cv2.dilate(mask,np.ones((padding//2*2+1,padding//2*2+1),np.uint8))
        for channel in (1,2,3):
            values = pixels[:,:,channel]
            restored = cv2.inpaint(values,mask,4,cv2.INPAINT_TELEA)
            if prefix == "342b":
                columns = np.arange(values.shape[1]) % 272
                columns = 36 + np.minimum(columns, 271-columns)
                donor = values[:,columns].astype(np.float32)
                grain = (donor - cv2.GaussianBlur(donor,(0,0),2)) * 0.42
                selected = mask > 0
                restored[selected] = np.clip(restored[selected]+grain[selected],0,255)
            pixels[:,:,channel] = restored
        dest = out/"images"/source.name
        glyph_path = out/f"{prefix}-glyphs.png"
        mask_path = out/f"{prefix}-mask.png"
        Image.fromarray(pixels).save(dest)
        Image.fromarray(alpha).save(glyph_path)
        Image.fromarray(mask).save(mask_path)
        files.append(dict(image_id=key,path=dest.relative_to(out).as_posix(),sha256=sha(dest),
                          source=str(source),source_sha256=sha(source),mask=mask_path.name,mask_sha256=sha(mask_path),
                          glyphs=glyph_path.name,glyph_sha256=sha(glyph_path),height=height,
                          color_manifest_sha256=sha(PATCH/verified_dir/"IMAGE_PATCH_MANIFEST.json")))
    with (out/"combined_approved_translations.csv").open("x",encoding="utf-8-sig",newline="") as f:
        csv.writer(f).writerows([txt] for txt in translations)
    save_manifest(out,dict(stage="cleanup",schema=1,status="awaiting_cleanup_qa",installed=False,
                           entries=entries,files=files))


def draw(clean,qa,out,prefixes):
    source = load(clean/"IMAGE_PATCH_MANIFEST.json")
    chosen = [f["image_id"] for f in source["files"] if f["image_id"].startswith(tuple(prefixes))]
    manifest, snapshot = check_cleanup(clean,qa,chosen)
    (out/"images").mkdir(parents=True,exist_ok=False)
    files=[]
    for f in manifest["files"]:
        im = bound(clean/f["path"],f["sha256"])
        path = clean/f["glyphs"]
        if sha(path) != f["glyph_sha256"]:
            raise ValueError("Glyph snapshot differs from approved color image")
        field = np.asarray(Image.open(path),dtype=np.float32)/255
        field = cv2.GaussianBlur(field,(0,0),f["height"])
        dx = cv2.Sobel(field,cv2.CV_32F,1,0,ksize=3)
        dy = cv2.Sobel(field,cv2.CV_32F,0,1,ksize=3)
        strength = 25 if f["image_id"].startswith("cd903") else 8
        pixels = np.array(im,dtype=np.int16)
        pixels[:,:,3] += np.rint(dx*strength).astype(np.int16)
        pixels[:,:,1] -= np.rint(dy*strength).astype(np.int16)
        pixels[:,:,2] -= np.rint(dy*strength).astype(np.int16)
        dest=out/f["path"]
        Image.fromarray(pixels.clip(0,255).astype(np.uint8)).save(dest)
        files.append(dict(image_id=f["image_id"],path=f["path"],sha256=sha(dest)))
    save_manifest(out,dict(stage="final",schema=1,mode="texture",look="matched",
                           status="awaiting_final_qa",installed=False,entries=manifest["entries"],files=files,
                           cleanup_qa_snapshot=snapshot["snapshot_hash"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--clean",type=Path)
    parser.add_argument("--qa",type=Path)
    parser.add_argument("--prefixes",nargs="+",default=list(MATERIALS))
    opts=parser.parse_args()
    if opts.clean and opts.qa:
        draw(opts.clean,opts.qa,opts.output,opts.prefixes)
    elif opts.clean or opts.qa:
        parser.error("Both --clean and --qa are required to draw")
    else:
        cleanup(opts.output)
