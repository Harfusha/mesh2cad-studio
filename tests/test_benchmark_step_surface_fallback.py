from __future__ import annotations

import ctypes
import json
import runpy
import sys
from pathlib import Path


class _RustFunction:
    argtypes: object
    restype: object

    def __call__(self, *_args: object) -> int:
        return -7


class _RustLibrary:
    s2c_step_face_pair_deviations = _RustFunction()


def test_step_surface_screen_reports_fallback_without_rust_speedup(
    tmp_path: Path, monkeypatch
) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_step_surface_rust_screen.py"
    library_path = tmp_path / "stub.dll"
    output_path = tmp_path / "report.json"
    real_cdll = ctypes.CDLL

    def load_library(path: str | bytes, *args: object, **kwargs: object) -> object:
        if str(path) == str(library_path):
            return _RustLibrary()
        return real_cdll(path, *args, **kwargs)

    monkeypatch.setattr(ctypes, "CDLL", load_library)
    monkeypatch.setattr(
        sys,
        "argv",
        [str(script), str(library_path), "--output", str(output_path)],
    )
    runpy.run_path(str(script))

    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert len(report["results"]) == 6
    for result in report["results"]:
        assert result["rust_result_used"] is False
        assert result["result_source"] == "python_fallback"
        assert result["fallback_reasons"] == ["rust_status_-7"]
        assert "speedup" not in result
        assert "rust_wrapper_median_s" not in result
