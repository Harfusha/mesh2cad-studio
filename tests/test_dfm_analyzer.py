"""Tests for dfm_analyzer (Pillar 26)."""
from __future__ import annotations

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.dfm_analyzer import DFMAnalyzer, analyze_dfm

pytestmark = pytest.mark.unit


def test_dfm_cube():
    box = trimesh.creation.box(extents=(20, 20, 20))
    res = analyze_dfm(box.vertices, box.faces)
    assert res["status"] == "DFM_ASSESSED"
    assert "printable_fdm" in res
    assert "machinable_cnc" in res
    assert res["moldable_injection"] is False, "Cube with vertical 0-deg walls must not be moldable without draft"
    assert res["overhang_area_mm2"] == 0.0, "Cube resting on build plate contact plane must not report overhang"
    assert isinstance(res["warnings"], list)
    assert isinstance(res["recommendations"], list)


def test_dfm_overhang_detection():
    # T-shaped overhang: box with wide top plate creates 90 deg overhang
    top = trimesh.creation.box(extents=(40, 40, 5))
    top.apply_translation((0, 0, 15))
    stem = trimesh.creation.box(extents=(10, 10, 15))
    combined = trimesh.util.concatenate([top, stem])

    analyzer = DFMAnalyzer(max_overhang_angle_deg=45.0)
    res = analyzer.analyze_mesh(combined.vertices, combined.faces)
    assert res["overhang_area_mm2"] > 0.0
    assert any("Overhang area" in w for w in res["warnings"])


def test_dfm_is_risk_screen_and_open_mesh_has_no_thickness_claim():
    box = trimesh.creation.box(extents=(20, 20, 20))
    res = analyze_dfm(box.vertices, box.faces)
    assert res["sharp_concave_edge_count"] == 0
    assert res["machinable_cnc"] is None
    assert res["minimum_wall_thickness_status"] == "NOT_EVALUATED"
    open_mesh = analyze_dfm(box.vertices, box.faces[:-2])
    assert open_mesh["characteristic_thickness_mm"] is None
    assert open_mesh["estimated_thickness_mm"] is None
