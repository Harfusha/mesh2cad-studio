from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from scan2cad_recovery import preview_worker, rust_geometry, viewer_preview
from scripts import profile_preview_pointcloud

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("fail", [False, True])
def test_profile_restores_patched_runtime_hooks(monkeypatch, tmp_path, fail):
    dll = tmp_path / "geometry.dll"
    dll.write_bytes(b"stub")
    original_find = lambda: "original-path"
    original_load = lambda: None
    original_tree = lambda: None
    original_centroid = lambda: None
    original_rust_lib = object()

    monkeypatch.setattr(rust_geometry, "_find_rust_library", original_find)
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", original_rust_lib)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: SimpleNamespace(
        s2c_rust_neighbor_centroid_deltas=object()
    ))
    monkeypatch.setattr(rust_geometry, "neighbor_centroid_deltas_rust", original_centroid)
    monkeypatch.setattr(viewer_preview, "cKDTree", original_tree, raising=False)
    monkeypatch.setattr(preview_worker, "load_scan", original_load, raising=False)

    def preview(*_args, **_kwargs):
        preview_worker.load_scan()
        rust_geometry.neighbor_centroid_deltas_rust()
        if fail:
            raise RuntimeError("profile failed")
        return {"status": "PREVIEW_ONLY"}

    monkeypatch.setattr(preview_worker, "preview", preview)
    monkeypatch.setattr(sys, "argv", ["profile_preview_pointcloud", "--dll", str(dll), "--points", "3000"])

    if fail:
        with pytest.raises(RuntimeError, match="profile failed"):
            profile_preview_pointcloud.main()
    else:
        profile_preview_pointcloud.main()

    assert rust_geometry._find_rust_library is original_find
    assert rust_geometry._RUST_LIB is original_rust_lib
    assert rust_geometry.neighbor_centroid_deltas_rust is original_centroid
    assert viewer_preview.cKDTree is original_tree
    assert preview_worker.load_scan is original_load
