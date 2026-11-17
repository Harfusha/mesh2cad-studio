from __future__ import annotations

import pytest
import numpy as np

from scan2cad_recovery.geometry_evidence import (
    build_geometry_evidence,
    classify_geometry_family,
    select_reconstruction_strategy,
    stable_geometry_feature_id,
)
from scan2cad_recovery.planar_patches import group_coplanar_triangle_patches
from scan2cad_recovery.geometry import GeometryError, circle_feature_evidence, fit_circle_2d
pytestmark = pytest.mark.unit


def test_geometry_evidence_separates_observed_inferred_unknown_and_unassessed():
    evidence = build_geometry_evidence(
        triangle_count=42,
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[{"status": "UNKNOWN", "reason": "OPEN_BOUNDARY"}],
        primitives={"cylindrical_patches": [{
            "feature_id": "cylinder_0123456789abcdef0123",
            "status": "UNCERTAIN",
            "confidence": 0.4,
            "confidence_basis": "TEST_FIT_HEURISTIC",
            "fit_residual_mm": 0.12,
            "fit_residual_rms_mm": 0.08,
            "fit_error_ratio": 0.6,
            "fit_tolerance_mm": 0.2,
            "angular_coverage_degrees": 95.0,
            "face_count": 8,
        }]},
    )

    assert evidence["observed_regions"][0]["triangle_count"] == 42
    assert evidence["inferred_regions"] == [{
        "kind": "CYLINDRICAL_PATCH",
        "feature_id": "cylinder_0123456789abcdef0123",
        "status": "UNCERTAIN",
        "basis": "FIT_TO_OBSERVED_TRIANGLES",
        "confidence": 0.4,
        "confidence_basis": "TEST_FIT_HEURISTIC",
        "fit_residual_mm": 0.12,
        "fit_residual_rms_mm": 0.08,
        "fit_error_ratio": 0.6,
        "fit_tolerance_mm": 0.2,
        "angular_coverage_degrees": 95.0,
        "face_count": 8,
    }]
    assert evidence["unknown_regions"] == [{"status": "UNKNOWN", "reason": "OPEN_BOUNDARY"}]
    assert evidence["occluded_regions"]["status"] == "NOT_ASSESSED"
    assert evidence["completed_regions"] == []
    assert evidence["parametric_editability"] == "NOT_PARAMETRIC"


def test_point_cloud_triangles_are_inferred_not_observed():
    evidence = build_geometry_evidence(
        triangle_count=120,
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[{"status": "UNKNOWN", "reason": "OPEN_BOUNDARY"}],
        source_geometry_kind="POINT_CLOUD",
        observed_point_count=90,
        surface_reconstruction={
            "algorithm": "ball_pivoting",
            "confidence": "medium",
            "confidence_basis": "uniformity_of_observed_neighbour_spacing",
            "face_count": 120,
            "boundary_edge_count": 22,
        },
    )

    assert evidence["observed_regions"] == [{
        "kind": "SOURCE_POINT_CLOUD",
        "status": "OBSERVED",
        "point_count": 90,
    }]
    assert evidence["inferred_regions"][0] == {
        "kind": "POINT_CLOUD_SURFACE",
        "status": "REVIEW_REQUIRED",
        "basis": "ball_pivoting",
        "confidence": "medium",
        "confidence_basis": "uniformity_of_observed_neighbour_spacing",
        "face_count": 120,
        "boundary_edge_count": 22,
    }


def test_point_cloud_feature_face_support_is_marked_as_derived_surface():
    evidence = build_geometry_evidence(
        triangle_count=3,
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[{"status": "UNKNOWN", "reason": "OPEN_BOUNDARY"}],
        source_geometry_kind="POINT_CLOUD",
        observed_point_count=6,
        surface_reconstruction={"algorithm": "ball_pivoting", "face_count": 3},
        primitives={"circular_patches": [{
            "feature_id": "circle_0123456789abcdef0123",
            "status": "UNCERTAIN",
            "uncertainty_mm": 0.2,
            "fit_residual_rms_mm": 0.1,
            "support_face_indices": [2],
        }]},
    )

    feature = next(item for item in evidence["inferred_regions"] if item["kind"] == "CIRCULAR_PATCH")
    assert feature["support_face_indices"] == [2]
    assert feature["support_geometry_kind"] == "DERIVED_POINT_CLOUD_SURFACE"


def test_planar_patch_reports_residual_and_nonzero_fit_error():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0], [1.0, 1.0, 0.001],
    ])
    faces = np.asarray([[0, 1, 2], [1, 3, 2]], dtype=np.int64)

    patches = group_coplanar_triangle_patches(vertices, faces, tolerance=0.01)

    assert len(patches) == 1
    assert patches[0]["rms_deviation"] > 0.0
    assert patches[0]["max_deviation"] >= patches[0]["rms_deviation"]


@pytest.mark.parametrize(
    "route,expected_strategy,expected_classification",
    [
        ({"source_geometry_kind": "POINT_CLOUD", "face_count": 500, "boundary_edge_count": 30,
          "nonmanifold_edge_count": 0}, "POINT_CLOUD_BALL_PIVOTING", "POINT_CLOUD"),
        ({"source_geometry_kind": "MESH", "face_count": 900, "boundary_edge_count": 30,
          "nonmanifold_edge_count": 0}, "OPEN_MESH_INDEXED_EDGE_SHELL", "GENERAL_SURFACE_UNCLASSIFIED"),
        ({"source_geometry_kind": "MESH", "face_count": 25_000, "boundary_edge_count": 30,
          "nonmanifold_edge_count": 0}, "OPEN_MESH_AP242_TESSELLATED_PRESERVE", "GENERAL_SURFACE_UNCLASSIFIED"),
        ({"source_geometry_kind": "MESH", "face_count": 900, "boundary_edge_count": 0,
          "nonmanifold_edge_count": 0}, "CLOSED_MESH_BREP_CANDIDATE", "GENERAL_SHAPE_UNCLASSIFIED"),
        ({"source_geometry_kind": "MESH", "face_count": 900, "boundary_edge_count": 0,
          "nonmanifold_edge_count": 0, "primitive_patch_count": 2},
         "CLOSED_MESH_BREP_CANDIDATE", "PRIMITIVE_PATCH_CANDIDATE"),
    ],
)
def test_reconstruction_strategy_uses_input_kind_and_topology(route, expected_strategy, expected_classification):
    selected = select_reconstruction_strategy(**route)

    assert selected["strategy"] == expected_strategy
    assert selected["geometry_classification"] == expected_classification


@pytest.mark.parametrize(
    'name,route,expected_strategy,expected_classification,expected_family',
    [
        ('point-cloud-empty', {'source_geometry_kind': 'POINT_CLOUD', 'face_count': 0,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0},
         'POINT_CLOUD_BALL_PIVOTING', 'POINT_CLOUD', 'POINT_CLOUD'),
        ('point-cloud-topology-ignored', {'source_geometry_kind': 'POINT_CLOUD', 'face_count': 30_000,
         'boundary_edge_count': 300, 'nonmanifold_edge_count': 0},
         'POINT_CLOUD_BALL_PIVOTING', 'POINT_CLOUD', 'POINT_CLOUD'),
        ('point-cloud-fits-not-mesh', {'source_geometry_kind': 'POINT_CLOUD', 'face_count': 4,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 2,
         'primitive_evidence': {'planar_faces': [{'confidence': .99, 'fit_residual_mm': 0,
         'support_face_indices': [0, 1]}]}},
         'POINT_CLOUD_BALL_PIVOTING', 'POINT_CLOUD', 'POINT_CLOUD'),
        ('open-small-no-fit', {'source_geometry_kind': 'MESH', 'face_count': 19_999,
         'boundary_edge_count': 2, 'nonmanifold_edge_count': 0},
         'OPEN_MESH_INDEXED_EDGE_SHELL', 'GENERAL_SURFACE_UNCLASSIFIED',
         'GENERAL_SURFACE_UNCLASSIFIED'),
        ('open-at-threshold-no-fit', {'source_geometry_kind': 'MESH', 'face_count': 20_000,
         'boundary_edge_count': 2, 'nonmanifold_edge_count': 0},
         'OPEN_MESH_AP242_TESSELLATED_PRESERVE', 'GENERAL_SURFACE_UNCLASSIFIED',
         'GENERAL_SURFACE_UNCLASSIFIED'),
        ('open-large-no-analytic-fit', {'source_geometry_kind': 'MESH', 'face_count': 40_000,
         'boundary_edge_count': 20, 'nonmanifold_edge_count': 0, 'analytic_fit_requested': False},
         'OPEN_MESH_AP242_TESSELLATED_PRESERVE', 'GENERAL_SURFACE_UNCLASSIFIED',
         'GENERAL_SURFACE_UNCLASSIFIED'),
        ('open-small-primitive-candidate', {'source_geometry_kind': 'MESH', 'face_count': 1_000,
         'boundary_edge_count': 20, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 1},
         'OPEN_MESH_PRIMITIVE_AWARE_SURFACE', 'PRIMITIVE_PATCH_CANDIDATE',
         'GENERAL_SURFACE_UNCLASSIFIED'),
        ('open-large-supported-analytic-fit', {'source_geometry_kind': 'MESH', 'face_count': 40_000,
         'boundary_edge_count': 20, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 1,
         'analytic_fit_requested': True},
         'OPEN_MESH_PRIMITIVE_AWARE_SURFACE', 'PRIMITIVE_PATCH_CANDIDATE',
         'GENERAL_SURFACE_UNCLASSIFIED'),
        ('open-large-fit-request-without-fit', {'source_geometry_kind': 'MESH', 'face_count': 40_000,
         'boundary_edge_count': 20, 'nonmanifold_edge_count': 0, 'analytic_fit_requested': True},
         'OPEN_MESH_AP242_TESSELLATED_PRESERVE', 'GENERAL_SURFACE_UNCLASSIFIED',
         'GENERAL_SURFACE_UNCLASSIFIED'),
        ('closed-general', {'source_geometry_kind': 'MESH', 'face_count': 1_000,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0},
         'CLOSED_MESH_BREP_CANDIDATE', 'GENERAL_SHAPE_UNCLASSIFIED',
         'GENERAL_SHAPE_UNCLASSIFIED'),
        ('closed-one-primitive', {'source_geometry_kind': 'MESH', 'face_count': 1_000,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 1},
         'CLOSED_MESH_BREP_CANDIDATE', 'PRIMITIVE_PATCH_CANDIDATE',
         'GENERAL_SHAPE_UNCLASSIFIED'),
        ('closed-two-supported-fits', {'source_geometry_kind': 'MESH', 'face_count': 4,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 2,
         'primitive_evidence': {'planar_faces': [
         {'confidence': .9, 'fit_residual_mm': .01, 'support_face_indices': [0, 1]},
         {'confidence': .8, 'fit_residual_mm': .02, 'support_face_indices': [2, 3]}]}},
         'CLOSED_MESH_BREP_CANDIDATE', 'PRIMITIVE_PATCH_CANDIDATE',
         'MECHANICAL_PRIMITIVE_CANDIDATE'),
        ('closed-duplicate-support-is-one-fit', {'source_geometry_kind': 'MESH', 'face_count': 4,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 2,
         'primitive_evidence': {'planar_faces': [
         {'confidence': .9, 'fit_residual_mm': .01, 'support_face_indices': [0, 1]},
         {'confidence': .8, 'fit_residual_mm': .02, 'support_face_indices': [0, 1]}]}},
         'CLOSED_MESH_BREP_CANDIDATE', 'PRIMITIVE_PATCH_CANDIDATE',
         'GENERAL_SHAPE_UNCLASSIFIED'),
        ('closed-low-confidence-does-not-prove-mechanical', {'source_geometry_kind': 'MESH', 'face_count': 2,
         'boundary_edge_count': 0, 'nonmanifold_edge_count': 0, 'primitive_patch_count': 2,
         'primitive_evidence': {'planar_faces': [
         {'confidence': .64, 'fit_residual_mm': .01, 'support_face_indices': [0]},
         {'confidence': .61, 'fit_residual_mm': .02, 'support_face_indices': [1]}]}},
         'CLOSED_MESH_BREP_CANDIDATE', 'PRIMITIVE_PATCH_CANDIDATE',
         'GENERAL_SHAPE_UNCLASSIFIED'),
        ('nonmanifold-refused', {'source_geometry_kind': 'MESH', 'face_count': 2,
         'boundary_edge_count': 1, 'nonmanifold_edge_count': 1},
         'NONMANIFOLD_MESH', None, None),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_reconstruction_strategy_15_scenario_decision_matrix(
    name, route, expected_strategy, expected_classification, expected_family,
):
    if expected_strategy == 'NONMANIFOLD_MESH':
        with pytest.raises(ValueError, match='NONMANIFOLD_MESH'):
            select_reconstruction_strategy(**route)
        return

    selected = select_reconstruction_strategy(**route)
    assert selected['strategy'] == expected_strategy, name
    assert selected['geometry_classification'] == expected_classification, name
    assert selected['family_classification']['classification'] == expected_family, name


def test_reconstruction_strategy_refuses_nonmanifold_mesh():
    with pytest.raises(ValueError, match="NONMANIFOLD_MESH"):
        select_reconstruction_strategy(
            source_geometry_kind="MESH",
            face_count=100,
            boundary_edge_count=12,
            nonmanifold_edge_count=1,
        )


def test_family_classifier_requires_multiple_supported_primitive_fits():
    one_fit = {"planar_faces": [{
        "confidence": 0.9,
        "fit_residual_mm": 0.01,
        "support_face_indices": [0, 1],
    }]}
    two_fits = {"planar_faces": one_fit["planar_faces"] + [{
        "confidence": 0.8,
        "fit_residual_mm": 0.02,
        "support_face_indices": [2, 3],
    }]}

    assert classify_geometry_family(
        source_geometry_kind="MESH", face_count=4, boundary_edge_count=0,
        primitives=one_fit,
    )["classification"] == "GENERAL_SHAPE_UNCLASSIFIED"
    assert classify_geometry_family(
        source_geometry_kind="MESH", face_count=4, boundary_edge_count=0,
        primitives=two_fits,
    )["classification"] == "MECHANICAL_PRIMITIVE_CANDIDATE"
    selected = select_reconstruction_strategy(
        source_geometry_kind="MESH", face_count=4, boundary_edge_count=0,
        nonmanifold_edge_count=0, primitive_patch_count=2,
        primitive_evidence=two_fits,
    )
    assert selected["family_classification"]["classification"] == "MECHANICAL_PRIMITIVE_CANDIDATE"


def test_family_classifier_does_not_infer_organic_from_missing_primitive_fits():
    result = classify_geometry_family(
        source_geometry_kind="MESH", face_count=900, boundary_edge_count=0,
        primitives={},
    )

    assert result["classification"] == "GENERAL_SHAPE_UNCLASSIFIED"
    assert result["organic_classification"] == "NOT_ASSESSED"


def test_stable_geometry_feature_id_ignores_mapping_key_order():
    first = stable_geometry_feature_id("PLANE", {"distance_mm": 1.25, "area_mm2": 30.0})
    reordered = stable_geometry_feature_id("PLANE", {"area_mm2": 30.0, "distance_mm": 1.25})
    changed = stable_geometry_feature_id("PLANE", {"distance_mm": 1.26, "area_mm2": 30.0})

    assert first == reordered
    assert first != changed
    assert stable_geometry_feature_id("PLANE", {"offset": -0.0}) == stable_geometry_feature_id(
        "plane", {"offset": 0}
    )


def test_general_circle_fit_returns_residual_coverage_and_stable_id():
    angles = np.linspace(0.0, 2.0 * np.pi, 180, endpoint=False)
    points = np.column_stack((12.0 + 5.0 * np.cos(angles), -3.0 + 5.0 * np.sin(angles)))

    fit = fit_circle_2d(points)

    assert fit["center_mm"] == pytest.approx([12.0, -3.0], abs=1e-8)
    assert fit["radius_mm"] == pytest.approx(5.0, abs=1e-8)
    assert fit["fit_residual_rms_mm"] < 1e-8
    assert fit["angular_coverage_degrees"] > 350.0
    assert fit["sample_count"] == len(points)
    assert fit["feature_id"].startswith("circle_")


def test_general_circle_fit_rejects_collinear_points():
    with pytest.raises(GeometryError, match="DEGENERATE_CIRCLE"):
        fit_circle_2d(np.asarray([[0.0, 0.0], [1.0, 1.0], [2.0, 2.0]]))


def test_circle_feature_evidence_carries_fit_uncertainty_and_point_support():
    angles = np.linspace(0.0, 2.0 * np.pi, 64, endpoint=False)
    points = np.column_stack((3.0 + 2.0 * np.cos(angles), -4.0 + 2.0 * np.sin(angles)))
    feature = circle_feature_evidence(
        points, support_point_indices=list(range(len(points))), fit_tolerance_mm=0.01,
    )
    evidence = build_geometry_evidence(
        triangle_count=0,
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[],
        source_geometry_kind="POINT_CLOUD",
        observed_point_count=len(points),
        surface_reconstruction={"algorithm": "none", "face_count": 0},
        primitives={"circular_patches": [feature]},
    )

    detected = evidence["inferred_regions"][1]
    assert feature["status"] == "PROPOSED"
    assert detected["feature_id"] == feature["feature_id"]
    assert detected["support_point_indices"] == list(range(len(points)))
    assert detected["uncertainty_mm"] == pytest.approx(0.0, abs=1e-8)


@pytest.mark.parametrize("triangle_count", [-1, True, 1.5])
def test_geometry_evidence_rejects_invalid_triangle_counts(triangle_count):
    with pytest.raises(ValueError, match="INVALID_GEOMETRY_EVIDENCE_COUNTS"):
        build_geometry_evidence(
            triangle_count=triangle_count,
            surface_representation="TRIANGULATED_FALLBACK",
            unknown_regions=[],
        )


@pytest.mark.parametrize(
    "primitive_key,expected_kind",
    [
        ("circular_patches", "CIRCULAR_PATCH"),
        ("holes", "HOLE_FEATURE"),
        ("fillets", "FILLET_FEATURE"),
        ("grooves", "GROOVE_FEATURE"),
    ],
)
def test_geometry_evidence_preserves_supported_circle_and_feature_fits(primitive_key, expected_kind):
    evidence = build_geometry_evidence(
        triangle_count=8,
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[],
        primitives={primitive_key: [{
            "status": "UNCERTAIN",
            "confidence": 0.72,
            "confidence_basis": "OBSERVED_FACE_FIT",
            "fit_residual_mm": 0.03,
            "fit_tolerance_mm": 0.1,
            "uncertainty_mm": 0.04,
            "support_face_indices": [2, 4],
        }]},
    )

    assert evidence["inferred_regions"] == [{
        "kind": expected_kind,
        "status": "UNCERTAIN",
        "basis": "FIT_TO_OBSERVED_TRIANGLES",
        "confidence": 0.72,
        "confidence_basis": "OBSERVED_FACE_FIT",
        "fit_residual_mm": 0.03,
        "fit_tolerance_mm": 0.1,
        "uncertainty_mm": 0.04,
        "support_face_indices": [2, 4],
    }]


@pytest.mark.parametrize("support_face_indices", [[-1], [8], [2, 2], [True]])
def test_geometry_evidence_rejects_invalid_feature_support_faces(support_face_indices):
    with pytest.raises(ValueError, match="INVALID_PRIMITIVE_EVIDENCE"):
        build_geometry_evidence(
            triangle_count=8,
            surface_representation="TRIANGULATED_FALLBACK",
            unknown_regions=[],
            primitives={"holes": [{
                "status": "UNCERTAIN",
                "confidence": 0.72,
                "support_face_indices": support_face_indices,
            }]},
        )


@pytest.mark.parametrize("missing_field", ["support_face_indices", "fit_residual_mm", "uncertainty_mm"])
def test_geometry_evidence_rejects_unsubstantiated_extended_features(missing_field):
    feature = {
        "status": "UNCERTAIN",
        "confidence": 0.72,
        "confidence_basis": "OBSERVED_FACE_FIT",
        "fit_residual_mm": 0.03,
        "uncertainty_mm": 0.04,
        "support_face_indices": [2, 4],
    }
    del feature[missing_field]

    with pytest.raises(ValueError, match="INCOMPLETE_FEATURE_EVIDENCE"):
        build_geometry_evidence(
            triangle_count=8,
            surface_representation="TRIANGULATED_FALLBACK",
            unknown_regions=[],
            primitives={"holes": [feature]},
        )


def test_point_cloud_feature_evidence_tracks_observed_support_points():
    evidence = build_geometry_evidence(
        triangle_count=12,
        surface_representation="POINT_CLOUD_BALL_PIVOTING",
        unknown_regions=[],
        source_geometry_kind="POINT_CLOUD",
        observed_point_count=8,
        surface_reconstruction={"algorithm": "ball_pivoting", "face_count": 12},
        primitives={"holes": [{
            "status": "UNCERTAIN",
            "confidence": 0.7,
            "confidence_basis": "OBSERVED_WALL_POINT_CIRCLE_FIT",
            "fit_residual_mm": 0.02,
            "uncertainty_mm": 0.04,
            "support_point_indices": [1, 3, 6],
        }]},
    )

    assert evidence["inferred_regions"][1] == {
        "kind": "HOLE_FEATURE",
        "status": "UNCERTAIN",
        "basis": "FIT_TO_OBSERVED_TRIANGLES",
        "confidence": 0.7,
        "confidence_basis": "OBSERVED_WALL_POINT_CIRCLE_FIT",
        "fit_residual_mm": 0.02,
        "uncertainty_mm": 0.04,
        "support_point_indices": [1, 3, 6],
    }


def test_point_cloud_feature_evidence_rejects_out_of_range_support_points():
    with pytest.raises(ValueError, match="INVALID_PRIMITIVE_EVIDENCE"):
        build_geometry_evidence(
            triangle_count=12,
            surface_representation="POINT_CLOUD_BALL_PIVOTING",
            unknown_regions=[],
            source_geometry_kind="POINT_CLOUD",
            observed_point_count=8,
            surface_reconstruction={"algorithm": "ball_pivoting", "face_count": 12},
            primitives={"holes": [{
                "status": "UNCERTAIN",
                "confidence": 0.7,
                "fit_residual_mm": 0.02,
                "uncertainty_mm": 0.04,
                "support_point_indices": [8],
            }]},
        )


def test_circle_feature_evidence_preserves_fit_and_point_support():
    angles = np.linspace(0.0, 2.0 * np.pi, 64, endpoint=False)
    points = np.column_stack((12.0 + 5.0 * np.cos(angles), -3.0 + 5.0 * np.sin(angles)))
    feature = circle_feature_evidence(points, list(range(100, 164)), fit_tolerance_mm=0.01)
    evidence = build_geometry_evidence(
        triangle_count=0,
        surface_representation="POINT_CLOUD",
        unknown_regions=[],
        source_geometry_kind="POINT_CLOUD",
        observed_point_count=200,
        primitives={"circular_patches": [feature]},
        surface_reconstruction={"algorithm": "none", "face_count": 0},
    )

    assert feature["status"] == "PROPOSED"
    assert feature["center_mm"] == pytest.approx([12.0, -3.0])
    assert feature["radius_mm"] == pytest.approx(5.0)
    assert feature["feature_id"].startswith("circle_")
    assert evidence["inferred_regions"][1]["support_point_indices"] == list(range(100, 164))
    assert evidence["inferred_regions"][1]["feature_id"] == feature["feature_id"]


def test_circle_feature_evidence_accepts_mesh_face_support():
    angles = np.linspace(0.0, 2.0 * np.pi, 48, endpoint=False)
    points = np.column_stack((5.0 * np.cos(angles), 5.0 * np.sin(angles)))
    feature = circle_feature_evidence(
        points, support_face_indices=list(range(64)), fit_tolerance_mm=0.01,
    )
    feature["fit_basis"] = "SEGMENTED_CYLINDRICAL_MESH_PATCH_CROSS_SECTION"
    evidence = build_geometry_evidence(
        triangle_count=64,
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[],
        primitives={"circular_patches": [feature]},
    )

    assert evidence["inferred_regions"][0]["status"] == "PROPOSED"
    assert evidence["inferred_regions"][0]["basis"] == feature["fit_basis"]
    assert evidence["inferred_regions"][0]["support_face_indices"] == list(range(64))


def test_circle_feature_evidence_marks_inadequate_coverage_uncertain():
    angles = np.linspace(0.0, np.pi, 32)
    points = np.column_stack((4.0 * np.cos(angles), 4.0 * np.sin(angles)))
    feature = circle_feature_evidence(points, list(range(32)), fit_tolerance_mm=0.01)

    assert feature["status"] == "UNCERTAIN"
    assert feature["angular_coverage_degrees"] < 270.0


@pytest.mark.parametrize("kwargs", [
    {"fit_tolerance_mm": 0.0},
    {"fit_tolerance_mm": float("nan")},
    {"support_point_indices": [0, 1, 1]},
])
def test_circle_feature_evidence_rejects_invalid_fit_inputs(kwargs):
    points = np.asarray([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]])
    indices = kwargs.pop("support_point_indices", [0, 1, 2])
    kwargs.setdefault("fit_tolerance_mm", 0.01)
    with pytest.raises(GeometryError):
        circle_feature_evidence(points, indices, **kwargs)
