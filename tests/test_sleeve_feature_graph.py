from __future__ import annotations

import math

import pytest
import numpy as np

from scan2cad_recovery import sleeve_geometry
pytestmark = pytest.mark.unit


def test_sleeve_parameters_build_editable_dependency_ordered_feature_graph():
    build_ir = getattr(sleeve_geometry, "sleeve_cad_ir", None)
    assert callable(build_ir), "sleeve reconstruction must expose a parametric CAD IR builder"

    cad_ir = build_ir({"outer_radius": 8.0, "bore_radius": 3.0, "height": 20.0})

    features = cad_ir["features"]
    ids = [feature["id"] for feature in features]
    assert ids == ["sleeve_outer_wall", "sleeve_bore_tool", "sleeve_through_bore"]
    assert len(ids) == len(set(ids))
    assert [feature["operation"] for feature in features] == ["CYLINDER", "CYLINDER", "CUT"]
    assert features[-1]["depends_on"] == ["sleeve_outer_wall", "sleeve_bore_tool"]
    assert features[-1]["target"] == "sleeve_outer_wall"
    assert features[-1]["tool"] == "sleeve_bore_tool"
    assert features[0]["parameters"] == {"radius": 8.0, "height": 20.0, "position": [0.0, 0.0, 0.0]}
    assert features[1]["parameters"] == {"radius": 3.0, "height": 22.0, "position": [0.0, 0.0, -1.0]}
    assert cad_ir["result_feature_id"] == "sleeve_through_bore"
    assert cad_ir["units"] == "mm"


def test_measured_sleeve_proposal_includes_its_editable_feature_graph():
    angles = np.linspace(0.0, 2.0 * math.pi, 48, endpoint=False)
    points = []
    for radius in (3.0, 8.0):
        for z in np.linspace(0.5, 19.5, 12):
            points.append(np.column_stack((radius * np.cos(angles), radius * np.sin(angles), np.full_like(angles, z))))
    cap_angles = np.linspace(0.0, 2.0 * math.pi, 48, endpoint=False)
    cap_radii = np.linspace(4.0, 7.0, 6)
    for z in (0.0, 20.0):
        for radius in cap_radii:
            points.append(np.column_stack((radius * np.cos(cap_angles), radius * np.sin(cap_angles), np.full_like(cap_angles, z))))
    point_cloud = np.vstack(points)

    proposal = sleeve_geometry.sleeve_proposal(point_cloud)

    assert proposal["cad_ir"]["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert proposal["cad_ir"]["result_feature_id"] == "sleeve_through_bore"
    assert proposal["parameters"] == pytest.approx(
        {"outer_radius": 8.0, "bore_radius": 3.0, "height": 20.0}, abs=1e-8
    )


@pytest.mark.parametrize(
    "parameters",
    [
        {"outer_radius": 3.0, "bore_radius": 3.0, "height": 20.0},
        {"outer_radius": 8.0, "bore_radius": 0.0, "height": 20.0},
        {"outer_radius": 8.0, "bore_radius": 3.0, "height": float("nan")},
    ],
)
def test_sleeve_feature_graph_rejects_invalid_dimensions(parameters):
    build_ir = getattr(sleeve_geometry, "sleeve_cad_ir", None)
    assert callable(build_ir), "sleeve reconstruction must expose a parametric CAD IR builder"
    with pytest.raises(ValueError, match="INVALID_SLEEVE_CAD_PARAMETERS"):
        build_ir(parameters)


def test_sleeve_feature_graph_compiles_to_a_hollow_solid_when_cadquery_is_available():
    pytest.importorskip("cadquery")
    from scan2cad_recovery.cad_compiler import CadCompiler

    cad_ir = sleeve_geometry.sleeve_cad_ir(
        {"outer_radius": 8.0, "bore_radius": 3.0, "height": 20.0}
    )
    result = CadCompiler(cad_ir).compile_to_brep().val()

    assert result.isValid()
    assert result.Volume() == pytest.approx(math.pi * (8.0**2 - 3.0**2) * 20.0, rel=1e-6)
