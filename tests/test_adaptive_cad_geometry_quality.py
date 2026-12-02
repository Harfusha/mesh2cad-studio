from __future__ import annotations

import math
import json

import numpy as np
import pytest
from scan2cad_recovery.adaptive.backends import cad_backends
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest, sha256_of_array
from scan2cad_recovery.cad_compiler import CadCompiler, CompilerError
from scan2cad_recovery.adaptive.workflow_service import _export_candidate_to_files

pytestmark = pytest.mark.unit


def test_thin_rotated_part_gets_local_pca_frame():
    local = np.array(
        [(x, y, z) for x in (-5.0, 5.0) for y in (-2.0, 2.0) for z in (-0.1, 0.1)]
    )
    angle = math.radians(37.0)
    rotation = np.array(
        [
            [math.cos(angle), -math.sin(angle), 0.0],
            [0.0, 0.0, 1.0],
            [-math.sin(angle), -math.cos(angle), 0.0],
        ]
    )
    origin = np.array([14.0, -8.0, 3.0])
    measured = local @ rotation.T + origin

    framed, axes, frame_origin = cad_backends._cad_point_frame(measured)

    assert np.ptp(framed, axis=0)[2] == pytest.approx(0.2)
    assert np.allclose(framed @ axes.T + frame_origin, measured)
    assert np.linalg.det(axes) == pytest.approx(1.0)


def test_nearly_collinear_points_keep_original_frame():
    points = np.column_stack((np.linspace(-5.0, 5.0, 40), np.zeros(40), np.zeros(40)))

    framed, axes, origin = cad_backends._cad_point_frame(points)

    assert np.array_equal(framed, points)
    assert np.array_equal(axes, np.eye(3))
    assert np.array_equal(origin, np.zeros(3))


def test_large_quality_scoring_sample_is_bounded_and_repeatable():
    points = np.random.default_rng(42).normal(size=(2500, 3))

    first = cad_backends._cad_quality_sample(points)
    second = cad_backends._cad_quality_sample(points)

    assert len(first) == cad_backends._CAD_FIT_POINT_LIMIT
    assert np.array_equal(first, second)


def test_cad_fit_uses_triangle_distance_for_measured_points(monkeypatch):
    import trimesh

    monkeypatch.setattr(
        trimesh.sample,
        "sample_surface",
        lambda _mesh, _count, seed=None: (
            np.array([[0.5, 0.0, 0.0]]),
            np.array([0]),
        ),
    )

    class Point:
        def __init__(self, x, y, z):
            self.x, self.y, self.z = x, y, z

    class Shape:
        def tessellate(self, _tolerance):
            return (
                [Point(0.0, 0.0, 0.0), Point(1.0, 0.0, 0.0), Point(0.0, 1.0, 0.0)],
                [(0, 1, 2)],
            )

    measured = np.array([[0.25, 0.25, 1.0]])
    rms, p95, confidence = cad_backends._score_cad_shape_fit(Shape(), measured)
    repeated = cad_backends._score_cad_shape_fit(Shape(), measured)

    expected = math.sqrt(0.5 * (1.0**2 + 1.125))
    assert rms == pytest.approx(expected)
    assert p95 == pytest.approx(math.sqrt(1.125))
    assert repeated[:2] == pytest.approx((rms, p95))
    assert 0.05 <= confidence <= 0.96


def test_rotated_candidate_ir_rebuilds_and_python_export_matches(tmp_path):
    local = np.array(
        [
            (x, y, z)
            for x in (-5.0, 5.0)
            for y in (-2.0, 2.0)
            for z in (-0.1, 0.1)
        ]
        + [
            (0.0, -2.0, -0.1),
            (0.0, -2.0, 0.1),
            (0.0, 2.0, -0.1),
            (0.0, 2.0, 0.1),
        ]
    )
    angle = math.radians(37.0)
    rotation = np.array(
        [
            [math.cos(angle), -math.sin(angle), 0.0],
            [0.0, 0.0, 1.0],
            [-math.sin(angle), -math.cos(angle), 0.0],
        ]
    )
    samples = local @ rotation.T + np.array([14.0, -8.0, 3.0])
    result = cad_backends.MultiHypothesisCadBackend().execute(
        ReconstructionRequest(
            request_id="tilted-plate",
            observations=[
                Observation(
                    id="scan",
                    asset_hash=sha256_of_array(samples),
                    source_kind="FERRET_SCAN",
                    samples=samples,
                )
            ],
            target_regions=[],
        )
    )
    candidate = next(c for c in result.candidates if c.metadata["features"] == ["box"])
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
    exported_ir = json.loads(files["model.cad.json"].read_text(encoding="utf-8"))
    compiler = CadCompiler(exported_ir)
    rebuilt = compiler.compile_geometry().val()
    assert float(candidate.geometry_ref.cut(rebuilt).Volume()) == pytest.approx(0.0, abs=1e-6)
    assert float(rebuilt.cut(candidate.geometry_ref).Volume()) == pytest.approx(0.0, abs=1e-6)

    namespace = {}
    source = files["model.py"].read_text(encoding="utf-8")
    exec(compile(source, str(files["model.py"]), "exec"), namespace)
    script_model = namespace["model"].val()
    assert script_model.Volume() == pytest.approx(candidate.geometry_ref.Volume(), abs=1e-6)


def test_transform_feature_rejects_non_rigid_matrix():
    cad_ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {},
        "features": [
            {
                "id": "box",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 2.0, "width": 2.0, "height": 2.0},
            },
            {
                "id": "bad_transform",
                "operation": "TRANSFORM",
                "target": "box",
                "parameters": {"matrix": np.diag([2.0, 1.0, 1.0, 1.0]).tolist()},
            },
        ],
        "result_feature_id": "bad_transform",
    }

    with pytest.raises(CompilerError, match="INVALID_TRANSFORM_MATRIX"):
        CadCompiler(cad_ir).compile_geometry()
