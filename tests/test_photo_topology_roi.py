"""Reproduction and regression tests for photo topology signatures and polygon overlap (§S2C-408, §S2C-414)."""
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery import photo_projection
pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_r12_different_triangles_with_same_component_sorted_coords_not_duplicate() -> None:
    """R-12 (§S2C-408): Triangle A [(0,0,0),(1,2,0),(2,1,0)] and Triangle B [(0,1,0),(1,0,0),(2,2,0)]
    must NOT be detected as duplicates.
    """
    points = np.array([
        # Vertices for Triangle A
        [0.0, 0.0, 0.0],  # 0
        [1.0, 2.0, 0.0],  # 1
        [2.0, 1.0, 0.0],  # 2
        # Vertices for Triangle B
        [0.0, 1.0, 0.0],  # 3
        [1.0, 0.0, 0.0],  # 4
        [2.0, 2.0, 0.0],  # 5
    ], dtype=np.float64)

    triangles = np.array([
        [0, 1, 2],  # Triangle A
        [3, 4, 5],  # Triangle B
    ], dtype=np.int64)

    candidate_indices = np.array([0, 1], dtype=np.int64)
    visible = np.array([True, True], dtype=bool)
    depth = np.array([10.0, 10.0], dtype=np.float64)
    face_uv = np.zeros((2, 2), dtype=np.float64)

    tied_mask = photo_projection._find_depth_ties(
        candidate_indices, visible, depth, triangles, face_uv, tolerance=1e-3, points=points
    )

    # In the buggy code, tied_mask was True for both because sorting was component-wise!
    assert not np.any(tied_mask), (
        "Triangles A and B have different vertex sets and must NOT be flagged as depth ties / duplicates"
    )


def test_r13_same_triangle_vertex_permutation_is_duplicate() -> None:
    """R-13: Same triangle under vertex index permutation IS detected as duplicate."""
    points = np.array([
        [0.0, 0.0, 0.0],  # 0
        [1.0, 2.0, 0.0],  # 1
        [2.0, 1.0, 0.0],  # 2
        # Same geometric vertices in different slots
        [2.0, 1.0, 0.0],  # 3 (same as 2)
        [0.0, 0.0, 0.0],  # 4 (same as 0)
        [1.0, 2.0, 0.0],  # 5 (same as 1)
    ], dtype=np.float64)

    triangles = np.array([
        [0, 1, 2],  # Face 0
        [3, 4, 5],  # Face 1 (permuted identical geometry)
    ], dtype=np.int64)

    candidate_indices = np.array([0, 1], dtype=np.int64)
    visible = np.array([True, True], dtype=bool)
    depth = np.array([10.0, 10.0], dtype=np.float64)
    face_uv = np.zeros((2, 2), dtype=np.float64)

    tied_mask = photo_projection._find_depth_ties(
        candidate_indices, visible, depth, triangles, face_uv, tolerance=1e-3, points=points
    )

    assert np.all(tied_mask), "Permuted identical triangles must be recognized as duplicate geometry"


def test_r14_sliver_triangle_intersecting_polygon_detected() -> None:
    """R-14 (§S2C-414): A long thin triangle crossing ROI polygon without centroid and without 2 vertices inside."""
    # Polygon is a box from (10, 10) to (20, 20)
    polygon = np.array([
        [10.0, 10.0],
        [20.0, 10.0],
        [20.0, 20.0],
        [10.0, 20.0],
    ], dtype=np.float64)

    # Long thin triangle from (-50, 15) to (80, 15) with tiny height y=[14.9, 15.1]
    # Centroid is at (( -50 + 80 + 80)/3 = 36.6, 15) which is OUTSIDE [10, 20]!
    # Vertices 0 is (-50, 15) [OUTSIDE]
    # Vertex 1 is (80, 14.9) [OUTSIDE]
    # Vertex 2 is (80, 15.1) [OUTSIDE]
    # Zero vertices inside! Centroid outside! But it cleanly traverses the middle of the ROI!
    tri_pts_2d = np.array([
        [-50.0, 15.0],
        [80.0, 14.9],
        [80.0, 15.1],
    ], dtype=np.float64)

    overlaps = photo_projection.triangle_polygon_overlap_2d(tri_pts_2d, polygon)
    assert overlaps, "Crossing sliver triangle must be detected as overlapping the ROI polygon"


def test_audit6_photo_roi_intersection_without_two_vertices_inside() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    vertices = np.array([
        [0.2, 0.2, 2.0], [1.8, 0.2, 2.0], [1.0, 1.8, 2.0],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": 0.95,
        "user_confirmed": True,
        "projection_matrix": [[1., 0., 0., 0.], [0., 1., 0., 0.], [0., 0., 1., 0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "crossing-strip", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x, y in [
            (0.45, 0.2), (0.55, 0.2), (0.55, 0.25), (0.45, 0.25),
        ]],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], pose, image_width=1000, image_height=1000)
    assert result["status"] == "READY_FOR_REVIEW"
    # A thin ROI crossing part of a triangle cannot certify visibility of the
    # *entire* face. Preserve the observation as uncertain, not fully visible.
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["regions"][0]["ambiguous_face_indices"] == [0]
    assert result["geometry_changed"] is False


def test_audit6_roi_boundary_touches_and_collinearity() -> None:
    from scan2cad_recovery.photo_projection import _segments_intersect_2d
    assert _segments_intersect_2d(
        *(np.asarray(point, dtype=np.float64) for point in
          ([0., 0.], [2., 0.], [1., 0.], [3., 0.]))
    )
    assert _segments_intersect_2d(
        *(np.asarray(point, dtype=np.float64) for point in
          ([0., 0.], [1., 1.], [1., 1.], [2., 0.]))
    )
    assert not _segments_intersect_2d(
        *(np.asarray(point, dtype=np.float64) for point in
          ([0., 0.], [1., 0.], [2., 0.], [3., 0.]))
    )


def test_audit7_roi_crossing_triangle_with_centroid_outside_image_is_ambiguous() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    # Two vertices are near the image center, but triangle's third vertex
    # is far beyond the right image edge. Centroid is outside [0,1].
    vertices = np.array([
        [0.8, 0.8, 2.0], [1.2, 0.8, 2.0], [6.0, 4.0, 2.0],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": 0.95, "user_confirmed": True,
        "projection_matrix": [[1., 0., 0., 0.], [0., 1., 0., 0.], [0., 0., 1., 0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "region_type": "fixture", "annotation_id": "outside-centroid",
        "polygon": [{"x": x, "y": y} for x, y in [
            (0.47, 0.42), (0.53, 0.42), (0.53, 0.46), (0.47, 0.46),
        ]],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], pose, image_width=1000, image_height=1000)
    assert result["status"] == "READY_FOR_REVIEW"
    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]
    assert region["roi_crossing_faces_with_outside_centroid_uncertain"] == 1
    assert result["geometry_changed"] is False


def test_audit9_topology_vectorized_duplicate_vertex_permutations() -> None:
    # Row-wise lexsort must sort 3D vertex triplets, not X/Y/Z columns.
    rng = np.random.default_rng(901)
    base = rng.uniform(-25, 25, (128, 3, 3))
    mirrored = np.copy(base)
    mirrored[:, [0, 1, 2]] = base[:, [2, 0, 1]]
    all_faces = np.concatenate((base, mirrored), axis=0)
    vertices = all_faces.reshape(-1, 3)
    triangles = np.arange(len(vertices), dtype=np.int64).reshape(-1, 3)
    indices = np.arange(len(triangles))
    tied = photo_projection._find_depth_ties(
        indices, np.ones(len(indices), dtype=bool),
        np.ones(len(indices)), triangles, np.zeros((len(indices), 2)),
        tolerance=0.0001, points=vertices,
    )
    assert tied.tolist() == [True] * len(indices)


def test_audit9_duplicate_triangles_at_large_world_translation() -> None:
    base = np.array([
        [0., 0., 0.], [2., 1., 0.], [1., 0., 2.],
    ], dtype=np.float64)
    translation = np.array([1e12, -1e12, 2e12])
    vertices = np.concatenate([base + translation, base[[2, 0, 1]] + translation])
    triangles = np.array([[0, 1, 2], [3, 4, 5]])
    tied = photo_projection._find_depth_ties(
        np.array([0, 1]), np.array([True, True]), np.ones(2),
        triangles, np.zeros((2, 2)), tolerance=0.001, points=vertices,
    )
    assert tied.tolist() == [True, True]


def test_audit9_topology_unrepresentable_int64_quantization_fails_closed() -> None:
    vertices = np.array([
        [0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
        [1e16, 0., 0.], [1e16+10., 0., 0.], [1e16, 10., 0.],
    ], dtype=np.float64)
    triangles = np.array([[0, 1, 2], [3, 4, 5]])
    tied = photo_projection._find_depth_ties(
        np.array([0, 1]), np.array([True, True]), np.ones(2),
        triangles, np.zeros((2, 2)), tolerance=0.01, points=vertices,
    )
    assert tied.tolist() == [True, True]


def test_audit9_large_roi_intersection_budget_rejected_without_unbounded_work() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    vertices = np.array([
        [0.2, 0.2, 2.0], [1.8, 0.2, 2.0], [1.0, 1.8, 2.0],
    ])
    # Every triangle crosses the ROI without an inside centroid or 2 inside
    # vertices; this must stop at the budget, not allocate unbounded work.
    faces = np.tile(np.array([[0, 1, 2]], dtype=np.int64), (100_005, 1))
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": 0.95,
        "user_confirmed": True,
        "projection_matrix": [[1., 0., 0., 0.], [0., 1., 0., 0.], [0., 0., 1., 0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "many-crossings", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x, y in [
            (0.45, 0.2), (0.55, 0.2), (0.55, 0.25), (0.45, 0.25),
        ]],
    }
    response = propose_photo_region_projection(
        vertices, faces, [roi], pose, image_width=1000, image_height=1000,
    )
    assert response["status"] == "PHOTO_ROI_INTERSECTION_BUDGET_EXCEEDED"
    assert response["regions"] == []
    assert response["geometry_changed"] is False


def test_audit9_roi_chunk_boundary_does_not_change_empty_projection() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    vertices = np.array([[0.2, 0.2, 2.], [0.3, 0.2, 2.], [0.2, 0.3, 2.]])
    faces = np.tile(np.array([[0, 1, 2]], dtype=np.int64), (100_001, 1))
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": 0.95, "user_confirmed": True,
        "projection_matrix": [[1., 0., 0., 0.], [0., 1., 0., 0.], [0., 0., 1., 0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "unrelated", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x, y in [
            (.8, .8), (.9, .8), (.9, .9), (.8, .9),
        ]],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], pose, image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_count"] == 0
    assert result["regions"][0]["ambiguous_face_count"] == 0


def test_audit10_equal_depth_different_faces_in_one_tile_are_ambiguous() -> None:
    # Two different triangles with different vertex indices at almost equal
    # depth in a shared 16-pixel tile: no duplicate-topology signature exists,
    # but neither face is independently proven visible.
    vertices = np.array([
        [0., 0., 2.], [1., 0., 2.], [0., 1., 2.],
        [.1, .1, 2.00001], [1.1, .1, 2.00001], [.1, 1.1, 2.00001],
    ])
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    mask = photo_projection._find_depth_ties(
        np.array([0, 1]), np.array([True, True]),
        np.array([2., 2.00001]), faces,
        face_uv=np.array([[.5, .5], [.503, .503]]),
        tolerance=np.array([0.0001, 0.0001]),
        vis_cells=np.array([10, 10]), points=vertices,
    )
    assert mask.tolist() == [True, True]


def test_audit10_different_depths_or_tiles_do_not_cause_false_ties() -> None:
    vertices = np.array([
        [0., 0., 2.], [1., 0., 2.], [0., 1., 2.],
        [.1, .1, 4.], [1.1, .1, 4.], [.1, 1.1, 4.],
        [.1, .1, 2.], [1.1, .1, 2.], [.1, 1.1, 2.],
    ])
    faces = np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]], dtype=np.int64)
    mask = photo_projection._find_depth_ties(
        np.arange(3), np.ones(3, dtype=bool),
        np.array([2., 4., 2.]), faces,
        face_uv=np.array([[.5, .5], [.503, .503], [.9, .9]]),
        tolerance=np.full(3, .0001),
        vis_cells=np.array([10, 10, 11]), points=vertices,
    )
    assert mask.tolist() == [False, False, False]


def test_audit10_invalid_visibility_tolerances_fail_closed() -> None:
    vertices = np.array([
        [0., 0., 2.], [1., 0., 2.], [0., 1., 2.],
        [.1, .1, 2.], [1.1, .1, 2.], [.1, 1.1, 2.],
    ])
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    with pytest.raises(ValueError, match="INVALID_PHOTO_VISIBILITY_TOLERANCE"):
        photo_projection._find_depth_ties(
            np.array([0, 1]), np.array([True, True]),
            np.array([2., 2.]), faces, np.zeros((2, 2)),
            tolerance=np.array([float("nan"), .0001]),
            vis_cells=np.array([10, 10]), points=vertices,
        )


def test_audit12_projected_triangle_crosses_image_boundary_is_uncertain() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    # Centroid and two vertices fall inside the image/ROI, third x is > 1.
    vertices = np.array([
        [0.8, 0.8, 2.0], [2.8, 0.8, 2.0], [1.2, 1.2, 2.0],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": .95, "user_confirmed": True,
        "projection_matrix": [[1.,0.,0.,0.], [0.,1.,0.,0.], [0.,0.,1.,0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "partial-image", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x, y in [
            (.2, .2), (.9, .2), (.9, .9), (.2, .9),
        ]],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], pose, image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]
    assert region["partial_roi_or_image_face_uncertain"] == 1
    assert region["roi_is_convex"] is True


def test_audit12_roi_boundary_crossing_is_uncertain_even_when_centroid_inside() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    vertices = np.array([
        [.8, .8, 2.], [1.2, .8, 2.], [1., 1.8, 2.],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": .9, "user_confirmed": True,
        "projection_matrix": [[1.,0.,0.,0.], [0.,1.,0.,0.], [0.,0.,1.,0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "partial-roi", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x, y in [
            (.45, .4), (.6, .4), (.6, .7), (.45, .7),
        ]],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], pose, image_width=1000, image_height=1000,
    )
    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]


def test_audit12_concave_polygon_vertices_inside_do_not_certify_whole_triangle() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    # U-shaped polygon: all triangle vertices are in the arms/base,
    # but its interior crosses the unannotated notch.
    polygon = [
        (.1,.1),(.9,.1),(.9,.9),(.7,.9),
        (.7,.3),(.3,.3),(.3,.9),(.1,.9),
    ]
    vertices = np.array([
        [.4, 1.6, 2.], [1.6, 1.6, 2.], [1.0, .4, 2.],
    ])
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": .9, "user_confirmed": True,
        "projection_matrix": [[1.,0.,0.,0.], [0.,1.,0.,0.], [0.,0.,1.,0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "concave-u", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x,y in polygon],
    }
    result = propose_photo_region_projection(
        vertices, np.array([[0,1,2]]), [roi], pose,
        image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    region = result["regions"][0]
    assert region["roi_is_convex"] is False
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]


def test_audit12_convex_roi_wholly_contains_triangle_remains_visible() -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    vertices = np.array([
        [.9, .9, 2.], [1.1, .9, 2.], [1., 1.1, 2.],
    ])
    pose = {
        "status": "READY_FOR_REVIEW", "confidence": .9, "user_confirmed": True,
        "projection_matrix": [[1.,0.,0.,0.], [0.,1.,0.,0.], [0.,0.,1.,0.]],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0., 0., 0.],
    }
    roi = {
        "annotation_id": "fully-inside", "region_type": "fixture",
        "polygon": [{"x": x, "y": y} for x,y in [
            (.4,.4),(.6,.4),(.6,.6),(.4,.6),
        ]],
    }
    result = propose_photo_region_projection(
        vertices, np.array([[0,1,2]]), [roi], pose,
        image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    region = result["regions"][0]
    assert region["visible_face_indices"] == [0]
    assert region["ambiguous_face_indices"] == []
    assert region["roi_is_convex"] is True


def test_audit12_polygon_work_preflight_refuses_expensive_roi_before_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery.photo_projection import propose_photo_region_projection
    # A valid 128-vertex convex ROI on a 100k-face scan would require
    # 51.2M centroid/vertex edge checks. Reject before materializing any
    # projected mesh or entering the expensive point-in-polygon loops.
    theta = np.linspace(0., 2. * np.pi, 128, endpoint=False)
    polygon = [
        {"x": float(.5 + .08 * np.cos(t)), "y": float(.5 + .08 * np.sin(t))}
        for t in theta
    ]
    vertices = np.array([[.8,.8,2.],[1.2,.8,2.],[1.,1.2,2.]])
    faces = np.tile(np.array([[0,1,2]], dtype=np.int64), (100_000,1))
    pose = {
        "status":"READY_FOR_REVIEW","confidence":.95,"user_confirmed":True,
        "projection_matrix":[[1.,0.,0.,0.],[0.,1.,0.,0.],[0.,0.,1.,0.]],
        "rotation_world_to_camera":np.eye(3).tolist(),
        "translation_world_to_camera_mm":[0.,0.,0.],
    }
    def must_not_project(*args: object, **kwargs: object) -> None:
        pytest.fail("Expensive vertex projection must not start above the preflight budget")
    monkeypatch.setattr(photo_projection, "_project_vertices", must_not_project)
    result = propose_photo_region_projection(
        vertices, faces, [{"annotation_id":"budget","region_type":"fixture","polygon":polygon}],
        pose, image_width=1000, image_height=1000,
    )
    assert result["status"] == "PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED"
    assert result["estimated_polygon_edge_checks"] == 51_200_000
    assert result["polygon_edge_check_limit"] == 50_000_000
    assert result["regions"] == []
    assert result["geometry_changed"] is False


def test_audit13_vertex_projection_chunking_matches_independent_camera_oracle() -> None:
    """Projection must preserve every point over the 100k-vertex chunk border."""
    from scan2cad_recovery.photo_projection import _project_vertices

    rng = np.random.default_rng(1301)
    vertices = rng.normal(size=(200_003, 3)).astype(np.float64)
    vertices[:, 2] += 10.0
    vertices[0] = [0.2, 0.3, -1.0]
    vertices[99_999] = [0.8, 0.6, 2.0]
    vertices[100_000] = [1.8, 1.6, 4.0]
    vertices[100_001] = [0.1, 0.1, -1.0]
    vertices[-1] = [4.0, 5.0, 8.0]
    projection = np.array([
        [1., 0., 0., 0.],
        [0., 1., 0., 0.],
        [0., 0., 1., 0.],
    ])
    actual = _project_vertices(
        vertices, projection, np.eye(3), np.zeros(3),
    )
    expected = np.full((len(vertices), 2), np.nan, dtype=np.float64)
    positive = vertices[:, 2] > 1e-9
    expected[positive] = vertices[positive, :2] / vertices[positive, 2:3]
    np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=1e-12, equal_nan=True)
    assert np.isnan(actual[0]).all()
    assert np.isnan(actual[100_001]).all()
    np.testing.assert_allclose(actual[99_999], [0.4, 0.3])
    np.testing.assert_allclose(actual[100_000], [0.45, 0.4])
    np.testing.assert_allclose(actual[-1], [0.5, 0.625])
