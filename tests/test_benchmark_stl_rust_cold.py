from __future__ import annotations

from pathlib import Path

import pytest

from scan2cad_recovery import importers, rust_geometry
from scripts.benchmark_stl_rust_cold import child

pytestmark = pytest.mark.unit


def test_stl_benchmark_child_reports_rejected_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        rust_geometry, "_find_rust_library", rust_geometry._find_rust_library
    )
    monkeypatch.setattr(
        importers,
        "_sample_binary_stl",
        lambda _path, *, with_face_indices=False: None,
    )

    with pytest.raises(RuntimeError, match="STL sampler rejected benchmark input"):
        child(Path("rejected.stl"), Path("unused.dll"), native=True)
