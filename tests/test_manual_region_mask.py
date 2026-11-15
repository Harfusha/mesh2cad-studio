import numpy as np
import ast
from pathlib import Path

from scan2cad_recovery.scan_cleaning import apply_fixture_mesh_review, propose_manual_region_mask
import pytest
pytestmark = pytest.mark.integration


def _triangle(center_x):
    return np.asarray([
        [center_x - 0.05, -0.05, 0.0],
        [center_x + 0.05, -0.05, 0.0],
        [center_x, 0.05, 0.0],
    ])


def test_manual_region_mask_marks_only_fully_covered_faces_and_keeps_unknown_boundary():
    triangles = np.asarray([_triangle(0.0), _triangle(0.25), _triangle(1.0)])

    result = propose_manual_region_mask(
        triangles,
        remove_strokes=[{"center": [0.0, 0.0, 0.0], "radius": 0.2}],
        keep_strokes=[{"center": [1.0, 0.0, 0.0], "radius": 0.2}],
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["removed_faces"].tolist() == [0]
    assert result["protected_faces"].tolist() == [2]
    assert result["uncertain_faces"].tolist() == [1]
    assert result["candidate_created"] is False
    assert result["source_unchanged"] is True
    assert result["selection_basis"] == "USER_MARKED_SURFACE_BRUSHES"
    assert result["fixture_identity_confirmed"] is False


def test_manual_region_mask_stops_when_remove_and_keep_brushes_conflict():
    triangles = np.asarray([_triangle(0.0)])

    result = propose_manual_region_mask(
        triangles,
        remove_strokes=[{"center": [0.0, 0.0, 0.0], "radius": 0.2}],
        keep_strokes=[{"center": [0.0, 0.0, 0.0], "radius": 0.2}],
    )

    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["reason"] == "CONFLICTING_USER_SELECTION"
    assert result["removed_faces"].size == 0
    assert result["candidate_created"] is False


def test_manual_region_mask_stops_when_remove_seed_has_no_mesh_support():
    triangles = np.asarray([_triangle(0.0)])

    result = propose_manual_region_mask(
        triangles,
        remove_strokes=[{"center": [10.0, 0.0, 0.0], "radius": 0.05}],
        keep_strokes=[],
    )

    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["reason"] == "NO_SURFACE_SUPPORT"
    assert result["removed_faces"].size == 0


def test_manual_region_mask_builds_a_nonmutating_open_mesh_preview():
    triangles = np.asarray([_triangle(0.0), _triangle(0.25), _triangle(1.0)])
    vertices = triangles.reshape(-1, 3).copy()
    faces = np.arange(len(vertices), dtype=np.int64).reshape(-1, 3)
    source_vertices, source_faces = vertices.copy(), faces.copy()
    proposal = propose_manual_region_mask(
        triangles,
        remove_strokes=[{"center": [0.0, 0.0, 0.0], "radius": 0.2}],
        keep_strokes=[{"center": [1.0, 0.0, 0.0], "radius": 0.2}],
    )
    reviewable = {**proposal, "proposed_faces": proposal["removed_faces"]}

    derived = apply_fixture_mesh_review(
        vertices, faces, reviewable, selected_faces=proposal["removed_faces"]
    )

    assert len(derived["faces"]) == 2
    assert derived["removed_face_indices"].tolist() == [0]
    assert derived["nonmanifold_edge_count"] == 0
    assert derived["boundary_edge_count"] > 0
    assert np.array_equal(vertices, source_vertices)
    assert np.array_equal(faces, source_faces)


def test_manual_region_flow_is_exposed_through_api_and_mcp_resume():
    root = Path(__file__).resolve().parents[1]
    mcp_tree = ast.parse((root / "scan2cad_recovery/mcp_server.py").read_text(encoding="utf-8"))
    api_tree = ast.parse((root / "scan2cad_recovery/api.py").read_text(encoding="utf-8"))
    functions = [node for node in ast.walk(mcp_tree) if isinstance(node, ast.FunctionDef)]
    by_name = {node.name: node for node in functions}
    tool_names = {
        node.name for node in functions
        if any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
               and isinstance(d.func.value, ast.Name) and d.func.value.id == "mcp"
               and d.func.attr == "tool" for d in node.decorator_list)
    }
    assert "manual_fixture_region_propose" in tool_names
    assert {"remove_strokes", "keep_strokes"} <= {
        arg.arg for arg in by_name["scan_cleaning_resume"].args.args
    }
    route_paths = {
        decorator.args[0].value
        for node in ast.walk(api_tree) if isinstance(node, ast.FunctionDef)
        for decorator in node.decorator_list
        if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
        and decorator.func.attr == "post" and decorator.args
        and isinstance(decorator.args[0], ast.Constant) and isinstance(decorator.args[0].value, str)
    }
    assert "/api/v1/projects/{pid}/scan-cleaning/manual-region/propose" in route_paths
    assert "MANUAL_FIXTURE_REGION" in ast.unparse(by_name["_scan_cleaning_confirm_impl"])
