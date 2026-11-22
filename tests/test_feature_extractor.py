"""Unit and integration tests for sharp crease & feature edge extraction."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor

pytestmark = [pytest.mark.unit, pytest.mark.integration]


def test_feature_extractor_cube_sharp_edges():
    # 8 vertices of a unit cube
    vertices = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [1.0, 1.0, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, 0.0, 1.0],
        [1.0, 0.0, 1.0],
        [1.0, 1.0, 1.0],
        [0.0, 1.0, 1.0],
    ])

    # 12 triangles forming the 6 faces of a closed cube (normals at 90 degrees)
    faces = np.array([
        # Bottom (z=0)
        [0, 1, 2], [0, 2, 3],
        # Top (z=1)
        [4, 6, 5], [4, 7, 6],
        # Front (y=0)
        [0, 5, 1], [0, 4, 5],
        # Back (y=1)
        [3, 2, 6], [3, 6, 7],
        # Left (x=0)
        [0, 3, 7], [0, 7, 4],
        # Right (x=1)
        [1, 5, 6], [1, 6, 2],
    ])

    extractor = FeatureEdgeExtractor(threshold_deg=35.0)
    res = extractor.extract_features(vertices, faces)

    assert res["status"] == "FEATURES_EXTRACTED"
    # A cube has 12 sharp 90-degree edges; coplanar diagonals have 0 deg dihedral angle
    assert res["crease_segments_count"] == 12
    assert len(res["crease_polylines"]) > 0
    # Closed cube has 0 boundary edges
    assert res["boundary_segments_count"] == 0


def test_feature_extractor_open_sheet_boundary():
    # Single quad (2 triangles) forming a flat sheet
    vertices = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [1.0, 1.0, 0.0],
        [0.0, 1.0, 0.0],
    ])
    faces = np.array([
        [0, 1, 2],
        [0, 2, 3],
    ])

    extractor = FeatureEdgeExtractor(threshold_deg=35.0)
    res = extractor.extract_features(vertices, faces)

    assert res["status"] == "FEATURES_EXTRACTED"
    # Coplanar triangles have 0 crease edges
    assert res["crease_segments_count"] == 0
    # 4 outer boundary edges
    assert res["boundary_segments_count"] == 4
    assert len(res["boundary_loops"]) > 0


def test_feature_extractor_handles_empty():
    extractor = FeatureEdgeExtractor()
    res = extractor.extract_features([], [])
    assert res["status"] == "EMPTY"
    assert res["crease_segments_count"] == 0


def test_feature_extractor_rdp_simplification():
    extractor = FeatureEdgeExtractor()
    # Straight collinear line with 6 points along X axis
    line = [
        [0.0, 0.0, 0.0],
        [20.0, 0.0, 0.0],
        [40.0, 0.0, 0.0],
        [60.0, 0.0, 0.0],
        [80.0, 0.0, 0.0],
        [100.0, 0.0, 0.0],
    ]
    simplified = extractor.simplify_polyline(line, tol=0.05)
    # Perfectly straight line should be simplified down to endpoints
    assert len(simplified) == 2
    assert simplified[0] == [0.0, 0.0, 0.0]
    assert simplified[-1] == [100.0, 0.0, 0.0]

    # Line with a prominent 90-degree corner
    corner = [
        [0.0, 0.0, 0.0],
        [50.0, 0.0, 0.0],
        [50.0, 50.0, 0.0],
    ]
    simplified_corner = extractor.simplify_polyline(corner, tol=0.05)
    # Corner point deviates by 35.35 mm from chord, so it MUST be preserved
    assert len(simplified_corner) == 3
