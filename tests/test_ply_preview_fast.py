"""Parity and fallback checks for bounded PLY preview face capture."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.importers import ScanError, read_ply_with_metadata

pytestmark = pytest.mark.unit


@pytest.fixture
def native(monkeypatch):
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll or not Path(dll).is_file():
        pytest.skip("candidate Rust DLL not supplied")
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: Path(dll))
    assert rust_geometry._get_rust_lib() is not None


def write_fixture(path, *, extra_property="property float32 confidence", face="3 0 1 2"):
    header = (
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float32 x\nproperty float32 y\nproperty float32 z\n"
        f"{extra_property}\nelement face 10000\n"
        "property list uint8 int32 vertex_indices\nend_header\n"
    )
    path.write_text(header + "0 0 0 0\n1 0 0 0\n0 1 0 0\n" + (face + "\n") * 10000, encoding="ascii")


def test_capture_validated_triangle_chunks(tmp_path, native):
    path = tmp_path / "mesh.ply"
    write_fixture(path)
    points, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    faces = metadata["preview_faces"]
    assert faces.shape == (10_000, 3)
    assert np.all(faces == [0, 1, 2])
    baseline_points, baseline_metadata = read_ply_with_metadata(path)
    np.testing.assert_array_equal(points, baseline_points)
    assert "preview_faces" not in baseline_metadata


def test_capture_uses_fused_native_extraction(tmp_path, native, monkeypatch):
    library = rust_geometry._get_rust_lib()
    extractor = getattr(library, "s2c_rust_extract_ascii_ply_triangles", None)
    if extractor is None:
        pytest.skip("candidate DLL lacks fused extraction")
    calls = []

    def observe(*args):
        status = extractor(*args)
        calls.append((args[2], status))
        return status

    monkeypatch.setattr(library, "s2c_rust_extract_ascii_ply_triangles", observe)
    path = tmp_path / "mesh.ply"
    write_fixture(path)
    _, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert calls == [(4096, 1), (4096, 1), (1808, 1)]
    assert np.all(metadata["preview_faces"] == [0, 1, 2])


@pytest.mark.parametrize("error", [OSError, MemoryError])
def test_fused_extractor_failure_falls_back_to_validation(tmp_path, native, monkeypatch, error):
    library = rust_geometry._get_rust_lib()
    if not hasattr(library, "s2c_rust_extract_ascii_ply_triangles"):
        pytest.skip("candidate DLL lacks fused extraction")

    def fail(*_args):
        raise error("simulated native error")

    monkeypatch.setattr(library, "s2c_rust_extract_ascii_ply_triangles", fail)
    path = tmp_path / "mesh.ply"
    write_fixture(path)
    points, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert len(points) == 3
    assert metadata["preview_faces"] is None


def test_unsupported_vertex_attributes_do_not_capture(tmp_path, native):
    path = tmp_path / "mesh.ply"
    write_fixture(path, extra_property="property float32 red")
    _, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert metadata["preview_faces"] is None


def test_singular_index_property_uses_fallback(tmp_path, native):
    path = tmp_path / "mesh.ply"
    write_fixture(path)
    path.write_text(path.read_text(encoding="ascii").replace("vertex_indices", "vertex_index"), encoding="ascii")
    _, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert metadata["preview_faces"] is None


@pytest.mark.slow
@pytest.mark.parametrize("face_count,captured", [(500_000, True), (500_001, False)])
def test_capture_respects_large_face_limit(tmp_path, native, face_count, captured):
    path = tmp_path / "large.ply"
    header = (
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float32 x\nproperty float32 y\nproperty float32 z\n"
        f"element face {face_count}\nproperty list uint8 int32 vertex_indices\nend_header\n"
    ).encode("ascii")
    path.write_bytes(header + b"0 0 0\n1 0 0\n0 1 0\n" + b"3 0 1 2\n" * face_count)
    _, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    if captured:
        assert metadata["preview_faces"].shape == (face_count, 3)
    else:
        assert metadata["preview_faces"] is None


def test_missing_native_library_falls_back(tmp_path, monkeypatch):
    path = tmp_path / "mesh.ply"
    write_fixture(path)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    _, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert metadata["preview_faces"] is None


def test_binary_triangles_use_existing_fallback(tmp_path, monkeypatch):
    import trimesh

    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
    faces = np.tile([[0, 1, 2]], (10_000, 1))
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    path = tmp_path / "binary.ply"
    path.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    points, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    np.testing.assert_array_equal(points, vertices)
    assert metadata["preview_faces"] is None


def test_face_capture_allocation_failure_falls_back(tmp_path, native, monkeypatch):
    path = tmp_path / "mesh.ply"
    write_fixture(path)
    original = np.empty

    def fail_face_buffer(shape, *args, **kwargs):
        if shape == (10_000, 3) and kwargs.get("dtype") == np.int64:
            raise MemoryError("simulated face buffer failure")
        return original(shape, *args, **kwargs)

    monkeypatch.setattr(np, "empty", fail_face_buffer)
    _, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert metadata["preview_faces"] is None


def test_invalid_triangle_still_rejected(tmp_path, native):
    path = tmp_path / "mesh.ply"
    write_fixture(path, face="3 0 1 9")
    with pytest.raises(ScanError):
        read_ply_with_metadata(path, _capture_preview_faces=True)


def test_polygon_rows_keep_existing_rejection(tmp_path, native):
    path = tmp_path / "mesh.ply"
    write_fixture(path, face="4 0 1 2 0")
    for capture in (False, True):
        with pytest.raises(ScanError, match="UNSUPPORTED_PLY_POLYGON"):
            read_ply_with_metadata(path, _capture_preview_faces=capture)


def test_captured_mesh_preserves_trimesh_welding_and_face_order(tmp_path, native):
    import trimesh

    rng = np.random.default_rng(20261204)
    vertices = rng.normal(size=(32, 3)).astype(np.float32)
    vertices[31] = vertices[0]
    faces = rng.integers(0, len(vertices), size=(10_000, 3))
    header = (
        "ply\nformat ascii 1.0\nelement vertex 32\n"
        "property float32 x\nproperty float32 y\nproperty float32 z\n"
        "element face 10000\nproperty list uint8 int32 vertex_indices\nend_header\n"
    )
    path = tmp_path / "duplicates.ply"
    vertex_rows = "".join(" ".join(map(str, row)) + "\n" for row in vertices)
    face_rows = "".join("3 " + " ".join(map(str, row)) + "\n" for row in faces)
    path.write_text(header + vertex_rows + face_rows, encoding="ascii")
    points, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    loaded = trimesh.load(path, file_type="ply", process=True)
    reconstructed = trimesh.Trimesh(vertices=points, faces=metadata["preview_faces"], process=True)
    np.testing.assert_array_equal(reconstructed.vertices, loaded.vertices)
    np.testing.assert_array_equal(reconstructed.faces, loaded.faces)
    np.testing.assert_array_equal(reconstructed.edges_unique, loaded.edges_unique)


@pytest.mark.parametrize("names,count_type,index_type", [
    (("x", "y", "z"), "uchar", "int"),
    (("z", "x", "y"), "uint8", "uint32"),
    (("intensity", "z", "confidence", "x", "y"), "uchar", "short"),
    (("confidence", "y", "z", "x"), "ushort", "ushort"),
])
def test_captured_mesh_matches_ply_variants(tmp_path, native, names, count_type, index_type):
    import trimesh

    rng = np.random.default_rng(20261205)
    vertices = rng.normal(size=(24, 3)).astype(np.float32)
    vertices[0] = [-0.0, 0.000005, -0.000005]
    vertices[23] = vertices[0]
    faces = rng.integers(0, len(vertices), size=(10_000, 3))
    header = "ply\nformat ascii 1.0\ncomment parity fixture\nelement vertex 24\n"
    header += "".join(f"property float32 {name}\n" for name in names)
    header += f"element face 10000\nproperty list {count_type} {index_type} vertex_indices\nend_header\n"
    values = {"x": vertices[:, 0], "y": vertices[:, 1], "z": vertices[:, 2],
              "intensity": np.full(24, 0.5), "confidence": np.full(24, 0.8)}
    vertex_rows = "".join(" ".join(str(values[name][index]) for name in names) + "\n" for index in range(24))
    face_rows = "".join("3 " + " ".join(map(str, row)) + "\n" for row in faces)
    path = tmp_path / "variant.ply"
    path.write_text(header + vertex_rows + face_rows, encoding="ascii")
    points, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
    assert metadata["preview_faces"] is not None
    loaded = trimesh.load(path, file_type="ply", process=True)
    reconstructed = trimesh.Trimesh(vertices=points, faces=metadata["preview_faces"], process=True)
    np.testing.assert_array_equal(reconstructed.vertices, loaded.vertices)
    np.testing.assert_array_equal(np.signbit(reconstructed.vertices), np.signbit(loaded.vertices))
    np.testing.assert_array_equal(reconstructed.faces, loaded.faces)
    np.testing.assert_array_equal(reconstructed.edges_unique, loaded.edges_unique)


@pytest.mark.parametrize("scale", [0.01, 1.0, 2.5, 1_000.0])
def test_preview_reuses_captured_faces_with_exact_parity(tmp_path, native, monkeypatch, scale):
    import trimesh
    from scan2cad_recovery import preview_worker

    path = tmp_path / "mesh.ply"
    write_fixture(path)
    load = preview_worker.load_ply_for_preview
    monkeypatch.setattr(preview_worker, "load_ply_for_preview", lambda path: (load(path)[0], None))
    baseline = preview_worker.preview(path, "ply", scale, 100, max_mesh_faces=12)
    monkeypatch.setattr(preview_worker, "load_ply_for_preview", load)
    monkeypatch.setattr(trimesh, "load", lambda *_args, **_kwargs: pytest.fail("unexpected fallback"))
    actual = preview_worker.preview(path, "ply", scale, 100, max_mesh_faces=12)
    assert actual == baseline


@pytest.mark.parametrize("use_native", [False, True])
def test_preview_boundary_edges_match_trimesh_order(use_native, request, monkeypatch):
    import trimesh
    from scan2cad_recovery.preview_worker import _preview_boundary_edges

    faces = np.arange(30_000, dtype=np.int64).reshape(-1, 3)[::-1].copy()
    faces[0] = [3, 1, 2]
    faces[1] = [1, 3, 4]
    faces[2] = [3, 1, 5]
    mesh = trimesh.Trimesh(vertices=np.zeros((30_000, 3)), faces=faces, process=False)
    expected = mesh.edges_unique[np.bincount(mesh.edges_unique_inverse) == 1]
    if use_native:
        request.getfixturevalue("native")
        original = rust_geometry.preview_boundary_keys_rust

        def require_native(faces, vertex_count):
            keys = original(faces, vertex_count)
            assert keys is not None
            return keys

        monkeypatch.setattr(rust_geometry, "preview_boundary_keys_rust", require_native)
    else:
        monkeypatch.setattr(rust_geometry, "preview_boundary_keys_rust", lambda *_: None)

    np.testing.assert_array_equal(_preview_boundary_edges(faces, len(mesh.vertices)), expected)
