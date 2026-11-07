"""Fully deterministic synthetic plate samples; not physical scan evidence."""
from pathlib import Path
import numpy as np


def points():
    surface=[]
    centers=[(x,y) for x in (-30.,30.) for y in (-10.,10.)]
    for z in (0.,5.):
        for x in np.linspace(-40,40,41):
            for y in np.linspace(-20,20,21):
                if all((x-cx)**2+(y-cy)**2>2.7**2 for cx,cy in centers):
                    surface.append([x,y,z])
    for cx,cy in centers:
        for z in np.linspace(0,5,9):
            for theta in np.linspace(0,2*np.pi,64,endpoint=False):
                surface.append([cx+2.5*np.cos(theta),cy+2.5*np.sin(theta),z])
    return np.array(surface,dtype=float)


def create(path:Path):
    data=points()
    lines=['ply','format ascii 1.0',f'element vertex {len(data)}','property float x',
           'property float y','property float z','end_header']
    lines.extend(' '.join(f'{n:.10f}' for n in row) for row in data)
    path.write_text('\n'.join(lines)+'\n',encoding='ascii')
    return data


if __name__=='__main__':
    dest=Path(__file__).with_name('synthetic_four_hole_plate.ply')
    samples=create(dest)
    print('Generated',dest,'points',len(samples))
