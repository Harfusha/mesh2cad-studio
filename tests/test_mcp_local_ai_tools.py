"""Tests for MCP local tools: status, geometric classification, and PMI suggestions."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from scan2cad_recovery.mcp_server import (
    s2c_local_ai_status,
    s2c_classify_scan_geometry,
    s2c_suggest_pmi,
)

pytestmark = pytest.mark.unit


def test_s2c_local_ai_status():
    status = s2c_local_ai_status()
    assert isinstance(status, dict)
    assert "cuda_available" in status
    assert "vram_total_mb" in status
    assert status["geometric_classifier_available"] is True
    assert status["statistical_denoiser_available"] is True


def test_s2c_suggest_pmi():
    params = json.dumps({"diameter": 25.0, "length": 80.0})
    res = s2c_suggest_pmi("CYLINDRICAL_SHAFT", params)
    assert isinstance(res, dict)
    assert res["family"] == "CYLINDRICAL_SHAFT"
    assert res["annotation_count"] >= 1
    assert isinstance(res["annotations"], list)


def test_s2c_classify_scan_geometry_synthetic_ply(tmp_path: Path):
    ply_path = tmp_path / "test_cylinder.ply"
    ply_content = (
        "ply\n"
        "format ascii 1.0\n"
        "element vertex 32\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        "element face 0\n"
        "property list uchar int vertex_indices\n"
        "end_header\n"
    )
    # 32 points on cylinder
    import math
    for i in range(32):
        th = 2 * math.pi * i / 32
        ply_content += f"{math.cos(th):.4f} {math.sin(th):.4f} {(i % 4) * 0.5:.4f}\n"

    ply_path.write_text(ply_content, encoding="utf-8")
    res = s2c_classify_scan_geometry(str(ply_path))
    assert isinstance(res, dict)
    assert "predicted_family" in res
    assert "confidence" in res
    assert res["point_count"] == 32
    assert res["confidence_kind"] == "heuristic_score"
    assert res["method"] == "deterministic_geometric"


def test_s2c_classify_scan_geometry_preserves_double_ply_at_large_offset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from scan2cad_recovery import auto_family_classifier

    ply_path = tmp_path / "offset_submillimeter_double.ply"
    points = np.array(
        [
            [10_000.0 + 0.00027 * math.cos(angle),
             -20_000.0 + 0.00027 * math.sin(angle),
             30_000.0 + layer * 0.0002]
            for layer in range(3)
            for angle in (2.0 * math.pi * index / 32 for index in range(32))
        ],
        dtype=np.float64,
    )
    header = (
        "ply\nformat ascii 1.0\n"
        f"element vertex {len(points)}\n"
        "property double x\nproperty double y\nproperty double z\n"
        "end_header\n"
    )
    ply_path.write_text(
        header + "".join("%.17g %.17g %.17g\n" % tuple(point) for point in points),
        encoding="ascii",
    )

    received = []
    classify = auto_family_classifier.classify_scan_geometry

    def capture_classification_input(classifier_points, **kwargs):
        received.append(np.asarray(classifier_points).copy())
        return classify(classifier_points, **kwargs)

    monkeypatch.setattr(
        auto_family_classifier, "classify_scan_geometry", capture_classification_input
    )
    result = s2c_classify_scan_geometry(str(ply_path))

    assert result["point_count"] == len(points)
    assert len(received) == 1
    assert received[0].dtype == np.float64
    np.testing.assert_array_equal(received[0], points)
    assert len(np.unique(received[0], axis=0)) == len(points)
    assert result["confidence_kind"] == "heuristic_score"
