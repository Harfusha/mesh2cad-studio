import hashlib
from typing import Any

import numpy as np
import pytest

from scan2cad_recovery.photo_projection import propose_photo_region_projection, _compute_rle

pytestmark = pytest.mark.unit


def _pose(confidence: float = 0.9) -> dict[str, Any]:
    return {
        "status": "READY_FOR_REVIEW",
        "user_confirmed": True,
        "confidence": confidence,
        "projection_matrix": [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
        ],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0.0, 0.0, 0.0],
    }


def _annotation(
    x1: float = 0.2, y1: float = 0.2, x2: float = 0.8, y2: float = 0.8
) -> dict[str, Any]:
    return {
        "annotation_id": "pann_density",
        "region_type": "fixture",
        "polygon": [
            {"x": x1, "y": y1},
            {"x": x2, "y": y1},
            {"x": x2, "y": y2},
            {"x": x1, "y": y2},
        ],
    }


def test_coplanar_adjacent_triangles_not_marked_ambiguous() -> None:
    # T3-05: Create a flat 2D grid of 2x2 quads = 8 triangles at depth 2.0
    # In old implementation, multiple triangles in the same depth tile were falsely marked 'tied'
    depth = 2.0
    # Grid of vertices in normalized projection space (0.4 to 0.6)
    xs = np.linspace(0.4, 0.6, 4) * depth
    ys = np.linspace(0.4, 0.6, 4) * depth
    grid_x, grid_y = np.meshgrid(xs, ys)
    vertices = np.column_stack((grid_x.ravel(), grid_y.ravel(), np.full(16, depth)))

    face_rows = []
    for r in range(3):
        for c in range(3):
            v0 = r * 4 + c
            v1 = v0 + 1
            v2 = (r + 1) * 4 + c
            v3 = v2 + 1
            face_rows.append([v0, v1, v2])
            face_rows.append([v1, v3, v2])
    faces = np.asarray(face_rows, dtype=np.int64)

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation(0.3, 0.3, 0.7, 0.7)],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    region = result["regions"][0]
    # All 18 adjacent coplanar triangles must be VISIBLE, not ambiguous!
    assert region["visible_face_count"] == len(faces)
    assert region["ambiguous_face_count"] == 0
    assert sorted(region["visible_face_indices"]) == list(range(len(faces)))


def test_partial_triangle_intersection_with_annotation_polygon() -> None:
    # A partially covered triangle is unknown even when two vertices lie in the ROI.
    depth = 2.0
    # Polygon is [0.4, 0.4] to [0.6, 0.6]
    # Triangle vertices at depth 2.0:
    # v0 = [0.45, 0.55] * depth (inside polygon)
    # v1 = [0.55, 0.55] * depth (inside polygon)
    # v2 = [0.50, 0.80] * depth (way outside polygon)
    # Centroid: [(0.45+0.55+0.50)/3, (0.55+0.55+0.80)/3] = [0.50, 0.633] -> outside polygon!
    vertices = np.array([
        [0.45 * depth, 0.55 * depth, depth],
        [0.55 * depth, 0.55 * depth, depth],
        [0.50 * depth, 0.80 * depth, depth],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation(0.4, 0.4, 0.6, 0.6)],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    region = result["regions"][0]
    assert region["visible_face_count"] == 0
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]
    assert region["partial_roi_or_image_face_uncertain"] == 1


def test_dense_mesh_safe_mask_representation_over_10k_faces() -> None:
    # T3-15: Mesh with 12,000 faces all visible inside annotation polygon.
    # Verifies that truncation is tracked, but mask_rle and mask_sha256 fully represent all 12,000 faces.
    depth = 2.0
    # 100 x 60 quads = 12,000 triangles in [0.35, 0.65] x [0.35, 0.65]
    nx, ny = 101, 61
    xs = np.linspace(0.35, 0.65, nx) * depth
    ys = np.linspace(0.35, 0.65, ny) * depth
    grid_x, grid_y = np.meshgrid(xs, ys)
    vertices = np.column_stack((grid_x.ravel(), grid_y.ravel(), np.full(nx * ny, depth)))
    face_rows = []
    for r in range(ny - 1):
        for c in range(nx - 1):
            v0 = r * nx + c
            v1 = v0 + 1
            v2 = (r + 1) * nx + c
            v3 = v2 + 1
            face_rows.append([v0, v1, v2])
            face_rows.append([v1, v3, v2])
    faces = np.asarray(face_rows, dtype=np.int64)
    n_faces = len(faces)

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation(0.2, 0.2, 0.8, 0.8)],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    region = result["regions"][0]
    assert region["visible_face_count"] == n_faces
    assert region["visible_indices_truncated"] is True
    assert len(region["visible_face_indices"]) == 10_000  # Capped list for JSON safety
    assert "mask_rle" in region
    assert "mask_sha256" in region

    # Verify RLE decodes to exact 12,000 face count
    total_decoded = sum(run[1] for run in region["mask_rle"])
    assert total_decoded == n_faces
    expected_digest = hashlib.sha256(np.arange(n_faces, dtype=np.int64).tobytes()).hexdigest()
    assert region["mask_sha256"] == expected_digest


def test_needs_pose_review_on_unconfirmed_pose() -> None:
    # S2C-322: Verify rejection / review status when pose needs confirmation
    depth = 2.0
    vertices = np.array([
        [0.45 * depth, 0.45 * depth, depth],
        [0.55 * depth, 0.45 * depth, depth],
        [0.50 * depth, 0.55 * depth, depth],
    ])
    faces = np.array([[0, 1, 2]], dtype=np.int64)

    unconfirmed_pose = _pose()
    unconfirmed_pose["user_confirmed"] = False

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation()],
        unconfirmed_pose,
        image_width=1000,
        image_height=1000,
    )
    assert result["status"] == "NEEDS_POSE_REVIEW"
    assert result["needs_user_confirmation"] is True
    assert result["regions"] == []
