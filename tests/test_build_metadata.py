from __future__ import annotations

import hashlib
import json

import pytest

from scripts.generate_build_metadata import generate

pytestmark = pytest.mark.unit


def test_build_metadata_without_git_keeps_identity_unverified(tmp_path):
    adaptive = tmp_path / "scan2cad_recovery" / "adaptive"
    adaptive.mkdir(parents=True)
    (adaptive / "pipeline.py").write_bytes(b"value = 1\n")
    output = tmp_path / "out" / "scan2cad-build-metadata.json"

    metadata = generate(tmp_path, output)

    assert json.loads(output.read_text(encoding="utf-8")) == metadata
    assert metadata["build_sha"] is None
    assert metadata["source_dirty"] is True
    assert metadata["geometry_core_sha256"] is None
    assert metadata["adaptive_pipeline_sha256"] == hashlib.sha256(
        b"adaptive/pipeline.py:"
        + hashlib.sha256(b"value = 1\n").hexdigest().encode("ascii")
        + b"\ngeometry_core_sha256:unavailable"
    ).hexdigest()
