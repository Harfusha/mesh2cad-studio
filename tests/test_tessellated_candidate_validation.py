import json
import hashlib
from pathlib import Path

import numpy as np
import pytest
import trimesh

from scan2cad_recovery import general_reconstruction
from scan2cad_recovery.services.candidate_validation_service import validate_candidate_geometry
from scan2cad_recovery.tessellated_step import (
    export_tessellated_step,
    validate_tessellated_step,
    _oriented_triangle_keys,
)
from scan2cad_recovery.store import Store
import scan2cad_recovery.mcp_server as ms
pytestmark = pytest.mark.unit


class _Connection:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, *_args):
        return self

    def fetchall(self):
        return list(self.rows.values())

    def fetchone(self):
        return self.rows["model.step"]


class _Store:
    def __init__(self, rows, blobs):
        self.rows = rows
        self.blobs = blobs

    def connect(self):
        return _Connection(self.rows)

    def read_checked(self, _project_id, relative_path, _sha256):
        return self.blobs[relative_path]

    def verify_checked(self, _project_id, relative_path, digest):
        raw = self.blobs[relative_path]
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("REFERENCED_FILE_HASH_MISMATCH")
        return len(raw)


def _candidate_store(tmp_path, *, alter_stl=False):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [2.0, 1.0, 0.25], [0.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]])
    step_path = tmp_path / "candidate.step"
    export_tessellated_step(vertices, faces, step_path)
    stl_mesh = trimesh.Trimesh(vertices=vertices.copy(), faces=faces.copy(), process=False)
    if alter_stl:
        stl_mesh.vertices[0, 2] = 0.5
    blobs = {
        "candidate.step": step_path.read_bytes(),
        "candidate.stl": stl_mesh.export(file_type="stl"),
        "candidate.json": json.dumps({
            "candidate_kind": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242",
            "validation_kind": "TESSELLATED_EXCHANGE_FORMAT",
            "unknown_regions": [{"status": "UNKNOWN", "reason": "UNOBSERVED_SOURCE_SURFACE"}],
            "certified": False,
        }).encode(),
    }
    rows = {
        kind: {"kind": kind, "relative_path": path, "sha256": hashlib.sha256(blobs[path]).hexdigest()}
        for kind, path in (
            ("model.step", "candidate.step"),
            ("model.stl", "candidate.stl"),
            ("validation.json", "candidate.json"),
        )
    }
    return _Store(rows, blobs)


def test_oriented_triangle_keys_are_vectorized_rotation_invariant_and_winding_sensitive():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
        [1.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 2, 3], [0, 1, 2], [0, 2, 3]], dtype=np.int64)
    rotated = np.asarray([[2, 3, 0], [1, 2, 0], [3, 0, 2]], dtype=np.int64)
    flipped = np.asarray([[0, 3, 2], [0, 2, 1], [0, 3, 2]], dtype=np.int64)

    keys = _oriented_triangle_keys(faces)

    assert isinstance(keys, np.ndarray)
    assert np.array_equal(keys, _oriented_triangle_keys(rotated))
    assert not np.array_equal(keys, _oriented_triangle_keys(flipped))
    assert len(keys) == len(faces)


def _store_with_export_time_proof(store):
    report = json.loads(store.blobs["candidate.json"])
    report.update({
        "status": "OPEN_SURFACE",
        "step_roundtrip_valid": True,
        "step_geometry_match": {
            "matches": True,
            "representation": "TESSELLATED_AP242",
            "triangle_count": 2,
            "vertex_count": 4,
            "solid_count": 0,
            "max_roundtrip_deviation_mm": 0.0,
        },
    })
    store.blobs["candidate.json"] = json.dumps(report).encode()
    store.rows["validation.json"]["sha256"] = hashlib.sha256(store.blobs["candidate.json"]).hexdigest()
    return store


def test_stored_roundtrip_proof_is_reused_after_artifact_hash_verification(tmp_path, monkeypatch):
    store = _store_with_export_time_proof(_candidate_store(tmp_path))

    def unexpected_geometry_revalidation(*_args, **_kwargs):
        pytest.fail("immutable, hash-verified candidate should reuse its export-time geometry proof")

    monkeypatch.setattr(
        "scan2cad_recovery.tessellated_step.validate_tessellated_step",
        unexpected_geometry_revalidation,
    )
    result = validate_candidate_geometry(store, "project-1", "candidate-1")

    assert result["status"] == "OPEN_SURFACE"
    assert result["step_roundtrip_valid"] is True
    assert result["step_geometry_match"]["triangle_count"] == 2
    assert result["certified"] is False


def test_cached_open_surface_proof_rejects_tampered_step_artifact(tmp_path):
    store = _store_with_export_time_proof(_candidate_store(tmp_path))
    store.blobs["candidate.step"] += b"tampered"

    result = validate_candidate_geometry(store, "project-1", "candidate-1")

    assert result["status"] == "INVALID"
    assert result["reason"] == "REFERENCED_FILE_HASH_MISMATCH"
    assert result["step_roundtrip_valid"] is False


def test_validator_accepts_exact_tessellated_step_as_open_review_candidate(tmp_path):
    result = validate_candidate_geometry(_candidate_store(tmp_path), "project-1", "candidate-1")

    assert result["status"] == "OPEN_SURFACE"
    assert result["surface_representation"] == "TESSELLATED_AP242"
    assert result["validation_kind"] == "TESSELLATED_EXCHANGE_FORMAT"
    assert result["step_roundtrip_valid"] is True
    assert result["brep_valid"] is None
    assert result["solid_count"] == 0 and result["volume_mm3"] is None
    assert result["unknown_regions"]
    assert result["certified"] is False


def test_tessellated_validator_accepts_binary_stl_float32_roundtrip(tmp_path):
    vertices = np.asarray([
        [37.123456789, -62.987654321, 301.23456789],
        [59.987654321, -70.123456789, 302.34567891],
        [60.234567891, -45.543210987, 300.123456789],
        [40.876543219, -43.987654321, 310.987654321],
    ], dtype=np.float64)
    faces = np.asarray([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    step_path = tmp_path / "candidate.step"
    stl_path = tmp_path / "candidate.stl"
    export_tessellated_step(vertices, faces, step_path)
    trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(stl_path)
    stl_mesh = trimesh.load_mesh(stl_path, file_type="stl", force="mesh", process=True)

    result = validate_tessellated_step(step_path, stl_mesh.vertices, stl_mesh.faces)

    assert result["matches"] is True
    assert result["triangle_count"] == len(faces)
    assert result["max_roundtrip_deviation_mm"] < 0.0001


def test_validator_rejects_tessellated_step_that_disagrees_with_candidate_stl(tmp_path):
    result = validate_candidate_geometry(
        _candidate_store(tmp_path, alter_stl=True), "project-1", "candidate-1"
    )

    assert result["status"] == "INVALID"
    assert result["step_roundtrip_valid"] is False


def test_mcp_scan_to_cad_persists_and_validates_tessellated_open_candidate(tmp_path, monkeypatch):
    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(np.arange(len(mesh.faces) - 1))
    scan = tmp_path / "open-scan.stl"
    mesh.export(scan)
    store = Store(tmp_path / "mcp-store")
    monkeypatch.setattr(ms, "_data_dir", tmp_path / "mcp-store")
    monkeypatch.setattr(ms, "_store_instance", store)
    monkeypatch.setattr(general_reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)
    monkeypatch.setattr(ms, "_new_smart_gpu_engine", lambda: type("OpenEngine", (), {
        "process_and_reconstruct": lambda self, *args, **kwargs: {
            "status": "OPEN_SURFACE", "candidate_kind": "OPEN_SURFACE",
        }
    })())

    result = ms.scan_to_cad(
        input_path=str(scan), scale_mm_per_source_unit=1.0,
        reference_id="synthetic test reference", confirm_reconstruction=True,
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["validation"]["status"] == "OPEN_SURFACE"
    assert result["validation"]["surface_representation"] == "TESSELLATED_AP242"
    assert result["validation"]["step_roundtrip_valid"] is True
    assert result["validation"]["solid_count"] == 0
    assert result["surface_representation"] == "TESSELLATED_AP242"
    assert result["artifacts"]["model.step"]["path"]
    assert Path(result["artifacts"]["model.step"]["path"]).is_file()
