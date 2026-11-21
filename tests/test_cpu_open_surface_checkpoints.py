from __future__ import annotations

import json

import numpy as np
import pytest
import trimesh

from scan2cad_recovery import general_reconstruction as reconstruction
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("pause_stage", ["point_cloud_analyzed", "mesh_prepared"])
def test_open_surface_resume_reuses_saved_reduced_mesh(tmp_path, monkeypatch, pause_stage):
    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(np.arange(len(mesh.faces) - 1))
    source = mesh.export(file_type="stl")
    store = ReconstructionCheckpointStore(
        tmp_path / "checkpoints", source_sha256="a" * 64,
        parameters={"kind": "stl", "scale_mm": 1.0},
    )
    calls = []

    def prepare(_prepare, vertices, faces, **_kwargs):
        calls.append(1)
        return {
            "vertices": vertices.copy(),
            "faces": faces.copy(),
            "deviation": None,
            "face_budget": {"initial": len(faces), "used": len(faces), "maximum": len(faces)},
        }

    def write_candidate(vertices, faces, output_dir, **_kwargs):
        output_dir.mkdir(parents=True, exist_ok=True)
        stl = output_dir / "model.stl"
        trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(stl)
        (output_dir / "validation.json").write_text(json.dumps({"status": "OPEN_SURFACE"}))
        return {
            "status": "SUCCESS", "candidate_kind": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242", "files": {"stl": str(stl)},
        }

    monkeypatch.setattr(reconstruction, "prepare_with_adaptive_face_budget", prepare)
    monkeypatch.setattr(reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)
    monkeypatch.setattr(reconstruction, "_write_tessellated_open_surface_draft", write_candidate)
    monkeypatch.setattr(
        reconstruction, "_validate_candidate_sections",
        lambda *_args: {"status": "PASS", "checks": []},
    )

    class PauseAtPreparedMesh(Exception):
        pass

    def pause_after_checkpoint(event):
        if event["stage"] == pause_stage:
            raise PauseAtPreparedMesh

    with pytest.raises(PauseAtPreparedMesh):
        reconstruction.prepare_open_surface_draft(
            source, "stl", 1.0, tmp_path / "candidate",
            checkpoint_store=store, progress_callback=pause_after_checkpoint,
        )

    result = reconstruction.prepare_open_surface_draft(
        source, "stl", 1.0, tmp_path / "candidate", checkpoint_store=store,
    )

    assert calls == [1]
    assert result["surface_representation"] == "TESSELLATED_AP242"


def test_closed_surface_resume_skips_mesh_preparation(tmp_path, monkeypatch):
    source = tmp_path / "closed.stl"
    trimesh.creation.box().export(source)
    store = ReconstructionCheckpointStore(
        tmp_path / "closed-checkpoints", source_sha256="b" * 64,
        parameters={"scale_mm": 1.0},
    )
    original_load = reconstruction.trimesh.load
    load_calls = []

    def count_load(*args, **kwargs):
        load_calls.append(1)
        return original_load(*args, **kwargs)

    monkeypatch.setattr(reconstruction, "HAS_OCP", True)
    monkeypatch.setattr(reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1_000_000)
    monkeypatch.setattr(reconstruction.trimesh, "load", count_load)

    class PauseAtPreparedMesh(Exception):
        pass

    def pause_at_mesh_prepared(event):
        if event["stage"] == "mesh_prepared":
            raise PauseAtPreparedMesh

    for _ in range(2):
        with pytest.raises(PauseAtPreparedMesh):
            reconstruction.reconstruct_arbitrary_scan(
                source, tmp_path / "closed-output", checkpoint_store=store,
                progress_callback=pause_at_mesh_prepared,
            )

    assert load_calls == [1]
    arrays, state = store.load("mesh_prepared")
    assert state["source_geometry_kind"] == "MESH"
    assert state["has_section_reference"] is True
    assert len(arrays["section_faces"]) == 12


def test_closed_surface_resume_skips_primitive_detection(tmp_path, monkeypatch):
    source = tmp_path / "closed.stl"
    trimesh.creation.box().export(source)
    store = ReconstructionCheckpointStore(
        tmp_path / "feature-checkpoints", source_sha256="c" * 64,
        parameters={"scale_mm": 1.0},
    )
    original_detect = reconstruction.detect_geometric_primitives
    detection_calls = []

    def detect(*args, **kwargs):
        detection_calls.append(1)
        return original_detect(*args, **kwargs)

    monkeypatch.setattr(reconstruction, "HAS_OCP", True)
    monkeypatch.setattr(reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1_000_000)
    monkeypatch.setattr(reconstruction, "detect_geometric_primitives", detect)

    class PauseAtFeatures(Exception):
        pass

    def pause_at_features(event):
        if event["stage"] == "cpu_features_analyzed":
            raise PauseAtFeatures

    for _ in range(2):
        with pytest.raises(PauseAtFeatures):
            reconstruction.reconstruct_arbitrary_scan(
                source, tmp_path / "feature-output", checkpoint_store=store,
                progress_callback=pause_at_features,
            )

    assert detection_calls == [1]
    _, state = store.load("cpu_features_analyzed")
    assert state["primitives"]["planar_faces"]
    assert set(store.load_chain()) == {"mesh_prepared", "cpu_features_analyzed"}
