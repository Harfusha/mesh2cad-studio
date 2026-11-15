"""Fail-closed diagnostics for scans with ambiguous edge incidence."""
from __future__ import annotations

import numpy as np
import pytest
import torch
import trimesh

from scan2cad_recovery import api
from scan2cad_recovery.general_reconstruction import (
    GeneralReconstructionError,
    prepare_open_surface_draft,
)
from scan2cad_recovery.smart_cad_engine import SmartGPUEngine
from scan2cad_recovery.store import Store
pytestmark = pytest.mark.integration


def nonmanifold_stl() -> bytes:
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, -1.0, 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [1, 0, 3], [0, 1, 4]], dtype=np.int64)
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(file_type="stl")


def test_nonmanifold_open_draft_error_includes_edge_incidence_details(tmp_path):
    with pytest.raises(GeneralReconstructionError, match="NONMANIFOLD_MESH") as error:
        prepare_open_surface_draft(nonmanifold_stl(), "stl", 1.0, tmp_path / "draft")

    assert error.value.details["nonmanifold_edges"] == 1
    assert error.value.details["maximum_edge_incidence"] == 3
    assert error.value.details["status"] == "INVALID_GEOMETRY"


def test_api_explains_nonmanifold_rejection_and_does_not_publish_candidate(
    fixture_client, monkeypatch
):
    client, workspace = fixture_client
    project_id = client.post("/api/v1/projects", json={"name": "Nonmanifold scan"}).json()["id"]
    uploaded = client.post(
        f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=ambiguous.stl",
        content=nonmanifold_stl(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201, uploaded.text
    asset_id = uploaded.json()["asset_id"]
    calibrated = client.post(
        f"/api/v1/projects/{project_id}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "known-mm-scale",
            "user_confirmed": True,
        },
    )
    assert calibrated.status_code == 200, calibrated.text

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(
        api,
        "_new_smart_gpu_engine",
        lambda: SmartGPUEngine(device=torch.device("cpu")),
    )
    response = client.post(
        f"/api/v1/projects/{project_id}/smart-gpu/reconstruct",
        json={"expected_revision": 2, "asset_id": asset_id, "user_confirmed": True},
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "INVALID_GEOMETRY"
    assert detail["reason_code"] == "NONMANIFOLD_MESH"
    assert detail["surface_topology"]["nonmanifold_edges"] == 1
    assert detail["next_step"]
    with Store(workspace).connect() as connection:
        revision = connection.execute(
            "SELECT revision FROM projects WHERE id=?", (project_id,)
        ).fetchone()["revision"]
    assert revision == 2
