"""Read-only bounded 3D viewer sample, isolated from HTTP process [D].

This preview is deliberately NOT surface observability, registration, or
metrology. For mesh bounding coordinates the exact vertex extrema are used.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import numpy as np
from .importers import load_scan,ScanError
from .frame_registration import transform_points,verify_document,RegistrationError

MAX_PREVIEW_MESH_VERTICES=1_000_000


def preview(path:Path,kind:str,scale:float,max_points:int,registration:dict|None=None)->dict:
    if not math.isfinite(scale) or not 0<scale<=1e6:
        raise ValueError('INVALID_CALIBRATION')
    if not 100<=max_points<=5000:raise ValueError('INVALID_PREVIEW_BUDGET')
    pts=transform_points(load_scan(path,kind)*scale,registration)
    lower=pts.min(axis=0);upper=pts.max(axis=0)
    source='ALL_RAW_PLY_POINTS'
    open_boundary=None
    if kind in ('obj','stl'):
        import trimesh
        # Binary STL stores three independent vertex records per triangle.
        # Welding duplicates first keeps large real-world scans below the
        # preview vertex budget while preserving their exact mesh envelope.
        mesh=trimesh.load(path,file_type=kind,force='mesh',process=True)
        vertices=np.asarray(mesh.vertices,dtype=np.float64)
        if vertices.ndim!=2 or vertices.shape[1]!=3 or not 3<=len(vertices)<=MAX_PREVIEW_MESH_VERTICES or not np.isfinite(vertices).all():
            raise ScanError('INVALID_MESH_VERTICES')
        exact=transform_points(vertices*scale,registration)
        lower=np.minimum(lower,exact.min(axis=0))
        upper=np.maximum(upper,exact.max(axis=0))
        source='EXACT_MESH_VERTEX_ENVELOPE'
        if hasattr(mesh,'faces') and len(mesh.faces):
            counts=np.bincount(mesh.edges_unique_inverse)
            edges=mesh.edges_unique[counts==1]
            edge_count=len(edges)
            if edge_count>256:
                edges=edges[np.linspace(0,edge_count-1,256,dtype=np.int64)]
            midpoints=vertices[edges].mean(axis=1)
            shown=transform_points(midpoints*scale,registration) if len(midpoints) else midpoints
            open_boundary={'edge_count':int(edge_count),'display_points':shown.round(5).tolist()}
    idx=np.linspace(0,len(pts)-1,min(len(pts),max_points),dtype=np.int64)
    sampled=pts[idx]
    return {
        'status':'PREVIEW_ONLY','source_kind':kind,
        'total_sampled_surface_points':int(len(pts)),'display_point_count':len(sampled),
        'display_points':sampled.round(5).tolist(),
        'open_boundary':open_boundary,
        'bounds':{'min':lower.round(7).tolist(),'max':upper.round(7).tolist(),
                  'extents':(upper-lower).round(7).tolist(),'source':source},
        'warnings':['NOT_METROLOGY','NOT_SURFACE_OBSERVABILITY']+([] if registration else ['NOT_A_CONFIRMED_PART_LOCAL_FRAME']),
    }


def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument('--source',type=Path,required=True)
    ap.add_argument('--kind',choices=['ply','obj','stl'],required=True)
    ap.add_argument('--scale',type=float,required=True)
    ap.add_argument('--max-points',type=int,required=True)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--registration',type=Path)
    args=ap.parse_args(argv)
    try:
        registration=json.loads(args.registration.read_text(encoding='utf-8')) if args.registration else None
        result=preview(args.source,args.kind,args.scale,args.max_points,registration)
    except (ValueError,ScanError,TypeError,OSError,RegistrationError) as exc:
        print(json.dumps({'status':'REFUSED','reason':str(exc)}))
        return 2
    args.output.write_text(json.dumps(result,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n')
    print(json.dumps({'status':'PREVIEW_ONLY','points':result['display_point_count']}))
    return 0

if __name__=='__main__':raise SystemExit(main())
