"""Unit tests for feature graph extensions: pockets, grooves, hole+fillet combos, and MCP parameter confirmation (§24, S2C-051/053)."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from scan2cad_recovery import mcp_server
from scan2cad_recovery.api import create_app
from scan2cad_recovery.general_reconstruction import detect_geometric_primitives
from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

pytestmark = pytest.mark.unit


def _make_stepped_pocket_mesh():
    """Create a synthetic box mesh with a recessed pocket on the top surface."""
    # Top face: Z = 10 (plane 1), Floor of pocket: Z = 5 (plane 2)
    # Sidewalls: X = -5, X = 5, Y = -5, Y = 5 connecting Z=5 to Z=10
    # Bottom: Z = 0
    # Vertices
    v_bottom = np.array([[-15, -15, 0], [15, -15, 0], [15, 15, 0], [-15, 15, 0]], dtype=float)
    v_top_outer = np.array([[-15, -15, 10], [15, -15, 10], [15, 15, 10], [-15, 15, 10]], dtype=float)
    v_pocket_rim = np.array([[-5, -5, 10], [5, -5, 10], [5, 5, 10], [-5, 5, 10]], dtype=float)
    v_pocket_floor = np.array([[-5, -5, 5], [5, -5, 5], [5, 5, 5], [-5, 5, 5]], dtype=float)
    vertices = np.vstack((v_bottom, v_top_outer, v_pocket_rim, v_pocket_floor))

    # Faces (simple triangulation)
    # Bottom: (0, 1, 2), (0, 2, 3)
    # Pocket floor: (12, 13, 14), (12, 14, 15)
    faces = np.array([
        [0, 1, 2], [0, 2, 3], # Bottom
        [12, 13, 14], [12, 14, 15], # Pocket floor
        [4, 5, 9], [4, 9, 8], # Top border 1
        [5, 6, 10], [5, 10, 9], # Top border 2
        [6, 7, 11], [6, 11, 10], # Top border 3
        [7, 4, 8], [7, 8, 11], # Top border 4
        [8, 9, 13], [8, 13, 12], # Pocket wall 1
        [9, 10, 14], [9, 14, 13], # Pocket wall 2
        [10, 11, 15], [10, 15, 14], # Pocket wall 3
        [11, 8, 12], [11, 12, 15], # Pocket wall 4
    ], dtype=np.int64)

    return vertices, faces


def test_feature_graph_pocket_detection():
    """extract_mesh_primitive_evidence and build_scan_feature_graph detect and bind pocket features."""
    vertices, faces = _make_stepped_pocket_mesh()
    primitives = detect_geometric_primitives(vertices, faces)

    assert "pockets" in primitives
    pockets = primitives["pockets"]
    assert len(pockets) >= 1
    assert any(abs(p["depth_mm"] - 5.0) < 0.1 for p in pockets)
    pocket = next(p for p in pockets if abs(p["depth_mm"] - 5.0) < 0.1)
    assert pocket["kind"] == "POCKET"
    assert pocket["status"] == "PROPOSED"

    graph = build_scan_feature_graph(
        primitives,
        source_sha256="c" * 64,
        source_hash_basis="SOURCE_FILE_BYTES",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
    )

    pocket_nodes = [n for n in graph["nodes"] if n["geometry_kind"] == "POCKET_CANDIDATE"]
    assert len(pocket_nodes) >= 1
    assert any(abs(n["measurements"]["depth_mm"] - 5.0) < 0.1 for n in pocket_nodes)


def test_pocket_pair_detection_checks_aligned_facet_normals():
    from scan2cad_recovery.reconstruction.geometric_evidence import (
        _detect_pockets_evidence,
    )

    features = [
        {
            "feature_id": "plane_floor",
            "normal": [0, 0, 1],
            "support_face_indices": [0, 1],
            "distance_mm": 0.0,
        },
        {
            "feature_id": "plane_top",
            "normal": [0, 0, 1],
            "support_face_indices": [2, 3],
            "distance_mm": 5.0,
        },
    ]
    aligned = np.tile([0.0, 0.0, 1.0], (4, 1))
    pockets = _detect_pockets_evidence(features, aligned)
    assert len(pockets) == 1
    assert pockets[0]["depth_mm"] == 5.0
    assert pockets[0]["support_face_indices"] == [0, 1]

    opposed = aligned.copy()
    opposed[2:] *= -1
    assert _detect_pockets_evidence(features, opposed) == []


def test_pocket_pair_rust_dispatch_preserves_python_output(monkeypatch):
    from scan2cad_recovery.reconstruction import geometric_evidence

    features = [
        {
            "feature_id": "plane_floor",
            "normal": [0.0, 0.0, 1.0],
            "support_face_indices": [0],
            "distance_mm": 0.0,
        },
        {
            "feature_id": "plane_top",
            "normal": [0.0, 0.0, 1.0],
            "support_face_indices": [1],
            "distance_mm": 5.0,
        },
        *(
            {
                "feature_id": f"plane_unused_{index}",
                "normal": [1.0, 0.0, 0.0] if index < 4 else [0.0, 0.0, 1.0],
                "support_face_indices": [index + 2] if index < 4 else [],
                "distance_mm": -10.0 if index < 4 else 0.0,
            }
            for index in range(30)
        ),
    ]
    normals = np.tile([0.0, 0.0, 1.0], (6, 1))
    calls = []

    def rust_candidates(*args):
        calls.append(args)
        return [(0, 1, 5.0)]

    monkeypatch.setattr(
        geometric_evidence,
        "pocket_pair_candidates_rust",
        rust_candidates,
    )
    actual = geometric_evidence._detect_pockets_evidence(features, normals)
    assert len(calls) == 1
    assert actual == [
        {
            "feature_id": "pocket_floor",
            "kind": "POCKET",
            "status": "PROPOSED",
            "depth_mm": 5.0,
            "floor_plane_id": "plane_floor",
            "reference_plane_id": "plane_top",
            "normal": [0.0, 0.0, 1.0],
            "distance_mm": 0.0,
            "confidence": 0.9,
            "fit_residual_mm": 0.05,
            "uncertainty_mm": 0.05,
            "support_face_indices": [0],
        }
    ]
    monkeypatch.setattr(geometric_evidence, "pocket_pair_candidates_rust", lambda *args: None)
    assert geometric_evidence._detect_pockets_evidence(features, normals) == actual


def test_pocket_pair_skips_rust_for_sparse_supported_planes(monkeypatch):
    from scan2cad_recovery.reconstruction import geometric_evidence

    features = [
        {
            "feature_id": "plane_floor",
            "normal": [0.0, 0.0, 1.0],
            "support_face_indices": [0],
            "distance_mm": 0.0,
        },
        {
            "feature_id": "plane_top",
            "normal": [0.0, 0.0, 1.0],
            "support_face_indices": [1],
            "distance_mm": 5.0,
        },
        *(
            {
                "feature_id": f"plane_unused_{index}",
                "normal": [0.0, 0.0, 1.0],
                "support_face_indices": [],
                "distance_mm": 0.0,
            }
            for index in range(30)
        ),
    ]
    monkeypatch.setattr(
        geometric_evidence,
        "pocket_pair_candidates_rust",
        lambda *args: pytest.fail("sparse pocket features should use Python"),
    )

    pockets = geometric_evidence._detect_pockets_evidence(
        features, np.tile([0.0, 0.0, 1.0], (2, 1))
    )

    assert len(pockets) == 1
    assert pockets[0]["floor_plane_id"] == "plane_floor"
    assert pockets[0]["reference_plane_id"] == "plane_top"


def test_pocket_pair_native_runtime_matches_python_when_available(monkeypatch):
    from scan2cad_recovery import rust_geometry
    from scan2cad_recovery.reconstruction import geometric_evidence

    rust_geometry._RUST_LIB = None
    library = rust_geometry._get_rust_lib()
    if library is None or not hasattr(library, "s2c_rust_pocket_pair_candidates"):
        pytest.skip("Rust pocket-pair export is not present in this runtime")
    features = [
        {
            "feature_id": f"plane_{index}",
            "normal": [0.0, 0.0, 1.0] if index < 2 else [1.0, 0.0, 0.0],
            "support_face_indices": [index] if index < 6 else [],
            "distance_mm": 5.0 if index == 1 else (-10.0 if 2 <= index < 6 else 0.0),
        }
        for index in range(32)
    ]
    normals = np.tile([0.0, 0.0, 1.0], (6, 1))
    native = geometric_evidence.pocket_pair_candidates_rust
    monkeypatch.setattr(geometric_evidence, "pocket_pair_candidates_rust", lambda *args: None)
    expected = geometric_evidence._detect_pockets_evidence(features, normals)
    calls = []

    def call_native(*args):
        calls.append(args)
        return native(*args)

    monkeypatch.setattr(geometric_evidence, "pocket_pair_candidates_rust", call_native)
    actual = geometric_evidence._detect_pockets_evidence(features, normals)
    assert len(calls) == 1
    assert actual == expected


def test_feature_graph_groove_and_hole_fillet_combo():
    """build_scan_feature_graph correctly binds GROOVE_CANDIDATE and HOLE_WITH_FILLET."""
    primitives = {
        "planar_faces": [
            {"feature_id": "plane_top", "normal": [0, 0, 1], "origin": [0, 0, 10], "support_face_indices": [0, 1], "status": "OBSERVED"},
        ],
        "holes": [
            {"feature_id": "hole_center", "radius_mm": 5.0, "axis_origin_mm": [0, 0, 10], "axis_direction": [0, 0, 1], "support_face_indices": [2, 3], "status": "PROPOSED", "confidence": 0.95, "fit_residual_mm": 0.02},
        ],
        "fillets": [
            {"feature_id": "fillet_rim", "radius_mm": 2.0, "axis_origin_mm": [0, 0, 10], "axis_direction": [0, 0, 1], "support_face_indices": [4, 5], "status": "PROPOSED", "confidence": 0.9, "fit_residual_mm": 0.03},
        ],
        "grooves": [
            {"feature_id": "groove_key", "radius_mm": 1.5, "axis_origin_mm": [10, 0, 5], "axis_direction": [0, 1, 0], "support_face_indices": [6, 7], "status": "PROPOSED", "confidence": 0.85, "fit_residual_mm": 0.04},
        ],
        "hole_fillet_combos": [
            {"feature_id": "combo_hole_center_fillet_rim", "kind": "HOLE_WITH_FILLET", "status": "PROPOSED", "hole_feature_id": "hole_center", "fillet_feature_id": "fillet_rim", "hole_radius_mm": 5.0, "fillet_radius_mm": 2.0, "confidence": 0.95, "fit_residual_mm": 0.03, "uncertainty_mm": 0.05, "support_face_indices": [2, 3, 4, 5]},
        ],
        "feature_adjacency": [
            {"source": "hole_center", "target": "fillet_rim", "relation": "ADJACENT_ON_SCAN"},
        ],
    }

    graph = build_scan_feature_graph(
        primitives,
        source_sha256="d" * 64,
        source_hash_basis="SOURCE_FILE_BYTES",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
    )

    kinds = {n["geometry_kind"] for n in graph["nodes"]}
    assert "GROOVE_CANDIDATE" in kinds
    assert "HOLE_CANDIDATE" in kinds
    assert "FILLET_CANDIDATE" in kinds
    assert "HOLE_WITH_FILLET" in kinds

    combo_node = next(n for n in graph["nodes"] if n["geometry_kind"] == "HOLE_WITH_FILLET")
    assert combo_node["measurements"]["hole_radius_mm"] == 5.0
    assert combo_node["measurements"]["fillet_radius_mm"] == 2.0


def test_mcp_confirm_feature_graph_parameters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """confirm_feature_graph_parameters confirms and locks feature parameters in project store."""
    token = "K" * 48
    app = create_app(tmp_path / "workspace", token=token)
    store = app.state.project_store
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)

    from scan2cad_recovery.store import ident, utc

    with store.transaction() as c:
        pid = ident("project")
        c.execute(
            "INSERT INTO projects(id, name, revision, created_at) VALUES(?,?,?,?)",
            (pid, "Feature Graph Project", 0, utc()),
        )

    res = mcp_server.confirm_feature_graph_parameters(
        project_id=pid,
        feature_id="feat_scan_pocket_01",
        parameters={"depth_mm": 5.0, "width_mm": 20.0, "length_mm": 30.0},
        lock_parameters=True,
    )

    assert res["status"] == "CONFIRMED"
    assert res["feature_id"] == "feat_scan_pocket_01"
    assert res["locked"] is True
    assert res["parameters"]["depth_mm"] == 5.0
    assert res["revision"] == 1

    # Verify event stored in project history
    with store.connect() as c:
        events = c.execute("SELECT type, payload FROM events WHERE project_id=?", (pid,)).fetchall()
        assert any(e["type"] == "FEATURE_GRAPH_PARAMETERS_CONFIRMED" for e in events)


def test_feature_graph_freeform_surface_support():
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    primitives = {
        "freeform_surfaces": [
            {
                "feature_id": "freeform_patch_1",
                "status": "OBSERVED",
                "confidence": 0.95,
                "uncertainty_mm": 0.03,
                "support_face_indices": [0, 1, 2, 3],
            }
        ],
        "revolutions": [
            {
                "feature_id": "revolution_body_1",
                "status": "OBSERVED",
                "confidence": 0.98,
                "support_face_indices": [4, 5],
            }
        ],
    }
    graph = build_scan_feature_graph(
        primitives,
        source_sha256="b" * 64,
        source_hash_basis="SOURCE_FILE_BYTES",
        fallback_feature_id="fallback_brep_root",
        unknown_regions=[],
    )
    nodes = {node["source_feature_id"]: node for node in graph["nodes"]}
    assert "freeform_patch_1" in nodes
    assert nodes["freeform_patch_1"]["geometry_kind"] == "FREEFORM_BSPLINE"
    assert "revolution_body_1" in nodes
    assert nodes["revolution_body_1"]["geometry_kind"] == "REVOLUTION"


def test_fit_organic_freeform_solid_within_tolerance_and_fallback():
    from scan2cad_recovery.spline_fitting import fit_organic_freeform_solid
    from scan2cad_recovery.cad_compiler import CadCompiler

    # 1. Clean smooth cylinder/profile
    theta = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    x = 10.0 * np.cos(theta)
    y = 5.0 * np.sin(theta)
    z = np.linspace(0, 15.0, 5)
    X, Z = np.meshgrid(x, z)
    Y, _ = np.meshgrid(y, z)
    smooth_pts = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])

    # Fit with generous tolerance
    res_smooth = fit_organic_freeform_solid(smooth_pts, tolerance_mm=2.0)
    assert res_smooth["within_tolerance"] is True
    assert res_smooth["status"] == "PARAMETRIC_SURFACE_FITTED"
    assert res_smooth["fallback_applied"] is False

    # Compile the resulting CAD IR into a solid
    compiler = CadCompiler(res_smooth["cad_ir"])
    solid = compiler.compile_geometry()
    assert solid.val().Volume() > 0

    # 2. Tight unrealistic tolerance -> triggers fail-closed fallback B-Rep
    res_fallback = fit_organic_freeform_solid(smooth_pts, tolerance_mm=0.000001)
    assert res_fallback["within_tolerance"] is False
    assert res_fallback["status"] == "FALLBACK_BREP_TOLERANCE_EXCEEDED"
    assert res_fallback["fallback_applied"] is True

    # Compile the fallback CAD IR to verify it produces a valid watertight bounding solid
    compiler_fallback = CadCompiler(res_fallback["cad_ir"])
    solid_fallback = compiler_fallback.compile_geometry()
    assert solid_fallback.val().Volume() > 0
