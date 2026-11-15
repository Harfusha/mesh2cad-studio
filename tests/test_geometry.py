from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pytest
pytestmark = pytest.mark.unit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'fixtures'))
from make_plate import points
from scan2cad_recovery.geometry import plate_proposal,GeometryError
from scan2cad_recovery.cad_worker import check,BuildError


def test_measures_actual_four_holes():
    p=plate_proposal(points())
    assert p['status']=='REVIEW_REQUIRED' and p['topology'].endswith('HYPOTHESIS')
    assert p['parameters']==pytest.approx(dict(length=80,width=40,thickness=5,
        hole_diameter=5,pitch_x=60,pitch_y=20),abs=1e-8)
    assert len(p['quality']['hole_circles'])==4
    assert all(x['angular_coverage_deg']>=300 for x in p['quality']['hole_circles'])


def test_no_walls_means_no_hole_invention():
    scan=points()
    cloud=scan[(scan[:,2]==0)|(scan[:,2]==5)]
    with pytest.raises(GeometryError,match='CYLINDER'):
        plate_proposal(cloud)


def test_wrong_orientation_refused():
    cloud=points()[:,[1,2,0]]
    with pytest.raises(GeometryError,match='ORIENTATION'):
        plate_proposal(cloud)


def test_nonfinite_point_refused():
    cloud=points();cloud[123,0]=np.nan
    with pytest.raises(GeometryError):plate_proposal(cloud)


def test_cad_limits_prevent_invalid_geometry():
    p=dict(length=80.,width=40.,thickness=5.,hole_diameter=5.,pitch_x=60.,pitch_y=20.)
    check(p)
    for key,bad in [('thickness',-5),('hole_diameter',21),('pitch_y',100),('length',float('inf'))]:
        with pytest.raises(BuildError):check({**p,key:bad})
