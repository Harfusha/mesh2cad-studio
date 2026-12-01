"""Tests for class_a_surfacing (Pillar 30)."""
from __future__ import annotations

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.class_a_surfacing import (
    ClassASurfacingAnalyzer,
    evaluate_class_a_surfacing,
)

pytestmark = pytest.mark.unit


def test_class_a_flat_plane():
    # Flat box surface: all planar faces have 0 deg crease between coplanar facets
    box = trimesh.creation.box(extents=(20, 20, 20))
    res = evaluate_class_a_surfacing(box)
    assert res["status"] == "CONTINUITY_EVALUATED"
    assert res["is_g0_watertight"] is True
    assert "g1_edge_compliance_pct" in res
    assert "zebra_stripes" in res
    assert res["zebra_stripes"]["sample_count"] == len(box.vertices)


def test_zebra_reflection_sphere():
    sphere = trimesh.creation.icosphere(subdivisions=2, radius=10.0)
    analyzer = ClassASurfacingAnalyzer()
    zebra = analyzer.simulate_zebra_reflection(sphere.vertices, sphere.vertex_normals)
    assert zebra["sample_count"] == len(sphere.vertices)
    assert 0.0 <= zebra["mean_intensity"] <= 1.0


def test_empty_mesh():
    empty = trimesh.Trimesh()
    res = evaluate_class_a_surfacing(empty)
    assert res["status"] == "EMPTY_MESH"


def test_curvature_failure_is_unknown_not_g2(monkeypatch):
    mesh = trimesh.creation.icosphere(subdivisions=2)
    def unavailable(*args, **kwargs):
        raise RuntimeError("unavailable")
    monkeypatch.setattr(trimesh.curvature, "discrete_gaussian_curvature_measure", unavailable)
    result = ClassASurfacingAnalyzer(g1_angular_tolerance_deg=90).evaluate_continuity(mesh)
    assert result["is_g2_curvature"] is None
    assert result["curvature_std"] is None
