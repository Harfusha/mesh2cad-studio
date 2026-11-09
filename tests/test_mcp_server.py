"""Unit tests for Scan2CAD Studio MCP Server (§33.2)."""
from __future__ import annotations
from pathlib import Path
import json
import pytest
from conftest import ROOT, PLY
from scan2cad_recovery.store import Store, ident
import scan2cad_recovery.mcp_server as ms


def test_mcp_server_explains_scan_first_agent_workflow():
    instructions = ms.mcp.instructions.lower()
    assert "scan_to_cad" in instructions
    assert "scan_boundary_preview" in instructions
    assert "this invocation approves a reviewable draft" in instructions
    assert "ask separately only for missing physical scale" in instructions
    assert "project_list" in instructions
    assert "project_get_context" in instructions
    assert "project_read_reference_photo" in instructions
    assert "never infer physical scale" in instructions
    assert "do not analyze photos automatically" in instructions
    assert "cad_repair_propose" in instructions
    assert "cad_rebuild" in instructions
    assert "preserve earlier candidates" in instructions
    assert "cad_validate" in instructions
    assert "exact step artifact paths" in instructions


def test_mcp_server_primes_trimesh_on_startup_thread(monkeypatch):
    import builtins
    import threading

    importing_threads = []
    original_import = builtins.__import__

    def tracked_import(name, *args, **kwargs):
        if name == "trimesh":
            importing_threads.append(threading.get_ident())
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", tracked_import)
    ms._prime_scan_runtime()

    assert importing_threads == [threading.get_ident()]


def test_scan_to_cad_imports_and_asks_only_for_unknown_scale(tmp_path):
    ms._data_dir = tmp_path / "scan-to-cad"
    ms._store_instance = Store(ms._data_dir)
    result = ms.scan_to_cad(input_path=str(PLY), confirm_reconstruction=True)
    assert result["status"] == "NEEDS_USER_INPUT"
    assert result["question"] == "Kolik milimetrů odpovídá jedné jednotce skenu a podle jaké fyzické reference?"
    assert result["project_id"] and result["asset_id"]
    assert result["revision"] == 1
    assert result["bounds_source_units"]


def test_scan_to_cad_point_cloud_stops_without_fabricating_solid(tmp_path):
    import trimesh
    ms._data_dir = tmp_path / 'scan-to-cad-points'
    ms._store_instance = Store(ms._data_dir)
    path = tmp_path / 'points.ply'
    trimesh.points.PointCloud(trimesh.creation.icosphere(subdivisions=2).vertices).export(path)
    result = ms.scan_to_cad(input_path=str(path), scale_mm_per_source_unit=1., reference_id='scanner units')
    assert result['status'] == 'SURFACE_TOPOLOGY_REQUIRED'
    assert result['question'] and result['revision'] == 2
    assert ms.project_get_context(result['project_id'])['artifacts'] == []


@pytest.mark.parametrize('tamper_before', [True, False])
def test_scan_to_cad_uses_verified_source_snapshot(tmp_path, monkeypatch, tamper_before):
    import trimesh
    store = Store(tmp_path / 'store')
    monkeypatch.setattr(ms, '_store_instance', store)
    scan = tmp_path / 'input.stl'
    trimesh.creation.box().export(scan)
    raw = scan.read_bytes()
    imported = ms.scan_import(str(scan))
    pid, aid, revision = imported['project_id'], imported['asset_id'], imported['revision']
    with store.connect() as c:
        asset = store.row(c, 'assets', aid, pid)
        original = store.path(pid, asset['relative_path'])
    called = []
    class Engine:
        def process_and_reconstruct(self, path, output, **kwargs):
            called.append(True)
            original.write_bytes(b'changed during processing')
            assert path.read_bytes() == raw
            return {'status':'SURFACE_TOPOLOGY_REQUIRED'}
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.SmartGPUEngine', Engine)
    if tamper_before:
        original.write_bytes(b'changed before processing')
    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=revision,
                            scale_mm_per_source_unit=1., reference_id='scanner units')
    assert result['status'] == ('INTEGRITY_ERROR' if tamper_before else 'SURFACE_TOPOLOGY_REQUIRED'), result
    assert bool(called) is not tamper_before
    assert not ms.project_get_context(pid)['artifacts']


def test_point_cloud_stop_over_mcp_stdio(tmp_path):
    import anyio
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    path = tmp_path / 'points.ply'
    trimesh.points.PointCloud(trimesh.creation.icosphere(subdivisions=2).vertices).export(path)

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[
            '-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path / 'store')])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                advertised = await session.list_tools()
                assert {tool.name for tool in advertised.tools} == {tool.name for tool in await ms.mcp.list_tools()}
                response = await session.call_tool('scan_to_cad', {
                    'input_path':str(path), 'scale_mm_per_source_unit':1., 'reference_id':'scanner units'})
                assert not response.isError
                result = json.loads(response.content[0].text)
                assert result['status'] == 'SURFACE_TOPOLOGY_REQUIRED'
                assert result['question'] and not result.get('candidate_id')
    anyio.run(run)


def test_explicit_scan_to_cad_tool_call_does_not_ask_for_reconstruction_confirmation(tmp_path):
    ms._data_dir = tmp_path / "scan-to-cad-explicit-tool-call"
    ms._store_instance = Store(ms._data_dir)

    result = ms.scan_to_cad(input_path=str(PLY))

    assert result["status"] == "NEEDS_USER_INPUT"
    assert result["project_id"] and result["asset_id"]
    assert result["question"].startswith("Kolik milimetrů")


def test_scan_to_cad_returns_existing_project_photos_when_scale_is_unknown(tmp_path):
    from PIL import Image

    ms._data_dir = tmp_path / "scan-to-cad-photo-context"
    ms._store_instance = Store(ms._data_dir)
    imported = ms.scan_import(str(PLY))
    photo_path = tmp_path / "reference.png"
    Image.new("RGB", (8, 8), color=(30, 60, 90)).save(photo_path)
    photo = ms.project_add_reference_photo(
        imported["project_id"], str(photo_path), imported["revision"],
    )

    result = ms.scan_to_cad(
        project_id=imported["project_id"],
        asset_id=imported["asset_id"],
        expected_revision=photo["revision"],
        confirm_reconstruction=True,
    )

    assert result["status"] == "NEEDS_USER_INPUT"
    assert [item["photo_id"] for item in result["reference_photos"]] == [photo["photo_id"]]
    assert result["photos_attached_this_request"] == []
    assert result["revision"] == photo["revision"]


def test_scan_to_cad_uses_explicit_file_units_without_a_question(tmp_path, monkeypatch):
    ms._data_dir = tmp_path / "scan-to-cad-file-units"
    ms._store_instance = Store(ms._data_dir)
    source = PLY.read_bytes()
    header_end = source.lower().find(b"end_header")
    assert header_end >= 0
    scan = tmp_path / "explicit-mm.ply"
    scan.write_bytes(source[:header_end] + b"comment units: mm\n" + source[header_end:])
    captured_scales = []

    class FakeEngine:
        def process_and_reconstruct(self, source, output, *, scale_mm, enable_design_intent):
            captured_scales.append(scale_mm)
            output.mkdir(parents=True)
            (output / "model.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="ascii")
            (output / "model.cad.json").write_text("{}", encoding="utf-8")
            (output / "validation.json").write_text('{"brep_valid":true,"solids_count":1}', encoding="utf-8")
            return {"primitives": [], "metrology": {}}

    monkeypatch.setattr("scan2cad_recovery.smart_cad_engine.SmartGPUEngine", FakeEngine)
    monkeypatch.setattr(ms, "cad_validate", lambda pid, cid: {"status": "VALID", "candidate_id": cid})

    result = ms.scan_to_cad(input_path=str(scan), confirm_reconstruction=True)

    assert result["status"] == "REVIEW_REQUIRED"
    assert captured_scales == [1.0]
    with ms.get_store().connect() as connection:
        evidence = connection.execute(
            "SELECT evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
            (result["project_id"], result["asset_id"]),
        ).fetchone()
    assert json.loads(evidence["evidence_json"])["method"] == "EXPLICIT_HEADER_UNITS"


def test_scan_to_cad_persists_candidate_and_reports_review(tmp_path, monkeypatch):
    ms._data_dir = tmp_path / "scan-to-cad-complete"
    ms._store_instance = Store(ms._data_dir)
    pending = ms.scan_to_cad(input_path=str(PLY), confirm_reconstruction=True)
    assert pending["status"] == "NEEDS_USER_INPUT"

    class FakeEngine:
        def process_and_reconstruct(self, source, output, *, scale_mm, enable_design_intent):
            output.mkdir(parents=True)
            (output / "model.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="ascii")
            (output / "model.stl").write_text("solid scan2cad\nendsolid scan2cad\n", encoding="ascii")
            (output / "model.cad.json").write_text("{}", encoding="utf-8")
            (output / "model.py").write_text("# generated candidate\n", encoding="utf-8")
            (output / "validation.json").write_text('{"brep_valid":true,"solids_count":1}', encoding="utf-8")
            return {"primitives": [], "metrology": {"rms_deviation_mm": 0.02}}

    monkeypatch.setattr("scan2cad_recovery.smart_cad_engine.SmartGPUEngine", FakeEngine)
    monkeypatch.setattr(ms, "cad_validate", lambda pid, cid: {"status": "VALID", "candidate_id": cid})
    result = ms.scan_to_cad(
        project_id=pending["project_id"],
        asset_id=pending["asset_id"],
        expected_revision=pending["revision"],
        scale_mm_per_source_unit=1.0,
        confirm_reconstruction=True,
    )
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["validation"]["status"] == "VALID"
    assert "model.step" in result["artifacts"]
    assert Path(result["artifacts"]["model.step"]["path"]).is_file()


@pytest.fixture
def mcp_env(tmp_path):
    ws = tmp_path / "workspace"
    ms._data_dir = ws
    ms._store_instance = Store(ws)
    store = ms.get_store()
    with store.transaction() as c:
        pid = ident("project")
        c.execute("INSERT INTO projects(id, name, revision, created_at) VALUES (?, ?, ?, ?)",
                  (pid, "Synthetic MCP Test", 1, "2026-11-07T10:00:00Z"))
        # Add asset
        aid = ident('asset')
        rel_path = f"raw/{aid}.ply"
        abs_path = store.path(pid, rel_path)
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_bytes(PLY.read_bytes())
        import hashlib
        sha = hashlib.sha256(PLY.read_bytes()).hexdigest()
        c.execute("INSERT INTO assets(id, project_id, kind, relative_path, sha256, original_name, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (aid, pid, "ply", rel_path, sha, "fixture.ply", "2026-11-07T10:00:00Z"))
        c.execute("INSERT INTO calibrations(asset_id, project_id, scale, reference_id, created_at) VALUES (?, ?, ?, ?, ?)",
                  (aid, pid, 1.0, "cal-ref", "2026-11-07T10:00:00Z"))
        for index in range(4):
            c.execute("INSERT INTO constraints(id,project_id,type,target,operator,value,source,description,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (f"constraint-{index}", pid, "LIMIT", f"dimension-{index}", ">=", json.dumps(index + 1), "USER", "test constraint", "2026-11-07T10:00:00Z"))
    yield pid, aid, ws


def test_scan_to_cad_reports_open_surface_without_publishing_candidate(mcp_env, monkeypatch):
    pid, aid, _ = mcp_env

    class OpenEngine:
        def process_and_reconstruct(self, source, output, *, scale_mm, enable_design_intent):
            output.mkdir(parents=True)
            (output / "validation.json").write_text(json.dumps({
                "status": "INSUFFICIENT_DATA", "surface_topology": {
                    "boundary_edges": 12, "nonmanifold_edges": 0, "can_form_solid": False,
                    "boundary_preview_mm": [[1, 2, 3]],
                },
            }), encoding="utf-8")
            return {"status": "OPEN_SURFACE"}

    monkeypatch.setattr("scan2cad_recovery.smart_cad_engine.SmartGPUEngine", OpenEngine)
    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=1)
    assert result["status"] == "OPEN_SURFACE"
    assert result["surface_topology"]["boundary_edges"] == 12
    assert result["surface_topology"]["boundary_preview_mm"] == [[1, 2, 3]]
    assert result["question"]
    assert result["revision"] == 1
    assert ms.project_get_context(pid)["artifacts"] == []


def test_mcp_boundary_preview_uses_source_units_and_checks_integrity(mcp_env, tmp_path):
    import numpy as np
    import trimesh
    mesh = trimesh.creation.box(extents=(40, 20, 8))
    mesh.update_faces(np.arange(len(mesh.faces)-1))
    path = tmp_path / 'open.stl'
    mesh.export(path)
    imported = ms.scan_import(str(path), 'Open scan')
    preview = ms.scan_boundary_preview(imported['project_id'], imported['asset_id'])
    assert preview['status'] == 'OPEN_BOUNDARY'
    assert preview['units'] == 'source_units'
    assert preview['frame_id'] == 'SCAN_RAW'
    assert preview['boundary_edge_count'] == 3
    assert len(preview['display_points']) == 3
    assert ms.project_get_context(imported['project_id'])['project']['revision'] == imported['revision']
    calibration = ms.scan_set_scale(imported['project_id'], imported['asset_id'], imported['revision'], 2.0, 'measured reference')
    scaled = ms.scan_boundary_preview(imported['project_id'], imported['asset_id'])
    assert calibration['status'] == 'CALIBRATED'
    assert scaled['units'] == 'mm' and scaled['frame_id'] == 'SCAN_CALIBRATED'
    assert np.allclose(scaled['display_points'], np.asarray(preview['display_points']) * 2)
    Path(imported['source_path']).write_bytes(b'tampered')
    assert ms.scan_boundary_preview(imported['project_id'], imported['asset_id'])['status'] == 'INTEGRITY_ERROR'


def test_mcp_boundary_preview_does_not_claim_ply_has_no_open_edges(mcp_env):
    pid, aid, _ = mcp_env
    result = ms.scan_boundary_preview(pid, aid)
    assert result['status'] == 'BOUNDARY_UNAVAILABLE'
    assert result['reason'] == 'MESH_TOPOLOGY_NOT_ANALYZED'


def test_mcp_project_tools(mcp_env):
    pid, aid, ws = mcp_env
    ctx = ms.project_get_context(pid)
    assert ctx["status"] == "OK"
    assert ctx["project"]["id"] == pid
    assert len(ctx["assets"]) == 1

    obs = ms.project_list_observations(pid, aid)
    assert obs["status"] == "REVIEW_REQUIRED"
    assert any(o["type"] == "BOUNDING_BOX" for o in obs["observations"])
    detected = [o for o in obs["observations"] if o["type"] == "DETECTED_FAMILY"]
    assert any(o.get("family") in ("FOUR_HOLE_PLATE", "PLATE_FOUR_HOLES") for o in detected)
    assert all(o["confidence"] is None and o["status"] == "REVIEW_REQUIRED" for o in detected)

    constraints = ms.project_list_constraints(pid)
    assert constraints["status"] == "OK"
    assert len(constraints["constraints"]) >= 4


def test_mcp_can_add_a_project_constraint(mcp_env):
    pid, _, _ = mcp_env

    result = ms.project_add_constraint(
        pid, "HARD", "length", "==", 80.0, description="Ověřená délka dílu"
    )

    assert result["status"] == "CREATED"
    assert result["constraint"]["target"] == "length"
    constraints = ms.project_list_constraints(pid)["constraints"]
    assert any(item["id"] == result["constraint"]["id"] for item in constraints)
    events = ms.project_get_events(pid)
    assert events["status"] == "OK"
    assert any(event["detail"].get("constraint_id") == result["constraint"]["id"]
               for event in events["events"])


def test_mcp_project_list_is_compact_and_supports_resuming_work(mcp_env):
    pid, _, _ = mcp_env

    result = ms.project_list()

    assert result["status"] == "OK"
    assert len(result["projects"]) == 1
    project = result["projects"][0]
    assert project["id"] == pid
    assert project["name"] == "Synthetic MCP Test"
    assert project["revision"] == 1
    assert "created_at" in project
    assert "relative_path" not in project


def test_mcp_scan_intake_reports_unknown_units_and_calibrates_explicitly(mcp_env):
    _, _, _ = mcp_env
    imported = ms.scan_import(str(PLY), "MCP intake test")
    assert imported["status"] == "IMPORTED"
    assert imported["units"] == "UNKNOWN"
    assert imported["scale_mm_per_source_unit"] is None
    assert Path(imported["source_path"]).is_file()
    assert "reference" in imported["next_question"].lower()

    assessment = ms.scan_assess(imported["project_id"], imported["asset_id"])
    assert assessment["needs_user_input"] is True
    assert assessment["units"] == "UNKNOWN"

    calibrated = ms.scan_set_scale(imported["project_id"], imported["asset_id"],
                                   expected_revision=1, scale_mm_per_source_unit=1.0,
                                   reference_id="Test gauge 80 mm")
    assert calibrated["status"] == "CALIBRATED"
    assert calibrated["revision"] == 2
    assert ms.scan_assess(imported["project_id"], imported["asset_id"])["needs_user_input"] is False


def test_mcp_scan_assessment_scales_bounds_when_units_are_mm(mcp_env):
    imported = ms.scan_import(str(PLY), "Scaled assessment")
    result = ms.scan_set_scale(imported['project_id'], imported['asset_id'],
                               expected_revision=1, scale_mm_per_source_unit=2.0,
                               reference_id='measured reference')
    assert result['status'] == 'CALIBRATED'
    assessment = ms.scan_assess(imported['project_id'], imported['asset_id'])
    assert assessment['units'] == 'mm'
    assert assessment['bounds'] == pytest.approx([160.0, 80.0, 10.0])


def test_mcp_geometry_tools(mcp_env):
    pid, aid, ws = mcp_env
    dist = ms.geometry_measure_distance([0, 0, 0], [10, 0, 0])
    assert dist["distance_mm"] == 10.0

    region = ms.geometry_inspect_region(pid, aid, x_min=-100, x_max=100)
    assert region["status"] == "OK"
    assert region["point_count"] > 100
    assert len(region["centroid"]) == 3

    plane = ms.geometry_fit_plane(pid, aid, distance_threshold_mm=0.5)
    assert plane["status"] == "OK"
    assert plane["inlier_count"] > 0
    assert len(plane["normal"]) == 3


def test_mcp_cad_tools(mcp_env):
    pid, aid, ws = mcp_env
    assert ms.cad_set_parameter(pid, "length", 90.0)["status"] == "NO_CANDIDATE"
    assert ms.cad_rebuild(pid)["status"] == "NEEDS_PARAMETERS"

    rebuilt_plate = ms.cad_rebuild(pid, "FOUR_HOLE_PLATE", {"length": 80, "width": 40, "thickness": 5, "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24})
    assert rebuilt_plate["status"] == "BUILT", rebuilt_plate
    assert rebuilt_plate["volume_mm3"] > 10000
    assert rebuilt_plate["artifacts"]["model.step"]["path"]

    param_res = ms.cad_set_parameter(pid, "length", 90.0)
    assert param_res["status"] == "REBUILT"
    assert param_res["value"] == 90.0
    assert param_res["candidate_id"] != rebuilt_plate["candidate_id"]
    assert ms.cad_set_parameter(pid, "length", -5.0)["status"] == "REJECTED"

    rebuilt_sleeve = ms.cad_rebuild(pid, "COAXIAL_THROUGH_BORE_SLEEVE", {"outer_radius": 15, "bore_radius": 6, "height": 16})
    assert rebuilt_sleeve["status"] == "BUILT"
    assert rebuilt_sleeve["volume_mm3"] > 9000

    val = ms.cad_validate(pid, rebuilt_sleeve["candidate_id"])
    assert val["status"] == "VALID"
    assert val["brep_valid"] is True
    assert val["solids_count"] == 1
    assert val["volume_mm3"] > 9000
    assert ms.cad_validate(pid, "missing-candidate")["status"] == "NOT_FOUND"
    artifact = ms.cad_get_artifact(pid, rebuilt_sleeve["artifacts"]["model.step"]["id"])
    assert artifact["status"] == "READY"
    assert Path(artifact["path"]).is_file()


def test_mcp_candidate_exports_are_checked_and_candidate_bound(mcp_env):
    import hashlib
    import zipfile

    pid, _, _ = mcp_env
    built = ms.cad_rebuild(
        pid, "FOUR_HOLE_PLATE",
        {"length": 80, "width": 40, "thickness": 5,
         "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24},
    )
    assert built["status"] == "BUILT"
    cid = built["candidate_id"]
    assert ms.cad_export_metrology_report(pid, cid)["status"] == "NEEDS_METROLOGY_DATA"

    dxf = ms.cad_export_dxf(pid, cid)
    bundle = ms.cad_export_bundle(pid, cid)
    candidate_model = built["artifacts"]["model.cad.json"]["path"]
    model_doc = json.loads(Path(candidate_model).read_text(encoding="utf-8"))
    model_doc["metrology"] = {"rms_deviation_mm": 0.021, "max_deviation_mm": 0.083,
                              "point_count": 1200, "measurement_source": "synthetic test fixture"}
    model_raw = (json.dumps(model_doc, sort_keys=True, indent=2) + "\n").encode()
    Path(candidate_model).write_bytes(model_raw)
    with ms.get_store().transaction() as connection:
        connection.execute("UPDATE artifacts SET sha256=? WHERE project_id=? AND candidate_id=? AND kind='model.cad.json'",
                           (hashlib.sha256(model_raw).hexdigest(), pid, cid))
    report = ms.cad_export_metrology_report(pid, cid)

    for result, expected_kind in (
        (dxf, "model.dxf"),
        (bundle, "candidate.zip"),
        (report, "metrology-report.html"),
    ):
        assert result["status"] == "READY", result
        assert result["candidate_id"] == cid
        assert result["kind"] == expected_kind
        raw = Path(result["path"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == result["sha256"]
        assert result["candidate_status"] == "CANDIDATE"

    assert b"SECTION" in Path(dxf["path"]).read_bytes()
    with zipfile.ZipFile(bundle["path"]) as archive:
        assert {"model.step", "model.cad.json", "validation.json"}.issubset(archive.namelist())
    report_html = Path(report["path"]).read_text(encoding="utf-8").lower()
    assert "<!doctype html" in report_html
    assert "není to fyzické měření ani iso certifikát" in report_html
    assert ms.cad_export_dxf(pid, "missing-candidate")["status"] == "NOT_FOUND"
    Path(candidate_model).write_bytes(b"tampered")
    assert ms.cad_export_dxf(pid, cid)["status"] == "INTEGRITY_ERROR"


def test_mcp_frame_alignment_is_proposal_then_explicit_registration(mcp_env):
    pid, aid, ws = mcp_env
    proposal = ms.frame_propose_alignment(pid, aid)
    assert proposal["status"] == "PROPOSED_PENDING_CONFIRMATION"
    assert proposal["requires_user_confirmation"] is True
    assert proposal["registration_id"] is None

    declined = ms.frame_register(
        pid, aid, 1, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=False,
    )
    assert declined["status"] == "CONFIRMATION_REQUIRED"
    assert ms.project_get_context(pid)["project"]["revision"] == 1

    registered = ms.frame_register(
        pid, aid, 1, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=True,
    )
    assert registered["status"] == "REGISTERED"
    assert registered["revision"] == 2
    assert registered["uncertainty"]["status"] == "UNKNOWN"
    assert "NOT_INDEPENDENTLY_REGISTERED" in registered["warnings"]

    retrieved = ms.frame_get(pid, aid)
    assert retrieved["status"] == "REGISTERED"
    assert retrieved["sha256"] == registered["sha256"]
    assert retrieved["source_sha256"] == proposal["source_sha256"]
    stale = ms.frame_register(
        pid, aid, 1, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=True,
    )
    assert stale["status"] == "REVISION_CONFLICT"
    repeated = ms.frame_register(
        pid, aid, 2, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=True,
    )
    assert repeated["status"] == "ALREADY_REGISTERED"
    (ws / f"project_files/{pid}/raw/{aid}.ply").write_bytes(b"tampered")
    assert ms.frame_get(pid, aid)["status"] == "INTEGRITY_ERROR"


def test_mcp_compile_ir_persists_downloadable_candidate(mcp_env):
    pid, _, _ = mcp_env
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "parameters": {"length": 80.0, "width": 40.0, "thickness": 6.0,
                        "hole_diameter": 5.0, "pitch_x": 50.0, "pitch_y": 24.0},
        "features": [
            {"id": "base", "operation": "EXTRUDED_RECTANGLE",
             "parameters": {"length": "length", "width": "width", "height": "thickness"}},
            {"id": "holes", "operation": "HOLE_PATTERN", "depends_on": ["base"],
             "target": "base", "diameter": "hole_diameter", "pitch_x": "pitch_x",
             "pitch_y": "pitch_y", "depth_mode": "THROUGH"},
        ],
        "result_feature_id": "holes",
    }
    result = ms.cad_compile_ir(pid, ir)
    assert result["status"] == "COMPILED"
    assert Path(result["artifacts"]["model.step"]["path"]).is_file()
    assert ms.cad_validate(pid, result["candidate_id"])["status"] == "VALID"


def test_mcp_workflow_and_questions(mcp_env):
    pid, aid, ws = mcp_env
    store = ms.get_store()
    with store.transaction() as c:
        c.execute("DELETE FROM calibrations WHERE project_id=? AND asset_id=?", (pid, aid))
    q = ms.question_get_pending(pid)
    assert q["status"] == "OK"
    assert len(q["pending_questions"]) == 1
    assert "default" not in q["pending_questions"][0]

    question_id = q["pending_questions"][0]["id"]
    resolved = ms.question_resolve(pid, question_id, '{"scale_mm_per_source_unit":1,"reference_id":"test gauge"}')
    assert resolved["status"] == "RESOLVED"
    assert ms.scan_assess(pid, aid)["needs_user_input"] is False
    assert ms.question_resolve(pid, question_id, "CONFIRMED")["status"] == "NOT_PENDING"

    assert ms.workflow_get_status(pid)["status"] == "NO_WORKFLOW"
    with store.transaction() as c:
        c.execute("INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  ("wf-mcp-test", pid, "RECONSTRUCTION", "RUNNING", "RECONSTRUCTION", "{}", "now", "now"))
    wf = ms.workflow_get_status(pid)
    assert wf["status"] == "OK"
    assert wf["workflows"][0]["status"] == "RUNNING"
    assert ms.workflow_pause(pid)["status"] == "PAUSED"
    assert ms.workflow_resume(pid)["status"] == "RUNNING"
    assert ms.workflow_cancel(pid)["status"] == "CANCELLED"
    assert ms.workflow_get_status(pid)["workflows"][0]["status"] == "CANCELLED"


def test_mcp_can_create_project_bound_workflows(mcp_env):
    pid, _, _ = mcp_env

    invalid = ms.workflow_create(pid, "NOT_A_WORKFLOW", {})
    assert invalid["status"] == "INVALID_REQUEST"
    assert ms.workflow_get_status(pid)["status"] == "NO_WORKFLOW"

    created = ms.workflow_create(pid, "DESIGN_AROUND", {"clearance_mm": 0.3})
    assert created["status"] == "CREATED"
    assert created["type"] == "DESIGN_AROUND"
    assert created["workflow_status"] == "RUNNING"
    assert created["current_step"] == "GENERATE_HYPOTHESES"

    state = ms.workflow_get_status(pid)
    assert state["status"] == "OK"
    assert state["workflows"][0]["id"] == created["workflow_id"]
    assert state["workflows"][0]["payload"]["parameters"] == {"clearance_mm": 0.3}
    events = ms.project_get_events(pid)
    assert any(event["type"] == "WORKFLOW_CREATED" and
               event["detail"]["workflow_id"] == created["workflow_id"]
               for event in events["events"])

    with ms.get_store().transaction() as connection:
        connection.execute("DELETE FROM calibrations WHERE project_id=?", (pid,))
    waiting_for_scale = ms.workflow_create(pid)
    assert waiting_for_scale["status"] == "CREATED"
    assert waiting_for_scale["current_step"] == "REQUEST_CALIBRATION"


def test_agent_registrations_antigravity_codex_opencode(tmp_path):
    from scan2cad_recovery.opencode_bridge import (
        ensure_antigravity_mcp_registered,
        ensure_codex_mcp_registered,
        verify_agent_integration,
    )
    ag = ensure_antigravity_mcp_registered(tmp_path)
    assert ag["status"] == "CONFIG_WRITTEN_NOT_VERIFIED"
    assert ag["agent"] == "Antigravity"
    ag_cfg = json.loads(Path(ag["config_path"]).read_text(encoding="utf-8"))
    assert "scan2cad" in ag_cfg["mcpServers"]

    cdx = ensure_codex_mcp_registered(tmp_path)
    assert cdx["status"] == "MANUAL_SETUP_REQUIRED"
    assert cdx["agent"] == "Codex"
    assert cdx["args"][1] == "scan2cad_recovery.mcp_server"
    assert not (tmp_path / '.codex').exists()

    before = {Path(ag["config_path"]): Path(ag["config_path"]).read_bytes()}
    rep = verify_agent_integration(tmp_path)
    assert rep["status"] == "NOT_VERIFIED"
    assert rep["antigravity"]["status"] == "NOT_CHECKED"
    assert rep["codex"]["status"] == "NOT_CHECKED"
    assert all(p.read_bytes() == content for p, content in before.items())


@pytest.mark.parametrize('kind,relative', [
    ('opencode', 'opencode.json'),
    ('antigravity', '.gemini/antigravity/mcp.json'),
])
@pytest.mark.parametrize('content', [b'{broken', b'{"mcpServers":{"scan2cad":{"command":"other"}},"mcp":{"servers":{"scan2cad":{"command":"other"}}}}'])
def test_mcp_registration_preserves_invalid_and_conflicting_configs(tmp_path, monkeypatch, kind, relative, content):
    from scan2cad_recovery import opencode_bridge as bridge
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'profile'))
    config = tmp_path / relative
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_bytes(content)
    register = getattr(bridge, f'ensure_{kind}_mcp_registered')
    with pytest.raises(ValueError):
        register(tmp_path)
    assert config.read_bytes() == content
    assert not (tmp_path / 'profile').exists()


def test_opencode_registration_preserves_unrelated_and_global_config(tmp_path, monkeypatch):
    from scan2cad_recovery.opencode_bridge import ensure_opencode_mcp_registered
    profile = tmp_path / 'profile'
    global_file = profile / '.config/opencode/opencode.json'
    global_file.parent.mkdir(parents=True)
    global_file.write_bytes(b'{ invalid global configuration')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    local_file = workspace / 'opencode.json'
    local_file.write_text(json.dumps({'other': 7, 'mcp': {'servers': {'existing': {'command': 'keep'}}}}))
    monkeypatch.setenv('USERPROFILE', str(profile))
    result = ensure_opencode_mcp_registered(workspace)
    assert result['status'] == 'CONFIG_WRITTEN_NOT_VERIFIED'
    assert json.loads(local_file.read_text())['mcp']['servers']['existing'] == {'command': 'keep'}
    assert json.loads(local_file.read_text())['other'] == 7
    assert global_file.read_bytes() == b'{ invalid global configuration'
    before = local_file.read_bytes()
    ensure_opencode_mcp_registered(workspace)
    assert local_file.read_bytes() == before


def test_codex_setup_does_not_write_unsupported_config(tmp_path):
    from scan2cad_recovery.opencode_bridge import ensure_codex_mcp_registered
    config = tmp_path / '.codex/mcp.json'
    config.parent.mkdir()
    config.write_bytes(b'{broken but preserved')
    result = ensure_codex_mcp_registered(tmp_path)
    assert result['status'] == 'MANUAL_SETUP_REQUIRED'
    assert config.read_bytes() == b'{broken but preserved'


def test_agent_verification_does_not_create_or_modify_config(tmp_path, monkeypatch):
    from scan2cad_recovery.opencode_bridge import verify_agent_integration
    profile = tmp_path / 'profile'
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    opencode = workspace / 'opencode.json'
    opencode.write_bytes(b'{ invalid configuration that must not be overwritten')
    monkeypatch.setenv('USERPROFILE', str(profile))
    result = verify_agent_integration(workspace)
    assert result['status'] == 'NOT_VERIFIED'
    assert result['opencode']['mcp_server_registered'] is None
    assert opencode.read_bytes() == b'{ invalid configuration that must not be overwritten'
    assert not profile.exists()
    assert not (workspace / '.gemini').exists()
    assert not (workspace / '.codex').exists()


def test_agent_verify_cli_is_read_only(tmp_path):
    import os, subprocess, sys
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    profile = tmp_path / 'profile'
    config = workspace / 'opencode.json'
    original = b'{broken config}'
    config.write_bytes(original)
    result = subprocess.run(
        [sys.executable, '-m', 'scan2cad_recovery.opencode_bridge', '--verify', '--root', str(workspace)],
        cwd=ROOT, env={**os.environ, 'USERPROFILE': str(profile)},
        capture_output=True, text=True, encoding='utf-8', timeout=20, check=True,
    )
    assert json.loads(result.stdout)['status'] == 'NOT_VERIFIED'
    assert config.read_bytes() == original
    assert not profile.exists()
    assert sorted(p.name for p in workspace.iterdir()) == ['opencode.json']


def test_mcp_copilot_returns_candidate_bound_proposal_without_building(mcp_env):
    pid, _, _ = mcp_env
    built = ms.cad_rebuild(
        pid, "FOUR_HOLE_PLATE",
        {"length": 80, "width": 40, "thickness": 5,
         "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24},
    )
    assert built["status"] == "BUILT"
    candidate_id = built["candidate_id"]
    store = ms.get_store()
    with store.connect() as connection:
        before = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]

    proposal = ms.cad_copilot_propose(
        pid, candidate_id, "Zvětši tloušťku tělesa o 2 mm"
    )

    assert proposal["status"] == "PROPOSAL"
    assert proposal["candidate_id"] == candidate_id
    assert proposal["requires_confirmation"] is True
    assert proposal["parameters"]["thickness"] == 7.0
    with store.connect() as connection:
        after = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]
    assert after == before
    missing = ms.cad_copilot_propose(pid, "missing-candidate", "Změň tloušťku")
    assert missing["status"] == "NOT_FOUND"


def test_mcp_cad_repair_propose_is_safe_and_does_not_build(mcp_env):
    pid, _, _ = mcp_env
    store = ms.get_store()
    with store.connect() as connection:
        before = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]

    missing = ms.cad_repair_propose("PLATE_FOUR_HOLES", {"length": 80.0})
    assert missing["status"] == "NEEDS_USER_INPUT"
    assert "width" in missing["missing_parameters"]
    assert missing["repaired_parameters"] == {"length": 80.0}

    proposed = ms.cad_repair_propose(
        "PLATE_FOUR_HOLES",
        {"length": 80.0, "width": 40.0, "thickness": 5.0,
         "hole_diameter": 15.0, "pitch_x": 75.0, "pitch_y": 24.0},
    )
    assert proposed["status"] == "PROPOSAL"
    assert proposed["requires_confirmation"] is True
    assert proposed["repaired_parameters"]["pitch_x"] < 80.0
    with store.connect() as connection:
        after = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]
    assert after == before


def test_scan_to_cad_persists_scale_question_and_resumes_same_project(mcp_env):
    started = ms.scan_to_cad(
        input_path=str(PLY), confirm_reconstruction=True, enable_design_intent=False,
    )

    assert started["status"] == "NEEDS_USER_INPUT"
    question = started["pending_question"]
    assert question["id"] == started["question_id"]
    assert question["options"]["asset_id"] == started["asset_id"]

    resolved = ms.question_resolve(
        started["project_id"], question["id"],
        json.dumps({"scale_mm_per_source_unit": 1.0, "reference_id": "synthetic-test-reference"}),
    )
    assert resolved["status"] == "RESOLVED"

    resumed = ms.scan_to_cad(
        project_id=started["project_id"], asset_id=started["asset_id"],
        expected_revision=resolved["revision"], confirm_reconstruction=True,
        enable_design_intent=False,
    )
    assert resumed["project_id"] == started["project_id"]
    assert resumed["asset_id"] == started["asset_id"]
    if resumed['status']=='SURFACE_TOPOLOGY_REQUIRED':
        assert resumed['question'] and not resumed.get('candidate_id')
        return
    assert resumed["status"] in {"REVIEW_REQUIRED", "CANDIDATE_INVALID"}
    assert resumed["validation"]["status"] in {"VALID", "INVALID"}
    assert resumed["candidate_id"]
    step = resumed["artifacts"]["model.step"]
    assert len(step["sha256"]) == 64
    assert Path(step["path"]).is_file()
    import hashlib
    assert hashlib.sha256(Path(step["path"]).read_bytes()).hexdigest() == step["sha256"]


def test_scan_assess_requires_user_input_when_calibrated_geometry_is_unknown(mcp_env, tmp_path):
    import trimesh

    path = tmp_path / "unknown-family.stl"
    trimesh.creation.icosphere(subdivisions=2).export(path)
    imported = ms.scan_import(str(path), "Unknown family assessment")
    assert imported["status"] == "IMPORTED"
    calibrated = ms.scan_set_scale(
        imported["project_id"], imported["asset_id"], expected_revision=1,
        scale_mm_per_source_unit=1.0, reference_id="test scanner scale",
    )
    assert calibrated["status"] == "CALIBRATED"

    assessment = ms.scan_assess(imported["project_id"], imported["asset_id"])

    assert assessment["geometry_review"]["status"] == "NEEDS_USER_INPUT"
    assert assessment["needs_user_input"] is True
    assert assessment["question"]


def test_unknown_geometry_input_flag_over_mcp_stdio(tmp_path):
    import anyio
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    path = tmp_path / "unknown-family.stl"
    trimesh.creation.icosphere(subdivisions=2).export(path)

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "scan2cad_recovery.mcp_server", "--data-dir", str(tmp_path / "stdio-store")
        ])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                imported_response = await session.call_tool("scan_import", {"input_path": str(path)})
                imported = json.loads(imported_response.content[0].text)
                assert imported["status"] == "IMPORTED"
                calibrated_response = await session.call_tool("scan_set_scale", {
                    "project_id": imported["project_id"], "asset_id": imported["asset_id"],
                    "expected_revision": imported["revision"], "scale_mm_per_source_unit": 1.0,
                    "reference_id": "test scanner scale",
                })
                calibrated = json.loads(calibrated_response.content[0].text)
                assert calibrated["status"] == "CALIBRATED"
                response = await session.call_tool("scan_assess", {
                    "project_id": imported["project_id"], "asset_id": imported["asset_id"],
                })
                assessment = json.loads(response.content[0].text)
                assert assessment["geometry_review"]["status"] == "NEEDS_USER_INPUT"
                assert assessment["needs_user_input"] is True
                assert assessment["question"]
                assert assessment["mesh_topology"]["status"] == "ASSESSED"
                assert assessment["mesh_topology"]["connected_component_count"] == 1
                assert assessment["mesh_topology"]["source_unchanged"] is True

    anyio.run(run)


def test_scan_assess_reports_components_and_degenerate_fragments_without_removing_them(mcp_env, tmp_path):
    import numpy as np
    import trimesh

    primary = trimesh.creation.icosphere(subdivisions=1)
    fragment_vertices = np.array([[5., 0., 0.], [6., 0., 0.], [7., 0., 0.]])
    vertices = np.vstack([primary.vertices, fragment_vertices])
    fragment = np.arange(len(primary.vertices), len(primary.vertices) + 3)
    faces = np.vstack([primary.faces, fragment])
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    path = tmp_path / "mesh-with-degenerate-fragment.stl"
    path.write_bytes(mesh.export(file_type="stl"))
    imported = ms.scan_import(str(path), "Disconnected mesh assessment")
    calibrated = ms.scan_set_scale(
        imported["project_id"], imported["asset_id"], expected_revision=1,
        scale_mm_per_source_unit=1.0, reference_id="test scanner scale",
    )
    assert calibrated["status"] == "CALIBRATED"

    assessment = ms.scan_assess(imported["project_id"], imported["asset_id"])
    topology = assessment["mesh_topology"]

    assert topology["status"] == "ASSESSED"
    assert topology["source_face_count"] == len(faces)
    assert topology["connected_component_count"] == 2
    assert topology["degenerate_face_count"] == 1
    assert [component["triangle_count"] for component in topology["components"]] == [80, 1]
    assert all(component["classification"] == "UNCLASSIFIED" for component in topology["components"])
    assert all(component["automatic_removal"] is False for component in topology["components"])
