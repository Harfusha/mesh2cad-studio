"""Deterministic actual observed sleeve surfaces, not a ground-truth shortcut."""
from __future__ import annotations
import argparse
from pathlib import Path
import numpy as np

def sleeve_points(outer_radius=15.,bore_radius=6.,height=16.,partial_bore=False,missing_cap=False):
    angles=np.linspace(0.,2*np.pi,96,endpoint=False)
    zsteps=np.linspace(0,height,15)
    data=[]
    for radius in (bore_radius,outer_radius):
        for z in zsteps:
            if partial_bore and radius==bore_radius and z<height*.8:continue
            data.extend([[radius*np.cos(a),radius*np.sin(a),z] for a in angles])
    for z in ((0,) if missing_cap else (0,height)):
        for radius in np.linspace(bore_radius+.35,outer_radius-.35,10):
            data.extend([[radius*np.cos(a),radius*np.sin(a),z] for a in angles])
    return np.array(data,dtype=np.float64)

def save_ply(points,path):
    path=Path(path)
    path.write_text('\n'.join(['ply','format ascii 1.0',f'element vertex {len(points)}',
        'property float x','property float y','property float z','end_header']+
        [' '.join(f'{a:.10f}' for a in row) for row in points])+'\n',encoding='ascii',newline='\n')
    return path

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path(__file__).parent/'synthetic_annular_sleeve.ply')
    a=p.parse_args();save_ply(sleeve_points(),a.output)
