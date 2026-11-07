"""Conservative, measured coaxial through-bore sleeve candidate [D].

Input must already be expressed in PART_LOCAL or a user-confirmed calibrated
frame. This is a hypothesis supported by two *observed* cylindrical walls and
both end faces; it is never a visibility map or physical-metrology certificate.
"""
from __future__ import annotations
import numpy as np
from .geometry import GeometryError, _circle


def sleeve_proposal(points_mm: np.ndarray) -> dict:
    p=np.asarray(points_mm,dtype=np.float64)
    if p.ndim!=2 or p.shape[1]!=3 or not np.isfinite(p).all():
        raise GeometryError('INVALID_SLEEVE_POINTS')
    if not 600<=len(p)<=500_000:
        raise GeometryError('SLEEVE_POINT_BUDGET')
    lo,hi=p.min(0),p.max(0)
    height=float(hi[2]-lo[2]);xy_extent=hi[:2]-lo[:2]
    if not (.5<=height<=10_000 and np.min(xy_extent)>=3. and
            abs(xy_extent[0]-xy_extent[1])<.03*float(max(xy_extent))):
        raise GeometryError('UNSUPPORTED_SLEEVE_FRAME')
    if abs(lo[2])>max(.08,.003*height):
        raise GeometryError('SLEEVE_DATUM_Z_NOT_ZERO')
    radial=np.hypot(p[:,0],p[:,1])
    middle=p[(p[:,2]>lo[2]+height*.17)&(p[:,2]<hi[2]-height*.17)]
    if len(middle)<350:raise GeometryError('CYLINDER_WALLS_NOT_OBSERVED')
    r=np.hypot(middle[:,0],middle[:,1])
    # One-dimensional bounded deterministic k-means for two concentric walls.
    means=np.array([np.percentile(r,12),np.percentile(r,88)],dtype=float)
    for _ in range(24):
        assign=np.abs(r-means[1])<np.abs(r-means[0])
        if np.min(np.bincount(assign.astype(int),minlength=2))<150:
            raise GeometryError('TWO_CYLINDERS_NOT_OBSERVED')
        updated=np.array([r[~assign].mean(),r[assign].mean()])
        if np.max(np.abs(updated-means))<1e-10:break
        means=updated
    if means[0]<=.4 or means[1]<=means[0]*1.28:
        raise GeometryError('INNER_AND_OUTER_RADIUS_UNRESOLVED')
    if np.min(np.abs(np.column_stack((r-means[0],r-means[1]))),axis=1).max()>max(.2,.025*means[1]):
        raise GeometryError('CYLINDER_WALLS_NOT_COHERENT')
    walls=[]
    for subset in (middle[~assign],middle[assign]):
        if len(subset)<150:raise GeometryError('CYLINDER_WALLS_NOT_OBSERVED')
        circle=_circle(subset)
        if (circle['angular_coverage_deg']<315 or
            circle['axial_coverage_mm']<.55*height or
            circle['rms']>max(.075,.008*circle['radius']) or
            circle['p95']>max(.16,.02*circle['radius'])):
            raise GeometryError('CYLINDER_WALL_COVERAGE_INSUFFICIENT')
        walls.append(circle)
    inner,outer=walls
    if (np.hypot(inner['cx']-outer['cx'],inner['cy']-outer['cy'])>max(.06,outer['radius']*.007) or
        max(abs(inner['cx']),abs(inner['cy']),abs(outer['cx']),abs(outer['cy']))>max(.1,.01*outer['radius'])):
        raise GeometryError('NONCOAXIAL_OR_UNREGISTERED_SLEEVE')
    # Both annular end faces must have actual points across the annular material.
    caps=[]
    for z in (lo[2],hi[2]):
        face=p[np.abs(p[:,2]-z)<max(.04,height*.006)]
        fr=np.hypot(face[:,0],face[:,1])
        face=face[(fr>inner['radius']+(outer['radius']-inner['radius'])*.18)&
                  (fr<inner['radius']+(outer['radius']-inner['radius'])*.82)]
        if len(face)<90:raise GeometryError('BOTH_ANNULAR_END_FACES_NOT_OBSERVED')
        angles=np.mod(np.arctan2(face[:,1],face[:,0]),2*np.pi)
        occupied=np.unique(np.floor(angles/(2*np.pi)*24).astype(int))
        if len(occupied)<20:raise GeometryError('ANNULAR_END_FACE_ANGULAR_COVERAGE')
        caps.append({'count':int(len(face)),'angular_bins_covered':int(len(occupied)),'z_mm':float(z)})
    params={'outer_radius':float(outer['radius']),'bore_radius':float(inner['radius']),'height':height}
    if params['outer_radius']-params['bore_radius']<.5:
        raise GeometryError('SLEEVE_WALL_TOO_THIN')
    return {
        'status':'REVIEW_REQUIRED','family':'COAXIAL_THROUGH_BORE_SLEEVE',
        'frame_id':'PART_LOCAL','parameters':params,
        'parameter_origin':{k:'MEASURED' for k in params},
        'topology':'THROUGH_BORE_CANDIDATE_NOT_INDEPENDENTLY_VERIFIED',
        'uncertainty':{'status':'UNKNOWN','reason':'NO_SPATIAL_BOOTSTRAP_OR_VISIBILITY_MAP'},
        'warnings':['TOPOLOGY_REQUIRES_USER_CONFIRMATION','NO_INDEPENDENT_VISIBILITY_MAP'],
        'quality':{'point_count':len(p),'cylinders':{'inner':inner,'outer':outer},
                   'observed_ends':caps,'bounds_min_mm':lo.tolist(),'bounds_max_mm':hi.tolist()},
    }
