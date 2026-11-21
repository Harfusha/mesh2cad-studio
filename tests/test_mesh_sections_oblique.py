"""Tests for oblique (45°) mesh section comparison, relief groove (zápich), and thin-wall/gap validation (§24, S2C-054/056/057)."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.mesh_sections import (
    compare_mesh_sections,
    validate_automatic_mesh_sections,
)

pytestmark = pytest.mark.unit


def _stepped_shaft_with_zapich(with_zapich: bool = True):
    """Synthetic stepped shaft with a 2mm deep undercut / relief groove (zápich).

    Shaft section 1: Z in [0, 10], radius = 10mm
    Undercut (zápich): Z in [10, 12], radius = 8mm (if with_zapich) or 10mm (if filled)
    Shaft section 2: Z in [12, 25], radius = 12mm
    """
    trimesh = pytest.importorskip("trimesh")

    r_zapich = 8.0 if with_zapich else 10.0
    cyl1 = trimesh.creation.cylinder(radius=10.0, height=10.0, sections=32)
    cyl1.apply_translation([0, 0, 5.0])

    cyl_zapich = trimesh.creation.cylinder(radius=r_zapich, height=2.0, sections=32)
    cyl_zapich.apply_translation([0, 0, 11.0])

    cyl2 = trimesh.creation.cylinder(radius=12.0, height=13.0, sections=32)
    cyl2.apply_translation([0, 0, 18.5])

    parts = [cyl1, cyl_zapich, cyl2]
    combined = trimesh.util.concatenate(parts)
    return np.asarray(combined.vertices, dtype=np.float64), np.asarray(combined.faces, dtype=np.int64)


def _box_with_thin_wall_and_gap():
    """Synthetic mesh containing a 0.8mm thin wall and a 1.0mm gap."""
    trimesh = pytest.importorskip("trimesh")

    # Left block [0, 10] x [0, 10] x [0, 10]
    b1 = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    b1.apply_translation([5.0, 5.0, 5.0])

    # Thin middle wall: [11.0, 11.8] x [0, 10] x [0, 10] (thickness = 0.8mm, gap = 1.0mm)
    b_wall = trimesh.creation.box(extents=(0.8, 10.0, 10.0))
    b_wall.apply_translation([11.4, 5.0, 5.0])

    # Right block: [12.8, 22.8] x [0, 10] x [0, 10] (gap = 1.0mm)
    b2 = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    b2.apply_translation([17.8, 5.0, 5.0])

    mesh = trimesh.util.concatenate([b1, b_wall, b2])
    return np.asarray(mesh.vertices, dtype=np.float64), np.asarray(mesh.faces, dtype=np.int64)


def test_oblique_45_degree_section_identical_mesh():
    """45° oblique section on identical geometry yields WITHIN_TOLERANCE and deviation near 0."""
    v, f = _stepped_shaft_with_zapich(with_zapich=True)

    normal_45 = np.array([1.0, 0.0, 1.0]) / math.sqrt(2.0)
    origin = np.array([0.0, 0.0, 11.0])

    res = compare_mesh_sections(
        v, f, v, f,
        plane_origin=origin,
        plane_normal=normal_45,
        sample_spacing_mm=0.2,
        allowed_deviation_mm=0.1,
    )

    assert res["status"] == "WITHIN_TOLERANCE"
    assert res["max_deviation_mm"] < 0.01
    assert res["sample_count"] > 20


def test_oblique_45_degree_detects_undercut_zapich_filling():
    """45° oblique section slicing through relief groove (zápich) detects deviation when filled."""
    v_ref, f_ref = _stepped_shaft_with_zapich(with_zapich=True)
    v_cand, f_cand = _stepped_shaft_with_zapich(with_zapich=False)

    normal_45 = np.array([1.0, 1.0, 0.0]) / math.sqrt(2.0)
    origin = np.array([0.0, 0.0, 11.0])

    res = compare_mesh_sections(
        v_ref, f_ref, v_cand, f_cand,
        plane_origin=origin,
        plane_normal=normal_45,
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.5,
    )

    # Undercut fills create measurable deviation exceeding tolerance
    assert res["status"] == "DEVIATION_EXCEEDED"
    assert res["max_deviation_mm"] >= 0.9

    # Transverse cut directly across Z = 11 detects exact 2.0mm radius difference
    res_transverse = compare_mesh_sections(
        v_ref, f_ref, v_cand, f_cand,
        plane_origin=origin,
        plane_normal=np.array([0.0, 0.0, 1.0]),
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )
    assert res_transverse["status"] == "DEVIATION_EXCEEDED"
    assert abs(res_transverse["max_deviation_mm"] - 2.0) < 0.05


def test_validate_automatic_mesh_sections_with_oblique_enabled():
    """validate_automatic_mesh_sections with include_oblique evaluates 6 axes including XY_45, YZ_45, XZ_45."""
    v, f = _stepped_shaft_with_zapich(with_zapich=True)

    res = validate_automatic_mesh_sections(
        v, f, v, f,
        sample_spacing_mm=0.2,
        allowed_deviation_mm=0.25,
        include_oblique=True,
    )

    assert res["status"] == "WITHIN_TOLERANCE"
    expected_axes = {"X", "Y", "Z", "XY_45", "YZ_45", "XZ_45"}
    assert set(res["axes"]) == expected_axes
    for axis in expected_axes:
        assert res["axes"][axis]["status"] == "WITHIN_TOLERANCE"


def test_validate_automatic_mesh_sections_catches_filled_zapich():
    """validate_automatic_mesh_sections catches filled undercut on Z axis and oblique slices."""
    v_ref, f_ref = _stepped_shaft_with_zapich(with_zapich=True)
    v_cand, f_cand = _stepped_shaft_with_zapich(with_zapich=False)

    res = validate_automatic_mesh_sections(
        v_ref, f_ref, v_cand, f_cand,
        sample_spacing_mm=0.2,
        allowed_deviation_mm=0.5,
        interior_fractions=(0.44,), # Fraction hitting Z = 11.0 (zápich region)
        include_oblique=True,
    )

    assert res["status"] == "INVALID"
    # Z axis or oblique axes must fail
    failing_axes = [k for k, v in res["axes"].items() if v["status"] == "INVALID"]
    assert len(failing_axes) >= 1


def test_thin_wall_and_gap_sections_distinguish_collapsed_geometry():
    """Sections through thin wall and narrow gap detect when wall is erased or gap bridged."""
    trimesh = pytest.importorskip("trimesh")
    v_ref, f_ref = _box_with_thin_wall_and_gap()

    # Candidate with thin wall removed: only b1 and b2
    b1 = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    b1.apply_translation([5.0, 5.0, 5.0])
    b2 = trimesh.creation.box(extents=(10.0, 10.0, 10.0))
    b2.apply_translation([17.8, 5.0, 5.0])
    mesh_collapsed = trimesh.util.concatenate([b1, b2])

    res = compare_mesh_sections(
        v_ref, f_ref,
        np.asarray(mesh_collapsed.vertices), np.asarray(mesh_collapsed.faces),
        plane_origin=np.array([11.4, 5.0, 5.0]), # Slices directly through thin wall
        plane_normal=np.array([1.0, 0.0, 0.0]),
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )

    assert res["status"] in ("DEVIATION_EXCEEDED", "SECTION_MISMATCH")


def test_custom_planes_validation():
    """validate_automatic_mesh_sections supports custom plane tuples in axes['CUSTOM']."""
    v, f = _stepped_shaft_with_zapich(with_zapich=True)

    custom = [
        ([0.0, 0.0, 5.0], [0.0, 0.0, 1.0]),
        ([0.0, 0.0, 11.0], [1.0, 1.0, 1.0]),
    ]
    res = validate_automatic_mesh_sections(
        v, f, v, f,
        sample_spacing_mm=0.2,
        allowed_deviation_mm=0.25,
        custom_planes=custom,
    )

    assert "CUSTOM" in res["axes"]
    assert res["axes"]["CUSTOM"]["status"] == "WITHIN_TOLERANCE"
    assert len(res["axes"]["CUSTOM"]["checks"]) == 2
