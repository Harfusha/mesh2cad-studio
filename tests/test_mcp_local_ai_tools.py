"""Tests for MCP local AI tools: s2c_local_ai_status, s2c_classify_scan_neural, s2c_suggest_pmi (Pillar 20)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from scan2cad_recovery.mcp_server import (
    s2c_local_ai_status,
    s2c_classify_scan_neural,
    s2c_suggest_pmi,
)

pytestmark = pytest.mark.unit


def test_s2c_local_ai_status():
    status = s2c_local_ai_status()
    assert isinstance(status, dict)
    assert "cuda_available" in status
    assert "vram_total_mb" in status
    assert "neural_classifier_ready" in status
    assert status["neural_classifier_ready"] is False
    assert status["learned_denoiser_ready"] is False


def test_s2c_suggest_pmi():
    params = json.dumps({"diameter": 25.0, "length": 80.0})
    res = s2c_suggest_pmi("CYLINDRICAL_SHAFT", params)
    assert isinstance(res, dict)
    assert res["family"] == "CYLINDRICAL_SHAFT"
    assert res["annotation_count"] >= 1
    assert isinstance(res["annotations"], list)


def test_s2c_classify_scan_neural_synthetic_ply(tmp_path: Path):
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
    res = s2c_classify_scan_neural(str(ply_path))
    assert isinstance(res, dict)
    assert "predicted_family" in res
    assert "confidence" in res
    assert res["point_count"] == 32
    assert res["confidence_kind"] == "heuristic_score"
    assert res["model_available"] is False
    assert res["method"] == "heuristic_fallback"
