from __future__ import annotations

import numpy as np
import pytest
import trimesh

pytestmark = pytest.mark.unit


def _plate_ir(length: float = 80.0) -> dict:
    return {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "family": "PLATE_FOUR_HOLES",
        "parameters": {
            key: {"value": value, "source": "USER_CONFIRMED", "locked": True}
            for key, value in {
                "length": length,
                "width": 40.0,
                "thickness": 5.0,
                "hole_diameter": 6.0,
                "pitch_x": 50.0,
                "pitch_y": 20.0,
            }.items()
        },
        "features": [
            {
                "id": "base",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {
                    "length": "length",
                    "width": "width",
                    "height": "thickness",
                },
            },
            {
                "id": "holes",
                "operation": "HOLE_PATTERN",
                "depends_on": ["base"],
                "target": "base",
                "parameters": {
                    "diameter": "hole_diameter",
                    "pitch_x": "pitch_x",
                    "pitch_y": "pitch_y",
                },
                "depth_mode": "THROUGH",
            },
        ],
        "result_feature_id": "holes",
    }


def _surface_points(cad_ir: dict) -> np.ndarray:
    from scan2cad_recovery.cad_compiler import CadCompiler

    shape = CadCompiler(cad_ir).compile_geometry().val()
    vertices, faces = shape.tessellate(0.1, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[p.x, p.y, p.z] for p in vertices]),
        faces=np.asarray(faces),
        process=False,
    )
    return mesh.sample(512, seed=7)


def test_autotune_changes_parameters_against_candidate_surface_and_preserves_graph():
    from scan2cad_recovery.autotune import autotune_candidate

    source = _plate_ir()
    points = _surface_points(_plate_ir(length=81.0))
    result = autotune_candidate(source, points, grid_step_mm=0.5)

    assert result["parameters"]["length"] == pytest.approx(81.0)
    assert result["proposed_rms_mm"] < result["initial_rms_mm"]
    assert result["feature_graph_sha256"]
    assert result["parameters"]["hole_diameter"] == pytest.approx(6.0)


def test_autotune_keeps_hard_dimension_and_rejects_unsupported_family():
    from scan2cad_recovery.autotune import autotune_candidate

    source = _plate_ir()
    points = _surface_points(_plate_ir(length=81.0))
    result = autotune_candidate(
        source,
        points,
        grid_step_mm=0.5,
        constraints=[
            {"type": "HARD", "target": "length", "operator": "==", "value": 80.0}
        ],
    )
    assert result["parameters"]["length"] == pytest.approx(80.0)

    unsupported = _plate_ir()
    unsupported["family"] = "GENERAL_ARBITRARY"
    with pytest.raises(ValueError, match="AUTOTUNE_FAMILY_UNSUPPORTED"):
        autotune_candidate(unsupported, points)


def test_autotune_rejects_a_different_feature_graph():
    from scan2cad_recovery.autotune import autotune_candidate

    source = _plate_ir()
    source["features"][1]["parameters"]["diameter"] = "other"
    with pytest.raises(ValueError, match="AUTOTUNE_FEATURE_GRAPH_UNSUPPORTED"):
        autotune_candidate(source, np.zeros((32, 3)))
