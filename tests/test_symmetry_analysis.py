from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest
import trimesh

from scan2cad_recovery.symmetry_analysis import (
    SymmetryError,
    detect_bilateral_symmetry,
    mirror_and_heal_defects,
    reflect_points_across_plane,
)

pytestmark = pytest.mark.unit

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans"


def test_reflect_points_across_plane():
    pts = np.array([
        [5.0, 3.0, 2.0],
        [10.0, -1.0, 0.0],
    ])
    p0 = np.array([0.0, 0.0, 0.0])
    normal = np.array([1.0, 0.0, 0.0])  # Reflect across X = 0

    refl = reflect_points_across_plane(pts, p0, normal)
    assert np.isclose(refl[0, 0], -5.0)
    assert np.isclose(refl[0, 1], 3.0)
    assert np.isclose(refl[0, 2], 2.0)
    assert np.isclose(refl[1, 0], -10.0)


def test_detect_bilateral_symmetry_synthetic():
    # Symmetric dumbbell: two spheres at X = -10 and X = +10
    rng = np.random.default_rng(42)
    left_sphere = rng.normal(loc=[-10.0, 0.0, 0.0], scale=1.0, size=(100, 3))
    # Exact mirror on the right
    right_sphere = left_sphere.copy()
    right_sphere[:, 0] = -right_sphere[:, 0]

    all_pts = np.vstack([left_sphere, right_sphere])
    res = detect_bilateral_symmetry(all_pts)

    assert res["is_symmetric"] is True
    assert res["symmetry_quality_score"] > 0.90
    assert np.isclose(abs(res["plane_normal"][0]), 1.0, atol=0.1)


def test_detect_bilateral_symmetry_real_greek_helmet():
    helmet_file = FIXTURES_DIR / "greek_helmet.obj"
    assert helmet_file.is_file()

    mesh = trimesh.load(str(helmet_file), force="mesh")
    res = detect_bilateral_symmetry(mesh.vertices)

    assert res["is_symmetric"] is True
    assert res["symmetry_quality_score"] > 0.85
    assert res["mean_symmetry_error_mm"] < 0.10


def test_detect_bilateral_symmetry_real_chair():
    chair_file = FIXTURES_DIR / "chair_model.obj"
    assert chair_file.is_file()

    mesh = trimesh.load(str(chair_file), force="mesh")
    res = detect_bilateral_symmetry(mesh.vertices)

    assert res["is_symmetric"] is True
    assert res["symmetry_quality_score"] > 0.80


def test_mirror_and_heal_defects():
    # Symmetric dumbbell where left half is damaged / cut off
    rng = np.random.default_rng(42)
    left_pts = rng.normal(loc=[-15.0, 0.0, 0.0], scale=2.0, size=(150, 3))
    right_pts = left_pts.copy()
    right_pts[:, 0] = -right_pts[:, 0]

    # Simulate defect: only keep right side + 10 points of left side
    damaged_scan = np.vstack([right_pts, left_pts[:10]])
    assert len(damaged_scan) == 160

    p0 = np.array([0.0, 0.0, 0.0])
    normal = np.array([1.0, 0.0, 0.0])

    healed_pts, meta = mirror_and_heal_defects(
        damaged_scan, plane_point=p0, plane_normal=normal, merge_tolerance_mm=0.5
    )

    assert meta["defect_healed"] is True
    assert meta["recovered_points_count"] >= 130
    assert len(healed_pts) > 280


def test_symmetry_error_guards():
    with pytest.raises(SymmetryError, match="zero length"):
        reflect_points_across_plane(np.zeros((3, 3)), np.zeros(3), np.zeros(3))

    with pytest.raises(SymmetryError, match="At least 8 points"):
        detect_bilateral_symmetry(np.zeros((5, 3)))
