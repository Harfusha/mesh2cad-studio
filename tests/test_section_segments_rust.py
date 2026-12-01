from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import mesh_sections, rust_geometry

pytestmark = pytest.mark.unit


def test_rust_library_resolver_prefers_packaged_runtime(tmp_path, monkeypatch):
    packaged = tmp_path / "scan2cad_recovery" / "scan2cad_geometry_core.dll"
    stale_build = (
        tmp_path
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    packaged.parent.mkdir(parents=True)
    stale_build.parent.mkdir(parents=True)
    packaged.touch()
    stale_build.touch()
    monkeypatch.setattr(rust_geometry, "_ROOT", tmp_path)

    assert rust_geometry._find_rust_library() == packaged
    packaged.unlink()
    monkeypatch.chdir(tmp_path)
    (tmp_path / "scan2cad_geometry_core.dll").touch()
    assert rust_geometry._find_rust_library() is None


def test_section_segments_prefers_rust_batch_backend(monkeypatch):
    vertices = np.array(
        [[0.0, 0.0, -1.0], [2.0, 0.0, 1.0], [0.0, 2.0, 1.0]],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    expected = (np.full((1, 2, 3), 7.0), 2, 3)
    calls = []

    def rust_backend(*args):
        calls.append(args)
        return expected

    monkeypatch.setattr(
        rust_geometry, "section_segments_rust", rust_backend, raising=False
    )

    result = mesh_sections._section_segments(
        vertices, faces, np.zeros(3), np.array([0.0, 0.0, 1.0]), 1e-9
    )

    assert len(calls) == 1
    np.testing.assert_array_equal(calls[0][0], vertices)
    np.testing.assert_array_equal(calls[0][1], faces)
    np.testing.assert_array_equal(calls[0][2], np.zeros(3))
    np.testing.assert_array_equal(calls[0][3], [0.0, 0.0, 1.0])
    assert calls[0][4] == 1e-9
    np.testing.assert_array_equal(result[0], expected[0])
    assert result[1:] == expected[1:]


def test_section_segments_falls_back_when_rust_symbol_is_missing(monkeypatch):
    vertices = np.array(
        [[0.0, 0.0, -1.0], [2.0, 0.0, 1.0], [0.0, 2.0, 1.0]],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    origin = np.zeros(3)
    normal = np.array([0.0, 0.0, 1.0])
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", object())

    actual = mesh_sections._section_segments(vertices, faces, origin, normal, 1e-9)
    expected = mesh_sections._section_segments_python(
        vertices, faces, origin, normal, 1e-9
    )

    np.testing.assert_array_equal(actual[0], expected[0])
    assert actual[1:] == expected[1:]


def test_section_segments_rust_matches_python_edge_and_coplanar_cases(monkeypatch):
    vertices = np.array(
        [
            [0.0, 0.0, -1.0],
            [2.0, 0.0, 1.0],
            [0.0, 2.0, 1.0],
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [2.0, 0.0, -1.0],
            [2.0, 1.0, 1.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [3, 4, 5], [1, 6, 7]], dtype=np.int64)
    origin = np.zeros(3, dtype=np.float64)
    normal = np.array([0.0, 0.0, 1.0])
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    native = rust_geometry.section_segments_rust(vertices, faces, origin, normal, 1e-9)
    if native is None:
        pytest.skip("Rust section-segment ABI is unavailable")

    python = mesh_sections._section_segments_python(
        vertices, faces, origin, normal, 1e-9
    )
    np.testing.assert_allclose(native[0], python[0], rtol=0.0, atol=1e-12)
    assert native[1:] == python[1:]


def test_section_segments_rust_rejects_non_integer_face_indices():
    assert (
        rust_geometry.section_segments_rust(
            np.eye(3), np.array([[0.0, 1.0, 2.0]]), np.zeros(3), [0.0, 0.0, 1.0], 1e-9
        )
        is None
    )
