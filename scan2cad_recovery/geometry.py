"""Measured four-hole plate proposal; no invented holes or automatic confirmation."""
from __future__ import annotations
import numpy as np


class GeometryError(ValueError):
    pass


def _clusters(points:np.ndarray,eps:float)->list[np.ndarray]:
    """Bounded deterministic voxel connectivity on observed XY wall positions.

    A naive radius-neighbor-pairs query on dense scans can produce O(N^2)
    edges and exhaust memory. XY cell de-duplication bounds the degree of each
    graph node regardless of duplicate source samples.
    """
    cell_size=eps/2
    voxel=np.floor(points[:,:2]/cell_size).astype(np.int64)
    unique,inverse=np.unique(voxel,axis=0,return_inverse=True)
    if len(unique)>60_000:raise GeometryError('CYLINDER_COMPONENT_BUDGET')
    indices={(int(x),int(y)):i for i,(x,y) in enumerate(unique)}
    parents=list(range(len(unique)))
    def root(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]];i=parents[i]
        return i
    for i,(x,y) in enumerate(unique):
        # All candidate neighboring cells within a 2.5*eps envelope; this is
        # a proximity *grouping* only, the circle fit remains independent.
        for dx in range(-2,3):
            for dy in range(-2,3):
                j=indices.get((int(x)+dx,int(y)+dy))
                if j is not None and j<i:
                    a,b=root(i),root(j)
                    if a!=b:parents[max(a,b)]=min(a,b)
    grouped={}
    for point_idx,cell_idx in enumerate(inverse):
        grouped.setdefault(root(int(cell_idx)),[]).append(point_idx)
    return [points[ids] for ids in grouped.values() if len(ids)>=40]


def _circle(points:np.ndarray):
    x=points[:,0];y=points[:,1]
    m=np.column_stack((2*x,2*y,np.ones(len(x))))
    sol,resid,rank,_=np.linalg.lstsq(m,x*x+y*y,rcond=None)
    if rank<3:raise GeometryError('DEGENERATE_CIRCLE')
    cx,cy=sol[:2];r2=sol[2]+cx*cx+cy*cy
    if r2<=0:raise GeometryError('INVALID_RADIUS')
    radius=float(np.sqrt(r2))
    residual=np.hypot(x-cx,y-cy)-radius
    theta=np.sort(np.mod(np.arctan2(y-cy,x-cx),2*np.pi))
    max_gap=float(np.max(np.diff(np.append(theta,theta[0]+2*np.pi))))
    angular=float(360*(1-max_gap/(2*np.pi)))
    return dict(cx=float(cx),cy=float(cy),radius=radius,rms=float(np.sqrt(np.mean(residual**2))),
                p95=float(np.percentile(np.abs(residual),95)),angular_coverage_deg=angular,
                axial_coverage_mm=float(np.ptp(points[:,2])),sample_count=len(points))


def plate_proposal(points_mm:np.ndarray)->dict:
    points=np.asarray(points_mm,dtype=np.float64)
    if points.ndim!=2 or points.shape[1]!=3 or not np.isfinite(points).all():
        raise GeometryError('INVALID_POINT_CLOUD')
    if len(points)<300 or len(points)>500_000:raise GeometryError('PLATE_POINT_BUDGET')
    lo=points.min(axis=0);hi=points.max(axis=0);size=hi-lo
    length,width,thickness=(float(n) for n in size)
    if not (length>width*1.25 and width>thickness*3 and thickness>=0.25):
        raise GeometryError('UNSUPPORTED_PLATE_ORIENTATION')
    # We require near-boundary top and bottom samples and actual cylindrical
    # walls spanning the thickness. Hole positions are never fabricated.
    zone=(points[:,2]>lo[2]+thickness*.15)&(points[:,2]<hi[2]-thickness*.15)
    wall=points[zone]
    border=max(2.,min(width,length)*.09)
    wall=wall[(wall[:,0]>lo[0]+border)&(wall[:,0]<hi[0]-border)&
              (wall[:,1]>lo[1]+border)&(wall[:,1]<hi[1]-border)]
    if len(wall)<160:raise GeometryError('INSUFFICIENT_CYLINDER_WALL_EVIDENCE')
    if len(wall)>120_000:raise GeometryError('CYLINDER_WALL_POINT_BUDGET')
    groups=_clusters(wall,eps=max(.5,min(width,length)*.015))
    if len(groups)!=4:raise GeometryError('FOUR_HOLE_WALLS_NOT_OBSERVED')
    circles=sorted((_circle(g) for g in groups),key=lambda c:(c['cy'],c['cx']))
    radii=np.array([x['radius'] for x in circles]);zs=np.array([x['axial_coverage_mm'] for x in circles])
    if (min(x['angular_coverage_deg'] for x in circles)<270 or
        max(x['rms'] for x in circles)>max(.2,float(np.mean(radii))*.025) or
        np.ptp(radii)>max(.2,np.mean(radii)*.05) or min(zs)<thickness*.5):
        raise GeometryError('HOLE_WALL_GEOMETRY_INSUFFICIENT')
    centers=np.array([[x['cx'],x['cy']] for x in circles])
    xs=sorted(centers[:,0]);ys=sorted(centers[:,1]);xmid=np.mean(xs);ymid=np.mean(ys)
    pitch_x=(xs[2]+xs[3]-xs[0]-xs[1])/2;pitch_y=(ys[2]+ys[3]-ys[0]-ys[1])/2
    if (pitch_x<2*np.mean(radii) or pitch_y<2*np.mean(radii) or
        abs(xmid-(hi[0]+lo[0])/2)>max(.2,length*.01) or
        abs(ymid-(hi[1]+lo[1])/2)>max(.2,width*.01)):
        raise GeometryError('NON_RECTANGULAR_OR_OFFCENTER_HOLE_LAYOUT')
    expected={(sx,sy) for sx in (-1,1) for sy in (-1,1)}
    actual={(int(np.sign(x-xmid)),int(np.sign(y-ymid))) for x,y in centers}
    if actual!=expected:raise GeometryError('NON_RECTANGULAR_HOLE_PATTERN')
    if length<=pitch_x+2*np.mean(radii) or width<=pitch_y+2*np.mean(radii):
        raise GeometryError('HOLES_OUTSIDE_PLATE')
    params={'length':length,'width':width,'thickness':thickness,
            'hole_diameter':float(2*np.mean(radii)),'pitch_x':float(pitch_x),'pitch_y':float(pitch_y)}
    return {
      'status':'REVIEW_REQUIRED',
      'frame_id':'PART_LOCAL',
      'family':'PLATE_FOUR_HOLES',
      'parameters':params,
      'parameter_origin':{k:'MEASURED' for k in params},
      'uncertainty':{'status':'UNKNOWN','reason':'CALIBRATION_AND_SPATIAL_BOOTSTRAP_UNAVAILABLE'},
      'topology':'FOUR_THROUGH_HOLES_HYPOTHESIS',
      'warnings':['PATTERN_TOPOLOGY_REQUIRES_USER_CONFIRMATION','NO_INDEPENDENT_VISIBILITY_MAP'],
      'quality':{'hole_circles':circles,'point_count':int(len(points)),
                 'bounds_min_mm':lo.tolist(),'bounds_max_mm':hi.tolist()},
    }
