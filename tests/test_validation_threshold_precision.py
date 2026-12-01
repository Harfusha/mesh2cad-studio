from __future__ import annotations

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.adaptive import validation
from scan2cad_recovery.adaptive.contracts import (
    Candidate,
    CandidateRepresentation,
    Observation,
    compute_geometry_hash,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.triangle_distance import point_triangle_distance

pytestmark = pytest.mark.integration


def evidence_for(point):
    obs = Observation(
        id="measured",
        asset_hash="fixture",
        source_kind="FIXTURE",
        samples=np.asarray([point]),
    )
    evidence = EvidenceMap(voxel_size_mm=0.01)
    evidence.add_observation(obs, carve_free_space=False)
    return evidence


def candidate_for(mesh):
    digest = compute_geometry_hash(mesh)
    return Candidate(
        id="candidate",
        representation=CandidateRepresentation.ORGANIC_MESH,
        artifact_hash=digest,
        geometry_hash=digest,
        geometry_ref=mesh,
    )


def test_precise_distance_controls_rms_threshold_without_approving_open_surface():
    point = np.array([-0.05209958862559034, 0.05662648637578871, 0.026145473724910145])
    triangle = np.array(
        [
            [-0.05209429934620857, 0.0559627003967762, 0.02662709914147854],
            [-0.05225279927253723, 0.056725699454545975, 0.025927899405360222],
            [-0.05231739953160286, 0.057381998747587204, 0.02661770023405552],
        ]
    )
    mesh = trimesh.Trimesh(vertices=triangle, faces=[[0, 1, 2]], process=False)
    evidence = evidence_for(point)
    actual = evidence.get_surface_cloud()[0].astype(np.float64)
    exact = point_triangle_distance(actual - triangle[0], triangle - triangle[0])
    old = trimesh.proximity.closest_point(mesh, actual[None, :])[1][0]
    assert old > exact
    threshold = (old + exact) / 2
    accepted_fit = validation.validate_candidate(
        candidate_for(mesh), evidence, max_acceptable_rms_mm=threshold
    )
    assert accepted_fit.source_fit_rms_mm == pytest.approx(exact, rel=0, abs=1e-14)
    assert not any(
        reason.startswith("SOURCE_FIT_RMS_TOO_HIGH") for reason in accepted_fit.reasons
    )
    assert (
        accepted_fit.validation_status == "REVIEW_REQUIRED"
        and not accepted_fit.export_eligible
    )
    rejected_fit = validation.validate_candidate(
        candidate_for(mesh), evidence, max_acceptable_rms_mm=exact * 0.9
    )
    assert any(
        reason.startswith("SOURCE_FIT_RMS_TOO_HIGH") for reason in rejected_fit.reasons
    )
    assert (
        rejected_fit.validation_status == "REJECTED"
        and not rejected_fit.export_eligible
    )


@pytest.mark.parametrize("stage", ["evidence", "distance"])
def test_failed_revalidation_revokes_prior_candidate_approval(monkeypatch, stage):
    mesh = trimesh.creation.box()
    candidate = candidate_for(mesh)
    evidence = evidence_for([0.5, 0.0, 0.0])
    receipt = validation.validate_candidate(candidate, evidence)
    assert receipt.validation_status == "VALIDATED" and receipt.export_eligible
    assert candidate.is_exportable

    def fail(*_args, **_kwargs):
        raise ValueError("simulated numerical failure")

    if stage == "evidence":
        monkeypatch.setattr(evidence, "get_surface_cloud", fail)
    else:
        monkeypatch.setattr(validation, "_source_surface_distances", fail)
    with pytest.raises(ValueError, match="simulated numerical failure"):
        validation.validate_candidate(candidate, evidence)
    assert not candidate.is_exportable
    assert not candidate.export_approved
    assert candidate.validation_report_id is None
    assert candidate.validation_status == "UNVALIDATED"
