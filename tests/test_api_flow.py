from __future__ import annotations
from pathlib import Path
import hashlib, json
import sqlite3
from typing import Any, Callable, NoReturn, Protocol, TypedDict, cast
import numpy as np
from numpy.typing import NDArray
import cadquery as cq
import trimesh
import pytest
from scan2cad_recovery.api import create_app
from scan2cad_recovery import api, scan_cleaning
from fastapi.testclient import TestClient
from fastapi import FastAPI
from conftest import PLY, project_and_import

pytestmark = pytest.mark.integration


class BestEffortError(ValueError):
    best_effort: dict[str, object]


class ShaftParameters(TypedDict):
    steps: list[dict[str, float]]


class ShaftCadIr(TypedDict):
    version: str
    units: str
    family: str
    parameters: ShaftParameters
    features: list[dict[str, object]]
    result_feature_id: str


class PointCloudLike(Protocol):
    def export(self, *, file_type: str) -> bytes: ...


FloatArray = NDArray[np.float64]


def _export_ply(points: FloatArray) -> bytes:
    point_cloud = cast(
        Callable[[FloatArray], PointCloudLike], trimesh.points.PointCloud
    )
    return point_cloud(points).export(file_type="ply")


@pytest.mark.parametrize(
    ("name", "vertices", "faces"),
    [("fandisk.ply", 6475, 12946), ("bunny.ply", 35947, 69451)],
)
def test_upload_ply_fixtures_preserves_source_and_metadata(
    fixture_client: tuple[TestClient, Path],
    name: str,
    vertices: int,
    faces: int,
) -> None:
    client, workspace = fixture_client
    source = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / name
    payload = source.read_bytes()
    project = client.post(
        "/api/v1/projects", json={"name": "PLY intake regression"}
    ).json()
    response = client.post(
        f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename={name}",
        content=payload,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["point_count"] == vertices
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()
    assert result["intake_metadata"]["source_vertex_count"] == vertices
    assert result["intake_metadata"]["triangle_count"] == faces
    published = (
        workspace
        / "project_files"
        / project["id"]
        / "raw"
        / f"{result['asset_id']}.ply"
    )
    assert published.read_bytes() == payload


def test_upload_uses_only_explicit_file_unit_metadata(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Metadata units"}).json()
    source = PLY.read_bytes()
    header_end = source.lower().find(b"end_header")
    assert header_end >= 0
    payload = source[:header_end] + b"comment units: mm\n" + source[header_end:]

    response = client.post(
        f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=units.ply",
        content=payload,
        headers={"Content-Type": "application/octet-stream"},
    )

    assert response.status_code == 201, response.text
    uploaded = response.json()
    assert uploaded["unit_metadata"] == {
        "unit": "mm",
        "scale_mm_per_source_unit": 1.0,
        "declaration": "comment units: mm",
        "source": "PLY header",
    }
    assert uploaded["calibrated"] is True
    preview = client.get(
        f"/api/v1/projects/{project['id']}/assets/{uploaded['asset_id']}/preview"
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["units"] == "mm"


def test_open_surface_best_effort_preview_is_registered_without_replacing_source(
    fixture_client: tuple[TestClient, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np
    import trimesh

    client, _ = fixture_client
    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(np.arange(len(mesh.faces) - 1))
    source = mesh.export(file_type="ply")
    project = client.post(
        "/api/v1/projects", json={"name": "Open surface review"}
    ).json()
    pid = project["id"]
    upload = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=open-scan.ply",
        content=source,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset = upload.json()
    calibration = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset["asset_id"],
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "independent-measurement",
            "user_confirmed": True,
        },
    )
    assert calibration.status_code == 200, calibration.text

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", False)
    monkeypatch.setattr(api, "CAD_RECONSTRUCTION_AVAILABLE", True)

    def over_budget(
        vertices: np.ndarray[Any, Any],
        faces: np.ndarray[Any, Any],
        *,
        max_faces: int,
        **kwargs: object,
    ) -> NoReturn:
        error = BestEffortError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        error.best_effort = {
            "vertices": np.asarray(vertices).copy(),
            "faces": np.asarray(faces[:4], dtype=np.int64).copy(),
            "deviation": {
                "kind": "SAMPLED_ESTIMATE",
                "max_mm": 1.0,
                "rms_mm": 0.4,
                "allowed_deviation_mm": 0.1,
                "sampling_spacing_mm": 0.2,
                "within_limit": False,
                "certified": False,
            },
        }
        raise error

    monkeypatch.setattr(scan_cleaning, "prepare_reviewed_mesh", over_budget)
    response = client.post(
        f"/api/v1/projects/{pid}/smart-gpu/reconstruct",
        json={
            "expected_revision": 2,
            "asset_id": asset["asset_id"],
            "user_confirmed": True,
        },
    )

    assert response.status_code == 201, response.text
    candidate = response.json()
    assert candidate["status"] == "CANDIDATE_REQUIRES_REVIEW"
    assert candidate["validation"]["source_geometry_preserved"] is True
    preview = candidate["review_only_candidate"]
    assert preview["status"] == "REVIEW_ONLY_CANDIDATE"
    assert preview["export_allowed"] is False
    artifact = candidate["artifacts"]["review_only_best_effort.ply"]
    downloaded = client.get(artifact["url"])
    assert downloaded.status_code == 200, downloaded.text
    assert hashlib.sha256(downloaded.content).hexdigest() == artifact["sha256"]


def test_full_http_cad_roundtrip(
    fixture_client: tuple[TestClient, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, root = fixture_client
    pid, aid = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    assert (
        c.post(
            base + "/analyze", json={"expected_revision": 1, "asset_id": aid}
        ).status_code
        == 409
    )
    cal = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "independent-measurement",
            "user_confirmed": True,
        },
    )
    assert cal.status_code == 200, cal.text
    assert (
        c.post(
            base + "/analyze", json={"expected_revision": 1, "asset_id": aid}
        ).status_code
        == 409
    )
    draft = c.post(
        base + "/analyze",
        json={"expected_revision": 2, "asset_id": aid, "family": "PLATE_FOUR_HOLES"},
    )
    assert draft.status_code == 201, draft.text
    j = draft.json()
    assert j["status"] == "REVIEW_REQUIRED" and j["revision"] == 3
    assert j["parameters"]["hole_diameter"] == pytest.approx(5, abs=1e-6)
    approval = {
        "expected_revision": 3,
        "asset_id": aid,
        "proposal_id": j["proposal_id"],
        "user_confirmed": False,
        **j["parameters"],
    }
    assert c.post(base + "/cad/build", json=approval).status_code == 409
    resp = c.post(base + "/cad/build", json={**approval, "user_confirmed": True})
    assert resp.status_code == 201, resp.text
    model = resp.json()
    assert model["validation"]["status"] == "INSUFFICIENT_DATA"
    assert model["validation"]["step_roundtrip_valid"]
    candidate_detail = c.get(f"{base}/cad/candidates/{model['candidate_id']}")
    assert candidate_detail.status_code == 200, candidate_detail.text
    assert candidate_detail.json()["source_asset_name"] == "fixture.ply"
    tuned = c.post(
        base + "/cad/autotune",
        json={
            "expected_revision": model["revision"],
            "candidate_id": model["candidate_id"],
        },
    )
    assert tuned.status_code == 200, tuned.text
    assert tuned.json()["candidate_id"] == model["candidate_id"]
    assert (
        tuned.json()["distance_kind"]
        == "EXACT_POINT_TO_TRIANGLE_UNSIGNED_ON_TESSELLATED_BREP"
    )
    assert tuned.json()["proposed_rms_mm"] <= tuned.json()["initial_rms_mm"]
    assert tuned.json()["user_confirmation_required"] is True
    assert tuned.json()["status"] == "NO_CHANGES"
    from scan2cad_recovery import mcp_server

    monkeypatch.setattr(
        mcp_server,
        "get_store",
        lambda: cast(FastAPI, c.app).state.project_store,
    )
    rest_validation = c.get(f"{base}/cad/candidates/{model['candidate_id']}/validate")
    assert rest_validation.status_code == 200, rest_validation.text
    mcp_validation = mcp_server.cad_validate(pid, model["candidate_id"])
    assert mcp_validation["candidate_id"] == model["candidate_id"]
    assert (
        mcp_validation["result_assessment"]
        == rest_validation.json()["result_assessment"]
    )
    assert (
        mcp_validation["result_assessment"]["candidate_sha256"]
        == model["artifacts"]["model.step"]["sha256"]
    )
    lineage_response = c.get(model["artifacts"]["lineage.json"]["url"])
    assert lineage_response.status_code == 200
    lineage = json.loads(lineage_response.content)
    import scan2cad_recovery.api as api_module

    assert (
        lineage["runtime_identity"]["source_sha256"]
        == api_module._API_RUNTIME_IDENTITY["source_sha256"]
    )
    for name, item in model["artifacts"].items():
        r = c.get(item["url"])
        assert r.status_code == 200
        assert hashlib.sha256(r.content).hexdigest() == item["sha256"]
    step = root / "project_files" / pid / "cad" / model["candidate_id"] / "model.step"
    assert step.exists()
    shape_result = cq.importers.importStep(str(step)).val()
    assert isinstance(shape_result, cq.Shape)
    shape = shape_result
    assert shape.isValid() and len(shape.Solids()) == 1
    assert shape.Volume() == pytest.approx(
        80 * 40 * 5 - 4 * 3.141592653589793 * (2.5**2) * 5, abs=0.001
    )
    assert c.get(base).json()["revision"] == 4
    events = c.get(base + "/events").json()
    assert [x["type"] for x in events] == [
        "PROJECT_CREATED",
        "SCAN_IMPORTED",
        "OCTREE_BUILT",
        "SCALE_CONFIRMED",
        "CAD_PROPOSAL_CREATED",
        "CAD_APPROVED_AND_BUILT",
    ]
    sse_resp = c.get(base + "/events/stream")
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    assert "event: PROJECT_CREATED" in sse_resp.text
    assert "event: CAD_APPROVED_AND_BUILT" in sse_resp.text
    parameter_proposal = c.post(
        base + f"/cad/candidates/{model['candidate_id']}/parameter-changes/propose",
        json={
            "expected_revision": 4,
            "feature_id": "holes",
            "parameter": "hole_diameter",
            "value": 5.5,
        },
    )
    assert parameter_proposal.status_code == 200, parameter_proposal.text
    proposed = parameter_proposal.json()
    preview = c.get(
        base + f"/candidate-changes/{proposed['proposal_id']}?expected_revision=5"
    )
    assert preview.status_code == 200, preview.text
    confirmed = c.post(
        base + f"/candidate-changes/{proposed['proposal_id']}/confirm",
        json={
            "candidate_id": model["candidate_id"],
            "expected_revision": 5,
            "proposal_sha256": proposed["proposal_sha256"],
            "confirmed": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    changed_candidate_id = confirmed.json()["candidate_id"]
    assert changed_candidate_id != model["candidate_id"]
    tuned_proposal = c.post(
        base + "/cad/autotune",
        json={
            "expected_revision": confirmed.json()["revision"],
            "candidate_id": changed_candidate_id,
        },
    )
    assert tuned_proposal.status_code == 200, tuned_proposal.text
    tuned_result = tuned_proposal.json()
    assert tuned_result["status"] == "PROPOSAL"
    assert tuned_result["candidate_id"] == changed_candidate_id
    assert tuned_result["autotune"]["changed_parameters"][
        "hole_diameter"
    ] == pytest.approx(5.0)
    assert (
        tuned_result["autotune"]["proposed_rms_mm"]
        < tuned_result["autotune"]["initial_rms_mm"]
    )
    tuned_preview = c.get(
        base
        + f"/candidate-changes/{tuned_result['proposal_id']}?expected_revision={tuned_result['proposal_revision']}"
    )
    assert tuned_preview.status_code == 200, tuned_preview.text
    assert tuned_preview.json()["diff"]["hole_diameter"]["after"] == pytest.approx(5.0)
    rebuilt = c.post(
        base + f"/candidate-changes/{tuned_result['proposal_id']}/confirm",
        json={
            "candidate_id": changed_candidate_id,
            "expected_revision": tuned_result["proposal_revision"],
            "proposal_sha256": tuned_result["proposal_sha256"],
            "confirmed": True,
        },
    )
    assert rebuilt.status_code == 200, rebuilt.text
    tuned_candidate_id = rebuilt.json()["candidate_id"]
    tuned_candidate = c.get(base + f"/cad/candidates/{tuned_candidate_id}")
    assert tuned_candidate.status_code == 200, tuned_candidate.text
    cad_ir_response = c.get(
        tuned_candidate.json()["artifacts"]["model.cad.json"]["url"]
    )
    assert cad_ir_response.status_code == 200
    tuned_ir = cad_ir_response.json()
    assert tuned_ir["parameters"]["hole_diameter"]["value"] == pytest.approx(5.0)
    original_ir_response = c.get(model["artifacts"]["model.cad.json"]["url"])
    assert original_ir_response.status_code == 200
    assert tuned_ir["features"] == original_ir_response.json()["features"]
    tuned_step = c.get(tuned_candidate.json()["artifacts"]["model.step"]["url"])
    assert tuned_step.status_code == 200
    tuned_step_path = root / "autotuned.step"
    tuned_step_path.write_bytes(tuned_step.content)
    tuned_shape_result = cq.importers.importStep(str(tuned_step_path)).val()
    assert isinstance(tuned_shape_result, cq.Shape)
    tuned_shape = tuned_shape_result
    assert tuned_shape.isValid() and len(tuned_shape.Solids()) == 1
    assert sum(face.geomType() == "CYLINDER" for face in tuned_shape.Faces()) == 4
    # Raw hash remains unchanged across analysis and native STEP generation.
    raw = list((root / "project_files" / pid / "raw").glob("*.ply"))[0]
    assert (
        hashlib.sha256(raw.read_bytes()).hexdigest()
        == hashlib.sha256(PLY.read_bytes()).hexdigest()
    )
    stl = root / "project_files" / pid / "cad" / model["candidate_id"] / "model.stl"
    stl.write_bytes(stl.read_bytes() + b"tampered")
    detail = c.get(f"{base}/cad/candidates/{model['candidate_id']}")
    assert detail.status_code == 409
    assert detail.json()["error"]["code"]


def test_parametric_family_build_compiles_the_confirmed_proposal_ir(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid, aid = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    assert (
        c.post(
            base + "/calibrate",
            json={
                "expected_revision": 1,
                "asset_id": aid,
                "scale_mm_per_source_unit": 1.0,
                "reference_id": "known-reference",
                "user_confirmed": True,
            },
        ).status_code
        == 200
    )
    proposal = c.post(
        base + "/analyze",
        json={
            "expected_revision": 2,
            "asset_id": aid,
            "family": "PLATE_FOUR_HOLES",
        },
    ).json()
    ir: ShaftCadIr = {
        "version": "1.0",
        "units": "mm",
        "family": "STEPPED_ROTARY_SHAFT",
        "parameters": {"steps": [{"radius": 5.0, "length": 20.0}]},
        "features": [
            {
                "id": "shaft",
                "operation": "REVOLVE",
                "parameters": {
                    "profile": [[0, 0], [5, 0], [5, 20], [0, 20]],
                    "angle_deg": 360.0,
                },
            }
        ],
        "result_feature_id": "shaft",
    }
    proposal_path = (
        root / "project_files" / pid / "proposals" / f"{proposal['proposal_id']}.json"
    )
    stored = {
        **proposal,
        "family": ir["family"],
        "cad_ir": ir,
        "parameters": {
            "step_count": 1,
            "total_length": 20.0,
            "max_diameter": 10.0,
            "steps": ir["parameters"]["steps"],
            "profile_points": [[0, 0], [5, 0], [5, 20], [0, 20]],
        },
    }
    raw = (json.dumps(stored, sort_keys=True, allow_nan=False) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    proposal_path.write_bytes(raw)
    with sqlite3.connect(root / "project.sqlite") as db:
        db.execute(
            "UPDATE proposals SET sha256=? WHERE id=?",
            (digest, proposal["proposal_id"]),
        )

    response = c.post(
        base + "/cad/build/parametric-family",
        json={
            "expected_revision": 3,
            "asset_id": aid,
            "proposal_id": proposal["proposal_id"],
            "user_confirmed": True,
            "family": ir["family"],
        },
    )
    assert response.status_code == 201, response.text
    built = response.json()
    assert built["validation"]["step_roundtrip_valid"] is True
    assert (
        c.get(base + "/cad/candidates/" + built["candidate_id"]).json()["cad_ir"] == ir
    )
    assert (
        c.post(
            base + "/cad/build/parametric-family",
            json={
                "expected_revision": 4,
                "asset_id": aid,
                "proposal_id": proposal["proposal_id"],
                "user_confirmed": True,
                "family": "SWEPT_PIPE_ELBOW",
            },
        ).status_code
        == 409
    )


def test_shaft_family_analysis_and_build_use_the_production_workers(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, _ = fixture_client
    rng = np.random.default_rng(42)
    points = []
    for radius, start, length in (
        (8.0, 0.0, 15.0),
        (14.0, 15.0, 25.0),
        (10.0, 40.0, 20.0),
    ):
        theta = rng.uniform(0, 2 * np.pi, 500)
        z = rng.uniform(start, start + length, 500)
        points.append(
            np.column_stack((radius * np.cos(theta), radius * np.sin(theta), z))
        )
    source = _export_ply(np.vstack(points))
    project = c.post("/api/v1/projects", json={"name": "Shaft worker flow"}).json()
    pid = project["id"]
    base = f"/api/v1/projects/{pid}"
    upload = c.post(
        f"{base}/upload?expected_revision=0&filename=shaft.ply",
        content=source,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    aid = upload.json()["asset_id"]
    calibration = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "known-reference",
            "user_confirmed": True,
        },
    )
    assert calibration.status_code == 200, calibration.text
    analysis = c.post(
        base + "/analyze",
        json={
            "expected_revision": 2,
            "asset_id": aid,
            "family": "STEPPED_ROTARY_SHAFT",
        },
    )
    assert analysis.status_code == 201, analysis.text
    proposal = analysis.json()
    assert len(proposal["parameters"]["steps"]) == 3
    built = c.post(
        base + "/cad/build/parametric-family",
        json={
            "expected_revision": 3,
            "asset_id": aid,
            "proposal_id": proposal["proposal_id"],
            "user_confirmed": True,
            "family": "STEPPED_ROTARY_SHAFT",
        },
    )
    assert built.status_code == 201, built.text
    assert built.json()["validation"]["step_roundtrip_valid"] is True
    candidate_id = built.json()["candidate_id"]
    dxf = c.get(f"{base}/cad/candidates/{candidate_id}/dxf")
    assert dxf.status_code == 200, dxf.text
    assert b"STEPPED SHAFT" in dxf.content


@pytest.mark.parametrize(
    ("family", "factory_module", "factory_name", "factory_options"),
    [
        (
            "CIRCULAR_FLANGE_BOLT_CIRCLE",
            "test_flange_geometry",
            "_generate_synthetic_flange_points",
            {
                "outer_diam": 100.0,
                "flange_th": 12.0,
                "bore_diam": 30.0,
                "pcd": 65.0,
                "hole_count": 4,
                "hole_diam": 8.0,
            },
        ),
        (
            "SWEPT_PIPE_ELBOW",
            "test_pipe_geometry",
            "_generate_synthetic_elbow_points",
            {"r_bend": 50.0, "outer_diam": 25.0, "wall_th": 3.0, "angle_deg": 90.0},
        ),
    ],
)
def test_flange_and_elbow_families_build_through_http_workers(
    fixture_client: tuple[TestClient, Path],
    family: str,
    factory_module: str,
    factory_name: str,
    factory_options: dict[str, int | float],
) -> None:
    client, _ = fixture_client
    import importlib

    point_factory = getattr(importlib.import_module(factory_module), factory_name)
    source = _export_ply(np.asarray(point_factory(**factory_options)))
    project = client.post(
        "/api/v1/projects", json={"name": f"{family} worker flow"}
    ).json()
    base = f"/api/v1/projects/{project['id']}"
    upload = client.post(
        f"{base}/upload?expected_revision=0&filename=part.ply",
        content=source,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["asset_id"]
    calibration = client.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "known-reference",
            "user_confirmed": True,
        },
    )
    assert calibration.status_code == 200, calibration.text
    analysis = client.post(
        base + "/analyze",
        json={"expected_revision": 2, "asset_id": asset_id, "family": family},
    )
    assert analysis.status_code == 201, analysis.text
    proposal = analysis.json()
    assert proposal["family"] == family
    assert proposal["status"] == "REVIEW_REQUIRED"
    built = client.post(
        base + "/cad/build/parametric-family",
        json={
            "expected_revision": 3,
            "asset_id": asset_id,
            "proposal_id": proposal["proposal_id"],
            "user_confirmed": True,
            "family": family,
        },
    )
    assert built.status_code == 201, built.text
    candidate = client.get(f"{base}/cad/candidates/{built.json()['candidate_id']}")
    assert candidate.status_code == 200, candidate.text
    assert candidate.json()["cad_ir"]["family"] == family


def test_unconfirmed_calibration_and_stale_revision(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid, aid = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    body = {
        "expected_revision": 1,
        "asset_id": aid,
        "scale_mm_per_source_unit": 1.0,
        "reference_id": "physical-reference",
        "user_confirmed": False,
    }
    assert c.post(base + "/calibrate", json=body).status_code == 409
    assert (
        c.post(base + "/calibrate", json={**body, "user_confirmed": True}).status_code
        == 200
    )
    assert (
        c.post(base + "/calibrate", json={**body, "user_confirmed": True}).status_code
        == 409
    )
    assert (
        c.post(
            base + "/calibrate",
            json={**body, "user_confirmed": True, "expected_revision": 2},
        ).status_code
        == 409
    )
    assert c.get(base).json()["revision"] == 2


@pytest.mark.parametrize("route", ["calibrate", "calibrate/references"])
def test_calibration_rejects_non_scan_asset(
    fixture_client: tuple[TestClient, Path], route: str
) -> None:
    c, _ = fixture_client
    pid, aid = project_and_import(c)
    with cast(FastAPI, c.app).state.project_store.transaction() as connection:
        connection.execute("UPDATE assets SET kind='cad_export' WHERE id=?", (aid,))

    request: dict[str, object] = {
        "expected_revision": 1,
        "asset_id": aid,
        "reference_id": "physical-reference",
        "user_confirmed": True,
    }
    if route == "calibrate":
        request["scale_mm_per_source_unit"] = 1.0
    else:
        request["references"] = [
            {
                "reference_id": f"measurement-{distance}",
                "scan_distance": distance,
                "physical_distance_mm": distance,
                "sigma_mm": 0.1,
            }
            for distance in (10, 20, 30)
        ]
    base = f"/api/v1/projects/{pid}"
    response = c.post(f"{base}/{route}", json=request)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "CALIBRATION_SOURCE_NOT_SCAN"
    assert c.get(base).json()["revision"] == 1
    assert c.get(f"{base}/calibration/{aid}").status_code == 404


def test_shared_scale_is_atomic_explicit_and_keeps_source_provenance(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid, source_id = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    uploaded = c.post(
        f"{base}/upload?expected_revision=1&filename=second.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201, uploaded.text
    target_id = uploaded.json()["asset_id"]
    uploaded2 = c.post(
        f"{base}/upload?expected_revision=2&filename=third.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded2.status_code == 201, uploaded2.text
    target2_id = uploaded2.json()["asset_id"]
    uploaded3 = c.post(
        f"{base}/upload?expected_revision=3&filename=measured.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded3.status_code == 201, uploaded3.text
    already_calibrated_id = uploaded3.json()["asset_id"]
    source_calibration = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 4,
            "asset_id": source_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "measured-ferret-reference",
            "user_confirmed": True,
        },
    )
    assert source_calibration.status_code == 200, source_calibration.text
    direct_calibration = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 5,
            "asset_id": already_calibrated_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "independent-measurement",
            "user_confirmed": True,
        },
    )
    assert direct_calibration.status_code == 200, direct_calibration.text
    shared = {
        "expected_revision": 6,
        "source_asset_id": source_id,
        "target_asset_ids": [target_id, target2_id],
        "user_confirmed": True,
        "confirmation_method": "USER_CONFIRMED_SAME_SCALE_AS",
    }
    partial = c.post(
        base + "/calibrate/shared",
        json={**shared, "target_asset_ids": [target_id, already_calibrated_id]},
    )
    assert partial.status_code == 409, partial.text
    unconfirmed = c.post(
        base + "/calibrate/shared", json={**shared, "user_confirmed": False}
    )
    assert unconfirmed.status_code == 409, unconfirmed.text
    missing_source = c.post(
        base + "/calibrate/shared", json={**shared, "source_asset_id": "missing-scan"}
    )
    assert missing_source.status_code == 409, missing_source.text
    duplicate_targets = c.post(
        base + "/calibrate/shared",
        json={**shared, "target_asset_ids": [target_id, target_id]},
    )
    assert duplicate_targets.status_code == 422, duplicate_targets.text
    assert c.get(base).json()["revision"] == 6
    before = {item["asset_id"]: item for item in c.get(base + "/assets").json()}
    assert before[target_id]["calibrated"] is False

    confirmed = c.post(base + "/calibrate/shared", json=shared)
    assert confirmed.status_code == 200, confirmed.text
    assets = {item["asset_id"]: item for item in c.get(base + "/assets").json()}
    assert assets[source_id]["scale_mm_per_source_unit"] == 1.0
    assert assets[target_id]["scale_mm_per_source_unit"] == 1.0
    assert assets[target2_id]["scale_mm_per_source_unit"] == 1.0
    assert (
        assets[already_calibrated_id]["scale_reference_id"] == "independent-measurement"
    )

    from scan2cad_recovery.store import Store

    with Store(root).connect() as connection:
        rows = {
            row["asset_id"]: json.loads(row["evidence_json"])
            for row in connection.execute(
                "SELECT asset_id,evidence_json FROM calibrations WHERE project_id=?",
                (pid,),
            )
        }
    assert rows[source_id]["method"] == "USER_DIRECT_SCALE"
    assert rows[target_id]["method"] == "USER_CONFIRMED_SAME_SCALE_AS"
    assert rows[target2_id]["method"] == "USER_CONFIRMED_SAME_SCALE_AS"
    assert rows[target_id]["same_scale_as_asset_id"] == source_id
    assert rows[target2_id]["same_scale_as_asset_id"] == source_id
    assert rows[already_calibrated_id]["method"] == "USER_DIRECT_SCALE"


def test_approximate_reference_cannot_be_saved_as_calibration(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid, aid = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    response = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "user-stated-approximate-overall-dimensions-138x58x11-mm",
            "user_confirmed": True,
        },
    )
    assert response.status_code == 409
    assert (
        response.json()["error"]["code"] == "APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION"
    )
    assert c.get(base).json()["revision"] == 1
    accepted = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "průměr změřený posuvným měřítkem 8 mm",
            "user_confirmed": True,
        },
    )
    assert accepted.status_code == 200


def test_reopen_persistent_project(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    with TestClient(
        create_app(root, token="M" * 48),
        base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer " + "M" * 48},
    ) as client:
        pid, _ = project_and_import(client)
    app = create_app(root, token="N" * 48)
    with TestClient(
        app,
        base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer " + "N" * 48},
    ) as reopened:
        assert reopened.get("/api/v1/projects/" + pid).json()["revision"] == 1
        assert reopened.get("/api/v1/projects").json()[0]["id"] == pid


def test_token_origin_and_filename_guards(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    assert c.get("/api/v1/projects", headers={"Authorization": ""}).status_code == 401
    assert (
        c.get(
            "/api/v1/projects", headers={"Origin": "https://remote.attacker.test"}
        ).status_code
        == 403
    )
    p = c.post("/api/v1/projects", json={"name": "secure"}).json()
    pid = p["id"]
    for filename in ("../hack.ply", "..%2Fhack.ply", "bad.exe"):
        r = c.post(
            f"/api/v1/projects/{pid}/upload",
            params={"expected_revision": 0, "filename": filename},
            content=PLY.read_bytes(),
        )
        assert r.status_code == 422
    assert c.get("/health").status_code == 200
    assert c.get("/studio/").status_code == 200
    assert c.get("/api/v1/projects/" + pid).json()["revision"] == 0


def test_rejects_tampered_scan_and_artifact(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid, aid = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    path = list((root / "project_files" / pid / "raw").glob("*.ply"))[0]
    path.write_bytes(path.read_bytes() + b"altered")
    cal = c.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "measured-ref",
            "user_confirmed": True,
        },
    )
    assert cal.status_code == 200
    proposal = c.post(base + "/analyze", json={"expected_revision": 2, "asset_id": aid})
    assert proposal.status_code == 409
    assert c.get(base).json()["revision"] == 2


def test_import_rejects_malformed_and_nonfinite_point_cloud(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    p = c.post("/api/v1/projects", json={"name": "input guard"}).json()
    base = f"/api/v1/projects/{p['id']}"
    for raw in (
        b"garbage",
        b"ply\nformat binary_little_endian 1.0\nend_header\n",
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\nnan 1 2\n1 2 3\n4 5 6\n",
    ):
        r = c.post(base + "/upload?expected_revision=0&filename=bad.ply", content=raw)
        assert r.status_code == 422, r.text
    assert c.get(base).json()["revision"] == 0


def test_upload_rejects_mismatched_mime_compression_and_stream_over_limit(
    fixture_client: tuple[TestClient, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, root = fixture_client
    pid = c.post("/api/v1/projects", json={"name": "upload guard"}).json()["id"]
    base = f"/api/v1/projects/{pid}"
    mismatched = c.post(
        base + "/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "image/jpeg"},
    )
    assert mismatched.status_code == 415
    assert mismatched.json()["detail"]["code"] == "MIME_EXTENSION_MISMATCH"

    archived = c.post(
        base + "/upload?expected_revision=0&filename=scan.ply",
        content=bytes.fromhex("504b03047a6970"),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert archived.status_code == 422
    assert archived.json()["detail"]["code"] == "COMPRESSED_OR_ARCHIVE_INPUT"

    from scan2cad_recovery.routes import scans as scan_routes

    monkeypatch.setattr(scan_routes, "MAX_BYTES", 4)
    oversized = c.post(
        base + "/upload?expected_revision=0&filename=scan.ply",
        content=b"12345",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert oversized.status_code == 413
    assert oversized.json()["detail"]["code"] == "FILE_SIZE_LIMIT"
    assert c.get(base).json()["revision"] == 0


def test_uploaded_ply_must_not_hide_trailing_payload(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid = c.post("/api/v1/projects", json={"name": "No hidden payload"}).json()["id"]
    disguised = PLY.read_bytes() + b"\n\nextra non-vertex source data\n"
    result = c.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=bad.ply",
        content=disguised,
    )
    assert result.status_code == 422
    assert result.json()["error"]["code"] == "UNEXPECTED_TRAILING_DATA"
    assert c.get("/api/v1/projects/" + pid).json()["revision"] == 0


def test_download_requires_exact_stored_artifact_sha(
    fixture_client: tuple[TestClient, Path],
) -> None:
    c, root = fixture_client
    pid, aid = project_and_import(c)
    base = f"/api/v1/projects/{pid}"
    c.post(
        base + "/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "known-ref",
            "user_confirmed": True,
        },
    )
    j = c.post(
        base + "/analyze",
        json={"expected_revision": 2, "asset_id": aid, "family": "PLATE_FOUR_HOLES"},
    ).json()
    built = c.post(
        base + "/cad/build",
        json={
            "expected_revision": 3,
            "asset_id": aid,
            "proposal_id": j["proposal_id"],
            "user_confirmed": True,
            **j["parameters"],
        },
    ).json()
    target = root / "project_files" / pid / "cad" / built["candidate_id"] / "model.step"
    target.write_bytes(target.read_bytes() + b"corrupt")
    response = c.get(built["artifacts"]["model.step"]["url"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "REFERENCED_FILE_HASH_MISMATCH"


def test_tessellated_open_surface_candidate_can_be_reopened(
    fixture_client: tuple[TestClient, Path],
) -> None:
    from scan2cad_recovery.store import Store, ident, utc

    client, root = fixture_client
    project = client.post(
        "/api/v1/projects", json={"name": "Open surface candidate"}
    ).json()
    project_id = project["id"]
    candidate_id = "cad-" + "a" * 24
    family = "GENERAL_ARBITRARY_TESSELLATED_SURFACE"
    documents = {
        "model.cad.json": {"family": family, "schema_version": 1},
        "validation.json": {
            "status": "OPEN_SURFACE",
            "validation_kind": "TESSELLATED_EXCHANGE_FORMAT",
            "surface_representation": "TESSELLATED_AP242",
            "step_roundtrip_valid": True,
        },
        "lineage.json": {
            "candidate_id": candidate_id,
            "family": family,
            "status": "CANDIDATE_REQUIRES_REVIEW",
            "schema_version": 1,
            "engine": "VERIFIED_SOURCE_OPEN_SURFACE",
        },
    }
    artifacts = {
        "model.step": b"ISO-10303-21; open surface fixture",
        "model.stl": b"stored triangle mesh fixture",
        "model.py": b"# tessellated open surface candidate\n",
        **{
            name: (json.dumps(document, sort_keys=True) + "\n").encode()
            for name, document in documents.items()
        },
    }
    store = Store(root)
    with store.transaction() as connection:
        for name, raw in artifacts.items():
            relative_path = f"cad/{candidate_id}/{name}"
            digest = store.publish(project_id, relative_path, raw)
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    ident("artifact"),
                    project_id,
                    candidate_id,
                    name,
                    relative_path,
                    digest,
                    utc(),
                ),
            )

    response = client.get(
        f"/api/v1/projects/{project_id}/cad/candidates/{candidate_id}"
    )
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == project["revision"]
    assert response.json()["lineage"]["family"] == family
    assert (
        response.json()["validation"]["surface_representation"] == "TESSELLATED_AP242"
    )


def test_studio_uses_http_only_browser_session(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    token = "B" * 48
    app = create_app(root, token=token)
    with TestClient(app, base_url="http://127.0.0.1:8765") as browser:
        page = browser.get("/studio/")
        assert page.status_code == 200
        assert b'id="token"' not in page.content
        app_script = browser.get("/studio/dist/app.js")
        assert app_script.status_code == 200
        assert "no-store" in app_script.headers.get("cache-control", "")
        cookie = page.cookies.get("scan2cad_session")
        assert cookie == token
        set_cookie = page.headers["set-cookie"].lower()
        assert (
            "httponly" in set_cookie
            and "samesite=strict" in set_cookie
            and "path=/api/v1" in set_cookie
        )
        assert browser.get("/api/v1/projects").status_code == 200
        assert (
            browser.get(
                "/api/v1/projects", headers={"Origin": "http://evil.example"}
            ).status_code
            == 403
        )
    with TestClient(app, base_url="http://127.0.0.1:8765") as anonymous:
        assert anonymous.get("/api/v1/projects").status_code == 401


def test_shared_scale_rejects_file_declared_source_without_user_confirmation(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, root = fixture_client
    project_id, source_asset_id = project_and_import(client)
    base = f"/api/v1/projects/{project_id}"
    target_response = client.post(
        f"{base}/upload?expected_revision=1&filename=target.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert target_response.status_code == 201, target_response.text
    target_asset_id = target_response.json()["asset_id"]

    from scan2cad_recovery.store import Store, utc

    with Store(root).transaction() as connection:
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) "
            "VALUES(?,?,?,?,?,?)",
            (
                source_asset_id,
                project_id,
                1.0,
                "PLY header: comment units: mm",
                utc(),
                json.dumps(
                    {
                        "status": "FILE_METADATA",
                        "method": "EXPLICIT_HEADER_UNITS",
                        "scale_mm_per_source_unit": 1.0,
                    },
                    sort_keys=True,
                ),
            ),
        )

    response = client.post(
        f"{base}/calibrate/shared",
        json={
            "expected_revision": 2,
            "source_asset_id": source_asset_id,
            "target_asset_ids": [target_asset_id],
            "user_confirmed": True,
            "confirmation_method": "USER_CONFIRMED_SAME_SCALE_AS",
        },
    )
    assert response.status_code == 409, response.text
    assert "SHARED_SCALE_SOURCE_NOT_CONFIRMED_SCAN" in response.text
    assets = {item["asset_id"]: item for item in client.get(base + "/assets").json()}
    assert assets[source_asset_id]["calibrated"] is True
    assert assets[target_asset_id]["calibrated"] is False
    assert client.get(base).json()["revision"] == 2
