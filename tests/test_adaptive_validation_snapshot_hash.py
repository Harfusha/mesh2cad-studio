from __future__ import annotations

import hashlib
import json

import cadquery as cq
import numpy as np
import pytest

from scan2cad_recovery.adaptive.contracts import (
    Candidate,
    CandidateRepresentation,
    Observation,
    compute_geometry_hash,
    sha256_of_array,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.validation import _snapshot_json_default, validate_candidate

pytestmark = pytest.mark.unit


def test_snapshot_numeric_arrays_use_a_stable_content_digest():
    image = np.arange(24, dtype=np.uint8).reshape(2, 4, 3)
    encoded = json.loads(json.dumps({"image": image}, default=_snapshot_json_default))["image"]
    expected = {
        "__numpy_array_sha256__": hashlib.sha256(image.view(np.uint8)).hexdigest(),
        "dtype": image.dtype.str,
        "shape": [2, 4, 3],
    }
    assert encoded == expected

    changed = image.copy()
    changed[0, 0, 0] ^= 1
    changed_encoded = json.loads(
        json.dumps({"image": changed}, default=_snapshot_json_default)
    )["image"]
    assert changed_encoded != encoded
    assert len(json.dumps(encoded)) < 256


def test_validation_snapshot_hash_binds_hard_dimension_constraints():
    samples = np.asarray([[x, y, z] for x in (-10, 10) for y in (-10, 10) for z in (-10, 10)], dtype=np.float32)
    image = np.zeros((3, 4, 3), dtype=np.uint8)
    evidence = EvidenceMap()
    evidence.add_observation(Observation(
        id="scan", asset_hash=sha256_of_array(samples), source_kind="FERRET_SCAN", samples=samples,
        metadata={"image_bgr": image},
    ))
    solid = cq.Workplane("XY").box(20, 20, 20).val()
    candidate = Candidate(
        id="candidate", representation=CandidateRepresentation.BREP_SOLID,
        geometry_hash=compute_geometry_hash(solid), geometry_ref=solid, is_solid=True,
        evidence_ids=["scan"],
    )
    first = validate_candidate(candidate, evidence, dimension_constraints=[
        {"constraint_id": "dimension", "target": "extent_x_mm", "operator": "==", "mm": 20.0},
    ])
    changed = validate_candidate(candidate, evidence, dimension_constraints=[
        {"constraint_id": "dimension", "target": "extent_x_mm", "operator": "==", "mm": 21.0},
    ])
    assert first.evidence_snapshot_hash != changed.evidence_snapshot_hash

    observation = evidence.observations["scan"]
    observation.samples[0, 0] += 2.0
    observation.transform_revision = 2
    moved = validate_candidate(candidate, evidence, dimension_constraints=[
        {"constraint_id": "dimension", "target": "extent_x_mm", "operator": "==", "mm": 20.0},
    ])
    assert first.evidence_snapshot_hash != moved.evidence_snapshot_hash

    image[0, 0, 0] = 1
    photo_changed = validate_candidate(candidate, evidence, dimension_constraints=[
        {"constraint_id": "dimension", "target": "extent_x_mm", "operator": "==", "mm": 20.0},
    ])
    assert first.evidence_snapshot_hash != photo_changed.evidence_snapshot_hash


@pytest.mark.parametrize("size_mm", [20.0, 100.0])
def test_occ_same_surface_has_precise_repeatable_validation(size_mm):
    half = size_mm / 2
    axis = np.linspace(-half, half, 21, dtype=np.float32)
    points = []
    for a in axis:
        for b in axis:
            points.extend([
                (a, b, -half), (a, b, half),
                (a, -half, b), (a, half, b),
                (-half, a, b), (half, a, b),
            ])
    samples = np.asarray(points, dtype=np.float32)
    evidence = EvidenceMap(voxel_size_mm=0.05)
    evidence.add_observation(Observation(
        id="scan", asset_hash=sha256_of_array(samples), source_kind="FERRET_SCAN",
        samples=samples,
    ))
    solid = cq.Workplane("XY").box(size_mm, size_mm, size_mm).val()
    candidate = Candidate(
        id="candidate", representation=CandidateRepresentation.BREP_SOLID,
        geometry_hash=compute_geometry_hash(solid), geometry_ref=solid,
        is_solid=True, evidence_ids=["scan"],
    )

    receipts = [validate_candidate(candidate, evidence) for _ in range(2)]
    assert all(r.details["source_distance_method"] == "B_REP_TESSELLATION_0.05MM" for r in receipts)
    assert all(r.source_fit_rms_mm < 0.05 for r in receipts)
    assert [r.validation_status for r in receipts] == [receipts[0].validation_status] * 2
    assert receipts[0].source_fit_rms_mm == receipts[1].source_fit_rms_mm
