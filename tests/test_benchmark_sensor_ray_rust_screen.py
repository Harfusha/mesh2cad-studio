from __future__ import annotations

import ctypes
from typing import cast

import numpy as np
import pytest

from scripts import benchmark_sensor_ray_rust_screen
from scan2cad_recovery.adaptive import evidence_map


class _FallbackFunction:
    argtypes: object

    def __call__(self, *_args: object) -> int:
        return -2


class _FallbackLibrary:
    s2c_ray_coords = _FallbackFunction()


def _unavailable_rays(
    _points: np.ndarray,
    _origin: np.ndarray,
    _voxel_size: float,
    _inv_voxel_size: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    return None


def test_clipped_case_reports_python_fallback_without_rust_performance() -> None:
    origin = np.zeros(3, dtype=np.float32)
    points = np.array([[0.0, 0.0, 5000.0]], dtype=np.float32)

    result = benchmark_sensor_ray_rust_screen._case(
        "clipped", points, origin, 1.0, cast(ctypes.CDLL, _FallbackLibrary())
    )

    assert result["native_rust_executed"] is False
    assert result["result_source"] == "python_fallback"
    assert result["fallback_reason"] == "long_range_ray_limit"
    assert result["exact_output_parity"] is True
    assert "speedup" not in result
    assert "rust_ffi_and_decode_median_s" not in result


@pytest.mark.parametrize("candidate", ["rust", "cuda"])
def test_full_map_fallback_is_not_reported_as_native_speedup(
    candidate: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(evidence_map, "sensor_ray_voxels_rust", _unavailable_rays)
    monkeypatch.setattr(evidence_map, "sensor_ray_voxels_cuda", _unavailable_rays)
    points = np.array([[0.0, 0.0, 4.0]], dtype=np.float32)
    origin = np.zeros(3, dtype=np.float32)

    result = benchmark_sensor_ray_rust_screen._map_case(
        points, origin, candidate=candidate
    )

    assert result.get("result_source") == "python_fallback"
    assert result.get("native_candidate_runs") == 0
    assert "speedup" not in result
