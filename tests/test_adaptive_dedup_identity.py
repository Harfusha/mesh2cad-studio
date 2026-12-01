import json
import hashlib
import json
import sys
from pathlib import Path

import pytest
import cadquery as cq

from scan2cad_recovery.adaptive.workflow_service import (
    _adaptive_pipeline_identity,
    _can_reuse_published_candidate,
)

pytestmark = pytest.mark.unit


def test_candidate_reuse_requires_same_run_inputs_and_published_geometry():
    payload = {
        "latest_candidate_input_fingerprint": "inputs-a",
        "latest_candidate_geometry_hash": "geometry-a",
        "published_geometry_hashes": ["geometry-a"],
    }
    assert _can_reuse_published_candidate(payload, "inputs-a", "geometry-a")
    assert not _can_reuse_published_candidate(payload, "inputs-b", "geometry-a")
    assert not _can_reuse_published_candidate(payload, "inputs-a", "geometry-b")


def test_adaptive_pipeline_identity_uses_bundled_metadata_without_source_files(
    monkeypatch, tmp_path
):
    expected = "a" * 64
    (tmp_path / "scan2cad-build-metadata.json").write_text(
        json.dumps({"schema_version": 1, "adaptive_pipeline_sha256": expected}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    def source_tree_unavailable(*args, **kwargs):
        raise AssertionError("frozen builds must not read adaptive source files")

    monkeypatch.setattr(Path, "rglob", source_tree_unavailable)
    assert _adaptive_pipeline_identity() == hashlib.sha256(
        f"{expected}:unavailable".encode("ascii")
    ).hexdigest()


def test_adaptive_pipeline_identity_changes_with_geometry_core(monkeypatch):
    from scan2cad_recovery import runtime_identity

    metadata = {"adaptive_pipeline_sha256": "a" * 64, "geometry_core_sha256": "b" * 64}
    monkeypatch.setattr(runtime_identity, "_build_metadata", lambda: metadata)
    first = _adaptive_pipeline_identity()
    metadata["geometry_core_sha256"] = "c" * 64

    assert _adaptive_pipeline_identity() != first


def test_existing_parametric_candidate_is_loaded_as_brep_seed(tmp_path):
    from scan2cad_recovery.adaptive.workflow_service import _load_existing_seed_candidates
    from scan2cad_recovery.cad_worker import build
    from scan2cad_recovery.store import Store, ident, utc

    output = tmp_path / "plate"
    build({"length": 60, "width": 40, "thickness": 5,
           "hole_diameter": 5, "pitch_x": 40, "pitch_y": 20}, output)
    store = Store(tmp_path / "store")
    from scan2cad_recovery.api import create_app
    from fastapi.testclient import TestClient

    headers = {"Authorization": f"Bearer {'T' * 48}", "Origin": "http://127.0.0.1:8000"}
    with TestClient(create_app(store.root, token="T" * 48), base_url="http://127.0.0.1:8000") as client:
        project = client.post("/api/v1/projects", json={"name": "Seed"}, headers=headers).json()
    pid = project["id"]
    candidate_id = ident("cad")
    with store.transaction() as connection:
        for kind in ("model.stl", "model.step", "model.cad.json"):
            relative = f"cad/{candidate_id}/{kind}"
            source = output / kind
            digest = store.publish(pid, relative, source)
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                (ident("art"), pid, candidate_id, kind, relative, digest, utc()),
            )

    with store.connect() as connection:
        seeds = _load_existing_seed_candidates(store, connection, pid, "asset-source")

    assert len(seeds) == 1
    assert seeds[0].metadata["parametric_cad_ir"]["features"]
    assert len(seeds[0].geometry_ref.Solids()) == 1


@pytest.mark.parametrize("digest", [None, "not-a-sha256"])
def test_frozen_adaptive_identity_fails_closed_without_valid_build_hash(
    monkeypatch, tmp_path, digest
):
    from scan2cad_recovery import runtime_identity

    monkeypatch.setattr(runtime_identity, "_build_metadata", lambda: {
        "adaptive_pipeline_sha256": digest
    })
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(RuntimeError, match="ADAPTIVE_PIPELINE_IDENTITY_UNAVAILABLE"):
        _adaptive_pipeline_identity()
