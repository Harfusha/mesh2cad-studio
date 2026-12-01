from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.adaptive.backends.surface_backends import (
    DualContouringSurfaceBackend,
)
from scan2cad_recovery.adaptive.contracts import (
    Observation,
    ReconstructionRequest,
    compute_geometry_hash,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.validation import validate_candidate

pytestmark = pytest.mark.integration


def test_fandisk_nonmanifold_qef_is_not_export_approved():
    fixture = Path(__file__).resolve().parents[1] / "fixtures/real_scans/fandisk.ply"
    source = trimesh.load(fixture, file_type="ply", force="mesh", process=True)
    observation = Observation(
        id="fandisk",
        asset_hash=hashlib.sha256(fixture.read_bytes()).hexdigest(),
        source_kind="FIXTURE",
        samples=np.asarray(source.vertices),
        normals=np.asarray(source.vertex_normals),
    )
    request = ReconstructionRequest(
        request_id="topology-check",
        observations=[observation],
        target_regions=[],
        parameters={"grid_resolution": 32},
    )
    result = DualContouringSurfaceBackend().execute(request)
    assert result.status == "SUCCESS"
    candidate = result.candidates[0]
    edges = np.sort(candidate.geometry_ref.edges, axis=1)
    _, incidence = np.unique(edges, axis=0, return_counts=True)
    nonmanifold = np.count_nonzero(incidence > 2) > 0
    broken = trimesh.Trimesh(
        vertices=candidate.geometry_ref.vertices.copy(),
        faces=np.vstack(
            [candidate.geometry_ref.faces, candidate.geometry_ref.faces[0]]
        ),
        process=False,
    )
    _, broken_incidence = np.unique(
        np.sort(broken.edges, axis=1), axis=0, return_counts=True
    )
    assert np.count_nonzero(broken_incidence > 2) > 0
    bad_candidate = replace(
        candidate,
        geometry_ref=broken,
        artifact_hash=compute_geometry_hash(broken),
        is_solid=False,
    )
    evidence = EvidenceMap(voxel_size_mm=0.01)
    evidence.add_observation(observation, carve_free_space=False)
    bad_receipt = validate_candidate(bad_candidate, evidence)
    assert bad_receipt.details["mesh_nonmanifold_edge_count"] == int(
        np.count_nonzero(broken_incidence > 2)
    )
    assert bad_receipt.details["mesh_boundary_edge_count"] == int(
        np.count_nonzero(broken_incidence == 1)
    )
    assert any(reason.startswith("NONMANIFOLD_EDGES") for reason in bad_receipt.reasons)
    assert bad_receipt.validation_status != "VALIDATED"
    assert not bad_receipt.export_eligible
    assert not bad_candidate.export_approved
    assert not bad_candidate.is_solid
    open_mesh = trimesh.Trimesh(
        vertices=source.vertices.copy(), faces=source.faces[:1].copy(), process=False
    )
    open_candidate = replace(
        candidate,
        geometry_ref=open_mesh,
        artifact_hash=compute_geometry_hash(open_mesh),
        is_solid=False,
    )
    open_receipt = validate_candidate(open_candidate, evidence)
    assert open_receipt.details["mesh_boundary_edge_count"] == 3
    assert open_receipt.details["mesh_nonmanifold_edge_count"] == 0
    assert not any(
        reason.startswith("NONMANIFOLD_EDGES") for reason in open_receipt.reasons
    )
    closed_candidate = replace(
        candidate,
        geometry_ref=source,
        artifact_hash=compute_geometry_hash(source),
        is_solid=True,
    )
    closed_receipt = validate_candidate(closed_candidate, evidence)
    assert closed_receipt.details["mesh_boundary_edge_count"] == 0
    assert closed_receipt.details["mesh_nonmanifold_edge_count"] == 0
    receipt = validate_candidate(candidate, evidence)
    if nonmanifold:
        assert receipt.details["mesh_nonmanifold_edge_count"] == int(
            np.count_nonzero(incidence > 2)
        )
        assert receipt.validation_status != "VALIDATED"
        assert not receipt.export_eligible
        assert not candidate.export_approved
        assert not candidate.is_solid
    else:
        assert candidate.geometry_ref.is_watertight
