"""Precision regression tests for point-cloud completion."""

import numpy as np
import pytest

from scan2cad_recovery.adaptive.backends.cad_backends import PointCloudCompletionBackend
from scan2cad_recovery.adaptive.contracts import (
    CandidateRepresentation,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    sha256_of_array,
)

pytestmark = pytest.mark.unit


def test_completion_preserves_high_offset_measured_points_and_inference() -> None:
    axis = np.linspace(-15.0, 15.0, 9)
    measured = np.asarray(
        [
            (x, y, z)
            for x in axis
            for y in axis
            for z in axis
            if x >= 0.0 and (x in (-15.0, 15.0) or y in (-15.0, 15.0) or z in (-15.0, 15.0))
        ],
        dtype=np.float64,
    ) + np.asarray([1e8, -1e8, 1e8])
    observation = Observation(
        id="high_offset_half_box",
        asset_hash=sha256_of_array(measured),
        source_kind="FERRET_SCAN",
        samples=measured,
    )

    result = PointCloudCompletionBackend().execute(
        ReconstructionRequest(
            request_id="high_offset_completion",
            observations=[observation],
            target_regions=[],
        )
    )

    candidate = result.candidates[0]
    assert candidate.representation == CandidateRepresentation.POINT_CLOUD
    assert candidate.geometry_ref.dtype == np.float64
    np.testing.assert_array_equal(candidate.geometry_ref[: len(measured)], measured)
    assert result.evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS
    assert result.evidence_produced
    inferred = result.evidence_produced[0]
    assert inferred.evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS
    assert inferred.samples.dtype == np.float64
    assert len(inferred.samples) == result.diagnostic_details["inferred_points"] > 0
