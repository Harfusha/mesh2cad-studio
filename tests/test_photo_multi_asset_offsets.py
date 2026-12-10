"""Reproduction and regression tests for photo multi-asset face offsets and pose confirmation gating (§S2C-406, §S2C-409)."""
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery import photo_projection
pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_r08_photo_multi_asset_face_offsets() -> None:
    """R-08: Scan A (100v, 200f), Scan B (150v, 300f) -> Scan B face_start must be 200, not 100."""
    # Build two mock assets
    v_a = np.zeros((100, 3), dtype=np.float64)
    # Valid triangles referencing vertices 0..99
    f_a = np.zeros((200, 3), dtype=np.int64)
    f_a[:, 0] = 0
    f_a[:, 1] = 1
    f_a[:, 2] = 2

    v_b = np.ones((150, 3), dtype=np.float64)
    # Valid triangles referencing vertices 0..149
    f_b = np.zeros((300, 3), dtype=np.int64)
    f_b[:, 0] = 0
    f_b[:, 1] = 1
    f_b[:, 2] = 2

    # Call compute_multi_asset_face_ranges or test propose_project_photo_regions
    vertex_offset, global_face_offset, ranges = photo_projection.compute_multi_asset_face_ranges([
        {"asset_id": "asset_a", "sha256": "sha_a", "vertices": v_a, "faces": f_a},
        {"asset_id": "asset_b", "sha256": "sha_b", "vertices": v_b, "faces": f_b},
    ])

    assert len(ranges) == 2
    range_a = ranges[0]
    range_b = ranges[1]

    assert range_a["face_start"] == 0
    assert range_a["face_end_exclusive"] == 200
    assert range_a["face_count"] == 200

    # P0 Bug S2C-406 was: face_start for B was set to len(v_a)=100 instead of len(f_a)=200!
    assert range_b["face_start"] == 200, f"Expected face_start=200, got {range_b['face_start']}"
    assert range_b["face_end_exclusive"] == 500, f"Expected face_end_exclusive=500, got {range_b['face_end_exclusive']}"
    assert range_b["face_count"] == 300


def test_r09_three_assets_mapping_coverage_and_continuity() -> None:
    """R-09: 3 scans with different vertex and face counts: verify continuity and invertible face mapping."""
    assets = [
        {"asset_id": "s1", "sha256": "sha1", "vertices": np.zeros((50, 3)), "faces": np.zeros((80, 3), dtype=np.int64)},
        {"asset_id": "s2", "sha256": "sha2", "vertices": np.zeros((120, 3)), "faces": np.zeros((150, 3), dtype=np.int64)},
        {"asset_id": "s3", "sha256": "sha3", "vertices": np.zeros((30, 3)), "faces": np.zeros((45, 3), dtype=np.int64)},
    ]

    vertex_offset, global_face_offset, ranges = photo_projection.compute_multi_asset_face_ranges(assets)

    assert vertex_offset == 50 + 120 + 30
    assert global_face_offset == 80 + 150 + 45
    assert ranges[0]["face_start"] == 0 and ranges[0]["face_end_exclusive"] == 80
    assert ranges[1]["face_start"] == 80 and ranges[1]["face_end_exclusive"] == 230
    assert ranges[2]["face_start"] == 230 and ranges[2]["face_end_exclusive"] == 275

    # Check mapping function from global face ID to source asset and local face index
    asset_id, local_idx = photo_projection.resolve_global_face_to_source(85, ranges)
    assert asset_id == "s2"
    assert local_idx == 5

    asset_id_3, local_idx_3 = photo_projection.resolve_global_face_to_source(250, ranges)
    assert asset_id_3 == "s3"
    assert local_idx_3 == 20


def test_r15_photo_pose_user_confirmation_gating() -> None:
    """R-15: Camera pose without explicit user_confirmed=True must be gated as PREVIEW_ONLY / REVIEW_REQUIRED."""
    unconfirmed_pose = {
        "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "translation": [0, 0, 100],
        # user_confirmed omitted!
    }

    status, allow_mutation = photo_projection.evaluate_pose_confirmation_gate(unconfirmed_pose)
    assert not allow_mutation, "Downstream mutation must not be allowed when user_confirmed is omitted"
    assert status in ("PREVIEW_ONLY", "PROJECTION_REVIEW_REQUIRED")

    false_confirmed_pose = dict(unconfirmed_pose, user_confirmed=False)
    status_false, allow_false = photo_projection.evaluate_pose_confirmation_gate(false_confirmed_pose)
    assert not allow_false
    assert status_false in ("PREVIEW_ONLY", "PROJECTION_REVIEW_REQUIRED")

    confirmed_pose = dict(unconfirmed_pose, user_confirmed=True, pose_sha="abc123sha")
    status_ok, allow_ok = photo_projection.evaluate_pose_confirmation_gate(confirmed_pose)
    assert allow_ok
    assert status_ok == "PROJECTION_CONFIRMED"
