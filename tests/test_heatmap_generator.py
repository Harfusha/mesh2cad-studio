"""Tests for heatmap_generator (Pillar 28)."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest
import trimesh

from scan2cad_recovery.heatmap_generator import (
    HeatmapGenerator,
    generate_deviation_heatmap,
)

pytestmark = pytest.mark.unit


def test_heatmap_perfect_fit():
    # Scan points exactly on reference box
    box = trimesh.creation.box(extents=(20, 20, 20))
    pts = np.asarray(box.vertices, dtype=np.float64)

    res = generate_deviation_heatmap(pts, box, tolerance_band_mm=0.05)
    assert res["status"] == "HEATMAP_GENERATED"
    assert res["in_tolerance_percentage"] == 100.0
    assert res["rms_deviation_mm"] < 1e-4
    assert res["vertex_colors_rgb"].shape == (len(pts), 3)


def test_heatmap_uses_triangle_surface_instead_of_mesh_vertices():
    square = trimesh.Trimesh(
        vertices=[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )

    result = HeatmapGenerator().generate_heatmap(np.array([[0.5, 0.5, 0.0]]), square)

    assert result["rms_deviation_mm"] == pytest.approx(0.0, abs=1e-9)
    assert result["distance_kind"] == "EXACT_POINT_TO_TRIANGLE_UNSIGNED"
    assert result["calibrated"] is False


def test_heatmap_with_offset_and_ply_export(tmp_path: Path):
    # Reference cylinder
    cyl = trimesh.creation.cylinder(radius=10.0, height=30.0)
    # Scan with +0.2mm offset (excess)
    pts = np.asarray(cyl.vertices, dtype=np.float64) * 1.02

    ply_out = tmp_path / "heatmap_test.ply"
    res = generate_deviation_heatmap(pts, cyl, output_ply_path=ply_out, tolerance_band_mm=0.05)
    assert res["max_deviation_mm"] > 0.05
    assert res["in_tolerance_percentage"] < 100.0
    assert ply_out.is_file()
    content = ply_out.read_text(encoding="utf-8")
    assert "property uchar red" in content
    assert "element vertex" in content
