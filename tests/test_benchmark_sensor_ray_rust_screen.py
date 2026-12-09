from __future__ import annotations

import ctypes
from typing import cast

import numpy as np

from scripts import benchmark_sensor_ray_rust_screen


class _FallbackFunction:
    argtypes: object

    def __call__(self, *_args: object) -> int:
        return -2


class _FallbackLibrary:
    s2c_ray_coords = _FallbackFunction()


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
