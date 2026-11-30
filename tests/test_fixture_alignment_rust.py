from __future__ import annotations

import numpy as np
import pytest
from pathlib import Path

from scan2cad_recovery import rust_geometry
from scan2cad_recovery import scan_cleaning

pytestmark = pytest.mark.unit


def test_fixture_alignment_rust_candidate_screen_matches_python_lengths(monkeypatch):
    library = (
        Path(__file__).resolve().parents[1]
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if not library.is_file():
        pytest.skip("Build the Rust geometry release library to exercise the FFI.")
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: library)
    sample = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    )
    target = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [2.0, 2.0, 2.0]]
    )
    source_triplets = np.array([[0, 1, 2], [0, 1, 3]], dtype=np.int32)
    target_triplets = np.array([[0, 1, 2], [0, 1, 3]], dtype=np.int32)

    accepted = rust_geometry.fixture_alignment_candidate_indices_rust(
        sample, target, source_triplets, target_triplets, tolerance=0.01
    )

    assert accepted is not None
    np.testing.assert_array_equal(accepted, [0])

    invalid_sample = sample.copy()
    invalid_sample[0, 0] = np.nan
    assert (
        rust_geometry.fixture_alignment_candidate_indices_rust(
            invalid_sample, target, source_triplets, target_triplets, tolerance=0.01
        )
        is None
    )


def test_global_fixture_alignment_rust_screen_preserves_exact_result(monkeypatch):
    rng = np.random.default_rng(91)
    source = rng.normal(size=(48, 3))
    angle = 0.23
    rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    target = source @ rotation + np.array([0.4, -0.2, 0.7])
    screen = rust_geometry.fixture_alignment_candidate_indices_rust

    monkeypatch.setattr(
        rust_geometry, "fixture_alignment_candidate_indices_rust", lambda *args: None
    )
    expected = scan_cleaning._global_fixture_alignment(source, target, 1e-6)
    monkeypatch.setattr(
        rust_geometry, "fixture_alignment_candidate_indices_rust", screen
    )
    actual = scan_cleaning._global_fixture_alignment(source, target, 1e-6)

    assert actual[1] is expected[1]
    if expected[0] is None:
        assert actual[0] is None
    else:
        np.testing.assert_array_equal(actual[0][0], expected[0][0])
        np.testing.assert_array_equal(actual[0][1], expected[0][1])
