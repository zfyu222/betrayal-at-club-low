"""Replace the extruded English lettering in the original Unity neon sign mesh."""
import argparse
import csv
import json
from pathlib import Path
import struct

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import shapely
from shapely.geometry import Polygon
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler
from UnityPy.helpers.ResourceReader import get_resource_data

from extract_text import PROJECT, GAME_DATA, environment
from logo_texture import sha
from prototype_texture import FONT

ASSET = "sharedassets0.assets"
MESH = 1462
SURFACE = 871
TYPE = "neon_B_baked_Cylinder.001_cables_0"
FONT_REGION = (-2.6173, -2.6658, 3.012, 3.445, -2.58, 0.08)
TABLE = PROJECT/"TranslateFiles/image-scene-labels"


def read_table(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return [row[0] for row in csv.reader(f)]


def sign_label():
    source, = TABLE.glob("*_text.csv")
    translated = source.with_name(source.stem+"_translated.csv")
    validation = TABLE/"TranslateFiles/image-text/TranslateFiles/reports/final_validation.json"
    proof = json.loads(validation.read_text(encoding="utf-8"))
    if proof["status"]!="passed" or proof["semantic_review"]!="full" or sha(source)!=proof["source_sha256"] or sha(translated)!=proof["translation_sha256"]:
        raise ValueError("An independently approved neon caption is required")
    return read_table(translated)[read_table(source).index("COCKTAILS")], sha(validation)


def non_letter_faces(vertices, faces):
    _, mapping = np.unique(np.round(vertices,5),axis=0,return_inverse=True)
    parents = list(range(int(mapping.max())+1))

    def root(n):
        while parents[n]!=n:
            parents[n] = parents[parents[n]]
            n = parents[n]
        return n

    for a,b,c in mapping[faces]:
        parents[root(b)]=root(a)
        parents[root(c)]=root(a)
    groups = np.array([root(n) for n in mapping[faces[:,0]]])
    keep = np.ones(len(faces),dtype=bool)
    for group in np.unique(groups):
        use = groups==group
        local = vertices[np.unique(faces[use].ravel())]
        lo,hi = local.min(0),local.max(0)
        if lo[0]>=-2.672 and lo[1]>=2.995 and hi[1]<=3.462 and lo[2]>=-3.14 and hi[2]<=.611:
            keep[use] = False
    if not 900 < np.count_nonzero(~keep) < 1900:
        raise ValueError("Unexpected number of old letter faces")
    return faces[keep], int(np.count_nonzero(~keep))


def glyph_polygons(text):
    font = ImageFont.truetype(str(FONT),180)
    font.set_variation_by_axes([760])
    stamp = Image.new("L",(len(text)*229+40,260))
    brush = ImageDraw.Draw(stamp)
    for i,glyph in enumerate(text):
        brush.text((12+i*229,9),glyph,font=font,fill=255)
    mask=np.asarray(stamp.crop(stamp.getbbox()))
    contours, hierarchy = cv2.findContours((mask>=122).astype(np.uint8),cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        raise ValueError("Missing glyph outlines")
    depth = hierarchy[0]
    loops=[cv2.approxPolyDP(c,.65,True)[:,0,:] for c in contours]
    for i, family in enumerate(depth):
        if family[3]!=-1 or len(loops[i])<3:
            continue
        holes = [p for j,p in enumerate(loops) if depth[j,3]==i and len(p)>=3]
        poly = Polygon(loops[i], holes)
        if poly.is_valid and poly.area>4:
            yield shapely.geometry.polygon.orient(poly), mask.shape


def neon_geometry(text):
    front,back,y1,y2,z1,z2 = FONT_REGION
    records = []
    triangles = []

    def pos(depth, point, shape):
        return depth,y2-point[1]/(shape[0]-1)*(y2-y1),z1+point[0]/(shape[1]-1)*(z2-z1)

    def add_face(points, normal):
        a,b,c = points
        edge_normal=np.cross(np.subtract(b,a),np.subtract(c,a))
        if np.dot(edge_normal,normal)<0:
            points = (a,c,b)
        start=len(records)
        for x,y,z in points:
            u=.663 + (z-z1)/(z2-z1)*.015
            v=.327 + (y-y1)/(y2-y1)*.021
            record=bytearray(32)
            struct.pack_into("<3f",record,0,x,y,z)
            struct.pack_into("<3e",record,12,*normal)
            tangent = (0,0,1,1) if normal[0] else (1,0,0,1)
            struct.pack_into("<4e",record,20,*tangent)
            struct.pack_into("<2e",record,28,u,v)
            records.append(record)
        triangles.append((start,start+1,start+2))

    for poly,shape in glyph_polygons(text):
        for face in shapely.constrained_delaunay_triangles(poly).geoms:
            path=list(face.exterior.coords)[:3]
            add_face([pos(front,p,shape) for p in path],(1,0,0))
            add_face([pos(back,p,shape) for p in path],(-1,0,0))
        for ring in (poly.exterior,*poly.interiors):
            for pa,pb in zip(ring.coords[:-1],ring.coords[1:],strict=True):
                a,b=pos(front,pa,shape),pos(front,pb,shape)
                c,d=pos(back,pb,shape),pos(back,pa,shape)
                dy,dz=b[1]-a[1],b[2]-a[2]
                normal=np.array([0,dz,-dy],dtype=float)
                normal/=np.linalg.norm(normal)
                add_face([a,b,c],normal)
                add_face([a,c,d],normal)
    if not triangles:
        raise ValueError("No usable glyph faces")
    return b"".join(records),np.asarray(triangles,dtype=np.uint16)


def preview(vertices, uv, faces, texture, path, reverse=False):
    z, y = vertices[:,2],vertices[:,1]
    scale=310
    points=np.float32([(10+(h-z.min())*scale,10+(y.max()-v)*scale) for h,v in zip(z,y,strict=True)])
    width,height=np.ceil(points.max(0)+10).astype(int)
    canvas=np.zeros((height,width,3),np.uint8)
    for face in sorted(faces,key=lambda f:vertices[f,0].mean()*(-1 if reverse else 1)):
        out = points[face]
        if abs(cv2.contourArea(out))<.35:
            continue
        lo=np.floor(out.min(0)).astype(int)
        w,h=(np.ceil(out.max(0)).astype(int)-lo+1)
        x,y=lo
        projected=out-lo.astype(np.float32)
        sample=uv[face].copy().astype(np.float32)
        sample[:,1]=1-sample[:,1]
        sample*=np.float32([texture.shape[1]-1,texture.shape[0]-1])
        if abs(cv2.contourArea(sample))<1e-5:
            p=np.rint(sample.mean(0)).astype(int)
            color=texture[p[1]%texture.shape[0],p[0]%texture.shape[1]]
            tile=np.tile(color[None,None,:],(h,w,1))
        else:
            matrix=cv2.getAffineTransform(sample,projected)
            tile=cv2.warpAffine(texture,matrix,(w,h),borderMode=cv2.BORDER_WRAP)
        mask=np.zeros((h,w),np.uint8)
        cv2.fillConvexPoly(mask,np.rint(projected).astype(np.int32),255)
        canvas[y:y+h,x:x+w][mask>0]=tile[mask>0]
    if reverse:
        canvas=canvas[:,::-1]
    Image.fromarray(canvas).save(path)


def run(out, payload=None, approved_hash=None):
    env=environment(GAME_DATA)
    items={o.path_id:o for o in env.objects if o.assets_file.name==ASSET and o.path_id in (MESH,SURFACE)}
    obj=items[MESH]
    mesh=obj.read()
    if mesh.m_Name!=TYPE or mesh.m_VertexData.m_VertexCount!=3910 or len(mesh.m_SubMeshes)!=1 or len(mesh.m_IndexBuffer)!=21408:
        raise ValueError("Original neon mesh has changed or was already replaced")
    stream=mesh.m_StreamData
    raw=bytes(get_resource_data(stream.path,obj.assets_file,stream.offset,stream.size))
    if len(raw)!=125120 or len(raw)!=mesh.m_VertexData.m_VertexCount*32:
        raise ValueError("Source neon mesh layout differs")
    h=MeshHandler(mesh)
    h.process()
    verts=np.asarray(h.m_Vertices)
    uv=np.asarray(h.m_UV0)
    old_faces=np.frombuffer(bytes(mesh.m_IndexBuffer),dtype="<u2").reshape(-1,3)
    keep,removed=non_letter_faces(verts,old_faces)
    text,validation=sign_label()
    new_raw,new_faces=neon_geometry(text)
    faces=np.vstack([keep,new_faces+len(verts)])
    check_xyz=np.column_stack([np.frombuffer(new_raw,dtype=np.dtype("<f4"))[i::8] for i in range(3)])
    check_uv=np.array([struct.unpack_from("<2e",new_raw,i+28) for i in range(0,len(new_raw),32)])
    if len(check_xyz)+len(verts)>=65536 or not np.all(check_xyz>=verts.min(0)-1e-5) or not np.all(check_xyz<=verts.max(0)+1e-5):
        raise ValueError("Glyph geometry exceeds the original mesh bounds or index range")
    merged_xyz=np.vstack([verts,check_xyz])
    merged_uv=np.vstack([uv,check_uv])
    out.mkdir(parents=True,exist_ok=False)
    texture=np.asarray(items[SURFACE].read().image.convert("RGB"))
    preview(verts,uv,old_faces,texture,out/"before.png")
    preview(verts,uv,keep,texture,out/"cleanup.png")
    preview(merged_xyz,merged_uv,faces,texture,out/"front.png")
    preview(merged_xyz,merged_uv,faces,texture,out/"reverse.png",True)
    digest=sha(out/"front.png")
    print(f"{len(keep)} preserved + {len(new_faces)} localized faces; removed {removed} old faces; preview {digest}",flush=True)
    report=dict(asset=ASSET,path_id=MESH,mesh=TYPE,label=text,validation=validation,preview_sha256=digest,
                retained_faces=len(keep),removed_letter_faces=removed,localized_faces=len(new_faces),
                roundtrip=False)
    if payload:
        if digest!=approved_hash:
            raise ValueError("Build preview differs from the approved preview")
        mesh.m_VertexData.m_DataSize=raw+new_raw
        mesh.m_VertexData.m_VertexCount=len(merged_xyz)
        stream.offset=stream.size=0
        stream.path=""
        mesh.m_IndexBuffer=faces.astype("<u2").tobytes()
        mesh.m_SubMeshes[0].indexCount=faces.size
        mesh.m_SubMeshes[0].vertexCount=len(merged_xyz)
        mesh.save()
        payload.mkdir(parents=True,exist_ok=False)
        dest=payload/ASSET
        dest.write_bytes(obj.assets_file.save())
        saved={o.path_id:o for o in UnityPy.load(str(dest)).objects}
        if set(saved)!=set(obj.assets_file.objects):
            raise ValueError("Unity file object set changed")
        check=saved[MESH].read()
        handler=MeshHandler(check);handler.process()
        if bytes(check.m_IndexBuffer)!=bytes(mesh.m_IndexBuffer) or bytes(check.m_VertexData.m_DataSize)!=raw+new_raw or not np.allclose(handler.m_Vertices,merged_xyz):
            raise ValueError("Saved neon mesh failed verification")
        report["roundtrip"]=True
        report["payload_sha256"]=sha(dest)
    (out/"mesh_validation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--payload",type=Path)
    cli.add_argument("--approved-hash")
    opts=cli.parse_args()
    if bool(opts.payload)!=bool(opts.approved_hash):
        cli.error("Payload build needs an approved preview hash")
    run(opts.out,opts.payload,opts.approved_hash)
