from __future__ import annotations

import copy
import json

import cadquery as cq
import numpy as np
import pytest

from scan2cad_recovery.adaptive.backends.cad_backends import parametric_box_cad_ir
from scan2cad_recovery.adaptive.contracts import (
    Candidate,
    CandidateRepresentation,
    Observation,
    ReconstructionRequest,
    Region,
    TargetProfile,
    compute_geometry_hash,
)
from scan2cad_recovery.adaptive.backends.cad_backends import MultiHypothesisCadBackend
from scan2cad_recovery.adaptive.workflow_service import _export_candidate_to_files
from scan2cad_recovery.cad_compiler import CadCompiler

pytestmark = pytest.mark.unit


def test_multi_hypothesis_box_candidate_retains_its_parameter_graph():
    points = [
        (x, y, z) for x in (-40.0, 40.0) for y in (-20.0, 20.0) for z in (-2.5, 2.5)
    ] + [
        (0.0, -20.0, 0.0),
        (0.0, 20.0, 0.0),
        (-40.0, 0.0, 0.0),
        (40.0, 0.0, 0.0),
        (0.0, 0.0, -2.5),
        (0.0, 0.0, 2.5),
    ]
    samples = np.asarray(points, dtype=np.float64)
    result = MultiHypothesisCadBackend().execute(
        ReconstructionRequest(
            request_id="box-recipe",
            observations=[
                Observation(
                    id="scan",
                    asset_hash="scan-hash",
                    source_kind="FERRET_SCAN",
                    samples=samples,
                )
            ],
            target_regions=[
                Region(
                    id="region",
                    bounds=((-40, -20, -2.5), (40, 20, 2.5)),
                    flags={"FLAT"},
                    target_family="plate",
                )
            ],
            profile=TargetProfile.BALANCED,
        )
    )
    candidate = next(
        c for c in result.candidates if c.metadata.get("features") == ["box"]
    )
    recipe = candidate.metadata["parametric_cad_ir"]
    assert recipe["parameters"]["bbox_x"] == pytest.approx(80.0)
    assert recipe["parameters"]["bbox_y"] == pytest.approx(40.0)
    assert recipe["parameters"]["bbox_z"] == pytest.approx(5.0)
    assert recipe["parameters"]["point_count"] == len(points)


def test_adaptive_box_exports_a_rebuildable_parametric_model(tmp_path):
    extents = [80.0, 40.0, 5.0]
    center = [4.0, -3.0, 12.0]
    point_count = 128
    cad_ir = parametric_box_cad_ir(extents, center, point_count)
    original = cq.Workplane("XY").box(*extents).translate(center).val()
    candidate = Candidate(
        id="adaptive-box",
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_hash=compute_geometry_hash(original),
        artifact_hash=compute_geometry_hash(original),
        geometry_ref=original,
        is_solid=True,
        confidence=0.8,
        validation_status="VALIDATED",
        export_approved=True,
        metadata={"parametric_cad_ir": cad_ir},
    )

    files, _ = _export_candidate_to_files(
        candidate,
        tmp_path,
        "cad-000000000000000000000000",
        "project-000000000000000000000000",
        "workflow-000000000000000000000000",
        {"id": "asset-000000000000000000000000", "sha256": "a" * 64},
        1.0,
        "physical-reference",
        {},
    )

    assert "model.py" in files
    assert "model.mesh.py" not in files
    model_source = files["model.py"].read_text(encoding="utf-8")
    assert "model.stl" not in model_source
    exported_ir = json.loads(files["model.cad.json"].read_text(encoding="utf-8"))
    namespace = {}
    exec(compile(model_source, str(files["model.py"]), "exec"), namespace)
    script_model = namespace["model"].val()
    rebuilt = CadCompiler(exported_ir).compile_geometry().val()
    assert rebuilt.isValid()
    assert rebuilt.Volume() == pytest.approx(original.Volume(), abs=1e-6)
    assert rebuilt.BoundingBox().xlen == pytest.approx(80.0)
    assert script_model.Volume() == pytest.approx(original.Volume(), abs=1e-6)

    edited_ir = copy.deepcopy(exported_ir)
    edited_ir["parameters"]["bbox_x"] = 90.0
    edited = CadCompiler(edited_ir).compile_geometry().val()
    assert edited.BoundingBox().xlen == pytest.approx(90.0)
    assert edited.Volume() != pytest.approx(rebuilt.Volume())


def test_multi_hole_plate_candidate_exports_editable_hole_features(
    monkeypatch, tmp_path
):
    from scan2cad_recovery import geometry

    circles = [
        {"cx": x, "cy": y, "radius": radius}
        for x, y, radius in [
            (-18.0, -8.0, 4.0),
            (18.0, -8.0, 4.05),
            (-18.0, 8.0, 4.0),
            (18.0, 8.0, 4.05),
        ]
    ]
    monkeypatch.setattr(
        geometry,
        "plate_proposal",
        lambda points: {"quality": {"hole_circles": circles}},
    )
    samples = np.asarray(
        [(x, y, z) for x in (-40.0, 40.0) for y in (-20.0, 20.0) for z in (-2.5, 2.5)]
        + [
            (-40.0, 0.0, 0.0),
            (40.0, 0.0, 0.0),
            (0.0, -20.0, 0.0),
            (0.0, 20.0, 0.0),
            (0.0, 0.0, -2.5),
            (0.0, 0.0, 2.5),
        ],
        dtype=np.float64,
    )
    result = MultiHypothesisCadBackend().execute(
        ReconstructionRequest(
            request_id="plate-holes-recipe",
            observations=[
                Observation(
                    id="scan",
                    asset_hash="scan-hash",
                    source_kind="FERRET_SCAN",
                    samples=samples,
                )
            ],
            target_regions=[
                Region(
                    id="region",
                    bounds=((-40, -20, -2.5), (40, 20, 2.5)),
                    flags={"FLAT"},
                    target_family="plate",
                )
            ],
            profile=TargetProfile.BALANCED,
        )
    )
    candidate = next(
        c for c in result.candidates if c.metadata.get("features") == ["box", "holes"]
    )

    files, _ = _export_candidate_to_files(
        candidate,
        tmp_path,
        "cad-000000000000000000000000",
        "project-000000000000000000000000",
        "workflow-000000000000000000000000",
        {"id": "asset-000000000000000000000000", "sha256": "a" * 64},
        1.0,
        "physical-reference",
        {},
    )

    assert "model.py" in files
    model_source = files["model.py"].read_text(encoding="utf-8")
    assert "model.stl" not in model_source
    ir = json.loads(files["model.cad.json"].read_text(encoding="utf-8"))
    hole_features = [f for f in ir["features"] if f["operation"] == "HOLE_PATTERN"]
    assert len(hole_features) == 4
    assert hole_features[0]["diameter"] == pytest.approx(8.0)
    rebuilt = CadCompiler(ir).compile_geometry().val()
    assert rebuilt.Volume() == pytest.approx(candidate.geometry_ref.Volume(), abs=1e-6)
    namespace = {}
    exec(compile(model_source, str(files["model.py"]), "exec"), namespace)
    assert namespace["model"].val().Volume() == pytest.approx(
        candidate.geometry_ref.Volume(), abs=1e-6
    )

    edited_ir = copy.deepcopy(ir)
    edited_ir["features"][1]["diameter"] = 9.0
    edited = CadCompiler(edited_ir).compile_geometry().val()
    assert edited.Volume() < rebuilt.Volume()


def test_cylinder_candidate_exports_rebuildable_radius_and_height(tmp_path):
    samples = np.asarray(
        [(x, y, z) for x in (-10.0, 10.0) for y in (-10.0, 10.0) for z in (-12.0, 12.0)]
        + [
            (-10.0, 0.0, 0.0),
            (10.0, 0.0, 0.0),
            (0.0, -10.0, 0.0),
            (0.0, 10.0, 0.0),
        ],
        dtype=np.float64,
    )
    result = MultiHypothesisCadBackend().execute(
        ReconstructionRequest(
            request_id="cylinder-recipe",
            observations=[
                Observation(
                    id="scan",
                    asset_hash="scan-hash",
                    source_kind="FERRET_SCAN",
                    samples=samples,
                )
            ],
            target_regions=[
                Region(
                    id="region",
                    bounds=((-10, -10, -12), (10, 10, 12)),
                    flags=set(),
                    target_family="cylinder",
                )
            ],
            profile=TargetProfile.BALANCED,
        )
    )
    candidate = next(
        (c for c in result.candidates if c.metadata.get("features") == ["cylinder"]),
        None,
    )
    assert candidate is not None, [c.metadata for c in result.candidates]
    files, _ = _export_candidate_to_files(
        candidate,
        tmp_path,
        "cad-000000000000000000000000",
        "project-000000000000000000000000",
        "workflow-000000000000000000000000",
        {"id": "asset-000000000000000000000000", "sha256": "a" * 64},
        1.0,
        "physical-reference",
        {},
    )

    assert "model.py" in files
    ir = json.loads(files["model.cad.json"].read_text(encoding="utf-8"))
    rebuilt = CadCompiler(ir).compile_geometry().val()
    assert rebuilt.Volume() == pytest.approx(candidate.geometry_ref.Volume(), abs=1e-6)

    edited_ir = copy.deepcopy(ir)
    edited_ir["parameters"]["radius"] += 1.0
    edited = CadCompiler(edited_ir).compile_geometry().val()
    assert edited.Volume() > rebuilt.Volume()


def test_blind_bore_candidate_exports_editable_hole_depth(monkeypatch, tmp_path):
    from scan2cad_recovery.adaptive.backends import cad_backends

    monkeypatch.setattr(
        cad_backends,
        "_detect_interior_hole_evidence",
        lambda *args: {
            "has_hole": True,
            "is_through": False,
            "estimated_radius": 4.0,
            "confidence": 0.9,
        },
    )
    samples = np.asarray(
        [(x, y, z) for x in (-40.0, 40.0) for y in (-20.0, 20.0) for z in (-2.5, 2.5)]
        + [
            (-40.0, 0.0, 0.0),
            (40.0, 0.0, 0.0),
            (0.0, -20.0, 0.0),
            (0.0, 20.0, 0.0),
        ],
        dtype=np.float64,
    )
    result = MultiHypothesisCadBackend().execute(
        ReconstructionRequest(
            request_id="blind-bore-recipe",
            observations=[
                Observation(
                    id="scan",
                    asset_hash="scan-hash",
                    source_kind="FERRET_SCAN",
                    samples=samples,
                )
            ],
            target_regions=[
                Region(
                    id="region",
                    bounds=((-40, -20, -2.5), (40, 20, 2.5)),
                    flags={"FLAT"},
                    target_family="plate",
                )
            ],
            profile=TargetProfile.BALANCED,
        )
    )
    candidate = next(
        c
        for c in result.candidates
        if c.metadata.get("features") == ["box", "evidence_hole"]
    )
    files, _ = _export_candidate_to_files(
        candidate,
        tmp_path,
        "cad-000000000000000000000000",
        "project-000000000000000000000000",
        "workflow-000000000000000000000000",
        {"id": "asset-000000000000000000000000", "sha256": "a" * 64},
        1.0,
        "physical-reference",
        {},
    )

    assert "model.py" in files
    ir = json.loads(files["model.cad.json"].read_text(encoding="utf-8"))
    hole = next(f for f in ir["features"] if f["operation"] == "HOLE_PATTERN")
    assert hole["depth_mode"] == "BLIND"
    assert hole["depth"] == pytest.approx(3.75)
    rebuilt = CadCompiler(ir).compile_geometry().val()
    assert rebuilt.Volume() == pytest.approx(candidate.geometry_ref.Volume(), abs=1e-6)

    edited_ir = copy.deepcopy(ir)
    edited_ir["features"][1]["depth"] = 2.5
    edited = CadCompiler(edited_ir).compile_geometry().val()
    assert edited.Volume() > rebuilt.Volume()
