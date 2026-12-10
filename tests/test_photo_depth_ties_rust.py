from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def test_rust_depth_tie_batch_marks_duplicate_faces_and_near_depths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import rust_geometry

    release_dll = (
        Path(__file__).resolve().parents[1]
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if release_dll.is_file():
        monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: release_dll)
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)

    faces = np.asarray(
        [[0, 1, 2], [2, 1, 0], [3, 4, 5], [6, 7, 8], [9, 10, 11]],
        dtype=np.int64,
    )
    cells = np.asarray([4, 7, 8, 8, 9], dtype=np.int64)
    depths = np.asarray([10.0, 11.0, 3.0, 3.0005, 1.0], dtype=np.float64)
    tolerance = np.asarray([0.001] * len(faces), dtype=np.float64)

    tied = rust_geometry.classify_photo_depth_ties_rust(faces, cells, depths, tolerance)

    if tied is None:
        pytest.skip("Rust depth tie export unavailable in the selected DLL")
    assert tied.tolist() == [True, True, True, True, False]


def test_rust_depth_tie_batch_rejects_mismatched_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import rust_geometry

    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    faces = np.zeros((2, 3), dtype=np.int64)
    assert (
        rust_geometry.classify_photo_depth_ties_rust(
            faces,
            np.zeros(1, dtype=np.int64),
            np.ones(2),
            np.ones(2),
        )
        is None
    )


def test_photo_depth_ties_fall_back_when_installed_dll_lacks_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import photo_projection, rust_geometry

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: object())
    assert (
        rust_geometry.classify_photo_depth_ties_rust(
            np.asarray([[0, 1, 2]], dtype=np.int64),
            np.asarray([2], dtype=np.int64),
            np.asarray([10.0]),
            0.001,
        )
        is None
    )

    tied = photo_projection._find_depth_ties(
        np.arange(3),
        np.ones(3, dtype=bool),
        np.asarray([10.0, 10.0005, 12.0]),
        np.asarray([[0, 1, 2], [3, 4, 5], [0, 1, 2]], dtype=np.int64),
        np.zeros((3, 2)),
        tolerance=0.001,
        vis_cells=np.asarray([2, 2, 3], dtype=np.int64),
    )

    assert tied.tolist() == [True, True, True]


def test_coordinate_duplicate_mask_matches_numpy_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import rust_geometry

    release_dll = (
        Path(__file__).resolve().parents[1]
        / "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
    )
    rng = np.random.default_rng(42)
    keys = rng.integers(-(2**62), 2**62, size=(256, 9), dtype=np.int64)
    keys[3:7] = keys[1]
    keys[16] = keys[12]
    keys[25] = keys[12]
    keys = keys[rng.permutation(len(keys))][::-1]
    _, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)

    with monkeypatch.context() as native:
        native.setattr(rust_geometry, "_RUST_LIB", None)
        if release_dll.is_file():
            native.setattr(rust_geometry, "_find_rust_library", lambda: release_dll)
        result = rust_geometry.duplicate_photo_face_keys_rust(keys)
        if result is None:
            pytest.skip("Rust face-key export unavailable in the selected DLL")
        np.testing.assert_array_equal(result, counts[inverse] > 1)
        assert rust_geometry.duplicate_photo_face_keys_rust(keys[:, :8]) is None

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: object())
    assert rust_geometry.duplicate_photo_face_keys_rust(keys) is None
