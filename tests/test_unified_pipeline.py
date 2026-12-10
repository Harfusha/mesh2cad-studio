"""Tests for unified_pipeline (Pillar 32)."""

from __future__ import annotations

import math
from pathlib import Path
import numpy as np
import pytest

from scan2cad_recovery.unified_pipeline import run_unified_scan_to_cad

pytestmark = pytest.mark.unit


def _cylinder_cloud(n: int = 150) -> np.ndarray:
    rng = np.random.default_rng(42)
    th = rng.uniform(0, 2 * math.pi, n)
    z = rng.uniform(-20, 20, n)
    r = 15.0
    return np.stack([r * np.cos(th), r * np.sin(th), z], axis=1).astype(np.float64)


def test_unified_pipeline_full_run(tmp_path: Path) -> None:
    pts = _cylinder_cloud(120)
    res = run_unified_scan_to_cad(pts, tmp_path, base_name="test_cylinder")

    assert res["status"] in ("REVIEW_REQUIRED", "WAITING_FOR_INPUT")
    assert res["clean_point_count"] > 0
    assert "detected_family" in res
    assert res["semantic_segmentation"]["status"] in (
        "UNAVAILABLE",
        "GEOMETRIC_BASELINE_ONLY",
    )
    assert res["semantic_segmentation"]["reason"] in (
        "TRAINED_WEIGHTS_UNAVAILABLE",
        "TRAINED_NEURAL_WEIGHTS_UNAVAILABLE",
    )
    assert "exported_artifacts" in res
    assert res["manufacturing_exports_available"] is False
    assert res["exported_artifacts"] == {}
    assert list(tmp_path.iterdir()) == []


def test_unified_pipeline_insufficient_points(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="INSUFFICIENT_SCAN_POINTS"):
        run_unified_scan_to_cad(np.zeros((5, 3)), tmp_path)
