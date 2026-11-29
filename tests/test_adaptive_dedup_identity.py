import json
import sys
from pathlib import Path

import pytest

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
    assert _adaptive_pipeline_identity() == expected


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
