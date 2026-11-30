from __future__ import annotations

import numpy as np
import pytest
import scan2cad_recovery.auto_cleaning as auto_cleaning
from scan2cad_recovery.auto_cleaning import (
    AutoCleaningError,
    auto_clean_hobby_scan,
    fill_small_mesh_holes,
    find_mesh_boundary_loops,
    snap_points_to_cad_primitives,
    statistical_outlier_removal,
    taubin_mesh_smoothing,
)

pytestmark = pytest.mark.unit


def test_statistical_outlier_removal_removes_floating_dust():
    # Dense sphere + 10 distant floating outliers
    theta, phi = np.mgrid[0 : 2 * np.pi : 20j, 0 : np.pi : 15j]
    x = 10.0 * np.cos(theta) * np.sin(phi)
    y = 10.0 * np.sin(theta) * np.sin(phi)
    z = 10.0 * np.cos(phi)
    sphere_pts = np.vstack([x.ravel(), y.ravel(), z.ravel()]).T

    # Floating dust far from sphere (e.g. at dist 50-100mm)
    dust = np.random.uniform(50, 100, (10, 3))
    noisy_pts = np.vstack([sphere_pts, dust])

    inliers, outliers, metrics = statistical_outlier_removal(noisy_pts, k_neighbors=15, std_ratio=2.0)
    assert len(inliers) >= len(sphere_pts)
    assert len(outliers) >= 8
    assert metrics["removed_outliers"] >= 8
    assert metrics["retained_points"] == len(inliers)


def test_statistical_outlier_parallelizes_large_neighbor_queries(monkeypatch):
    from scipy.spatial import cKDTree as SciPyKDTree

    query_workers = []

    class TrackedTree:
        def __init__(self, points):
            self.tree = SciPyKDTree(points)

        def query(self, *args, **kwargs):
            query_workers.append(kwargs.get("workers", 1))
            return self.tree.query(*args, **kwargs)

    monkeypatch.setattr(auto_cleaning, "cKDTree", TrackedTree)
    rng = np.random.default_rng(20261130)
    statistical_outlier_removal(rng.normal(size=(1_000, 3)))
    statistical_outlier_removal(rng.normal(size=(5_000, 3)))

    assert query_workers == [1, -1]


def test_fill_small_mesh_holes():
    # Plane mesh with one quad hole missing
    # 3x3 grid of vertices (9 vertices, 8 triangles usually, let's make a ring with center hole)
    # 8 vertices on a circle, 1 missing center
    theta = np.linspace(0, 2 * np.pi, 6, endpoint=False)
    inner_r = 5.0
    outer_r = 15.0

    inner_verts = np.column_stack([inner_r * np.cos(theta), inner_r * np.sin(theta), np.zeros(6)])
    outer_verts = np.column_stack([outer_r * np.cos(theta), outer_r * np.sin(theta), np.zeros(6)])
    all_verts = np.vstack([inner_verts, outer_verts])

    # Connect ring faces (6 quads -> 12 triangles)
    faces = []
    for i in range(6):
        i_next = (i + 1) % 6
        o1 = 6 + i
        o2 = 6 + i_next
        faces.append([i, o1, o2])
        faces.append([i, o2, i_next])
    faces = np.array(faces)

    loops = find_mesh_boundary_loops(all_verts, faces)
    assert len(loops) >= 1

    new_v, new_f, metrics = fill_small_mesh_holes(all_verts, faces, max_hole_perimeter_mm=50.0)
    assert metrics["holes_closed"] >= 1
    assert len(new_f) > len(faces)


def test_auto_clean_hobby_scan():
    pts = np.random.uniform(-10, 10, (200, 3))
    res = auto_clean_hobby_scan(pts)
    assert res["cleaned_success"] is True
    assert res["quality_status"] == "CLEANED_READY_FOR_RECONSTRUCTION"
    assert len(res["points"]) > 0


def test_auto_cleaning_error_guards():
    with pytest.raises(AutoCleaningError, match="NONFINITE"):
        bad_pts = np.zeros((20, 3))
        bad_pts[0, 0] = np.nan
        statistical_outlier_removal(bad_pts)


def test_taubin_mesh_smoothing():
    import trimesh

    sphere = trimesh.creation.icosphere(subdivisions=3, radius=10.0)
    verts = np.asarray(sphere.vertices, dtype=np.float64)
    faces = np.asarray(sphere.faces, dtype=np.int64)

    # Add high-frequency micro jitter
    jitter = np.random.default_rng(42).normal(0, 0.05, verts.shape)
    noisy_verts = verts + jitter
    initial_radius = float(np.mean(np.linalg.norm(noisy_verts, axis=1)))

    smoothed = taubin_mesh_smoothing(noisy_verts, faces, iterations=5, lamb=0.5, nu=-0.53)
    final_radius = float(np.mean(np.linalg.norm(smoothed, axis=1)))

    # Taubin smoothing preserves radial volume (no severe shrinkage, radius preserved within 0.1 mm)
    assert np.isclose(initial_radius, final_radius, atol=0.1)

    # Surface noise variance should be reduced
    noisy_var = float(np.var(np.linalg.norm(noisy_verts, axis=1)))
    smooth_var = float(np.var(np.linalg.norm(smoothed, axis=1)))
    assert smooth_var < noisy_var

    # Test integrated in auto_clean_hobby_scan
    res = auto_clean_hobby_scan(noisy_verts, faces=faces, smooth_iterations=3)
    assert res["cleaned_success"] is True
    assert 0 < len(res["points"]) <= len(noisy_verts)


def test_snap_points_to_cad_primitives():
    # 100 points on plane Z = 5.0 with Gaussian noise +-0.05 mm
    rng = np.random.default_rng(42)
    x = rng.uniform(-20, 20, 100)
    y = rng.uniform(-20, 20, 100)
    z = np.full(100, 5.0) + rng.normal(0, 0.05, 100)
    noisy_plane = np.column_stack([x, y, z])

    snapped, metrics = snap_points_to_cad_primitives(noisy_plane, distance_threshold_mm=0.2)
    assert metrics["planes_snapped"] >= 1
    assert metrics["snapped_points"] > 80

    # Points snapped to the plane have distance to that plane essentially zero (< 1e-4 mm)
    from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter
    seg = GeometricPointSegmenter(distance_threshold_mm=0.2)
    seg_res = seg.segment(snapped)
    assert len(seg_res["primitives"]) >= 1
    prim = seg_res["primitives"][0]
    p0 = np.array(prim["plane_point"])
    n = np.array(prim["plane_normal"])
    dist_snapped = (snapped - p0) @ n
    assert np.max(np.abs(dist_snapped)) < 1e-4

    # Test integrated in auto_clean_hobby_scan
    res = auto_clean_hobby_scan(noisy_plane, snap_primitives=True)
    assert res["cleaned_success"] is True
    assert res["primitive_snap_metrics"]["planes_snapped"] >= 1


def test_bilateral_symmetry_healing_integrated():
    # Symmetric dumbbell: two clusters at X=-15 and X=+15, but right side has missing cluster points
    rng = np.random.default_rng(42)
    left_cluster = rng.normal(loc=[-15.0, 0.0, 0.0], scale=1.0, size=(100, 3))
    # Right cluster has half missing
    right_cluster = rng.normal(loc=[15.0, 0.0, 0.0], scale=1.0, size=(40, 3))
    incomplete_pts = np.vstack([left_cluster, right_cluster])

    res = auto_clean_hobby_scan(incomplete_pts, heal_symmetry=True)
    assert res["cleaned_success"] is True
    assert res["symmetry_metrics"]["is_symmetric"] is True
    assert res["symmetry_metrics"]["healed_points"] > 0
    assert len(res["points"]) > len(incomplete_pts)



