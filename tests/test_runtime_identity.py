from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scan2cad_recovery import runtime_identity as runtime_identity_module
import pytest
pytestmark = pytest.mark.integration


def test_runtime_identity_exposes_build_and_loaded_source_digest(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_identity_module, "_build_metadata", lambda: {})
    module_source = tmp_path / "mcp_server.py"
    module_source.write_bytes(b"loaded MCP source\n")
    monkeypatch.setenv("SCAN2CAD_BUILD_ID", "release-test-42")

    identity = runtime_identity_module.runtime_identity(module_source)

    assert identity == {
        "status": "OK",
        "server": "scan2cad-studio",
        "protocol_version": "scan2cad.mcp.v1",
        "build_id": "release-test-42",
        "source_sha256": hashlib.sha256(b"loaded MCP source\n").hexdigest(),
        "product_version": "1.0.0",
        "engine_version": "0.6.0",
        "source_dirty": None,
        "geometry_core_sha256": None,
        "adaptive_pipeline_sha256": None,
    }
    assert not {"path", "token", "secret", "data_dir"}.intersection(identity)


def test_runtime_identity_marks_unknown_build_and_missing_source(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_identity_module, "_build_metadata", lambda: {})
    monkeypatch.delenv("SCAN2CAD_BUILD_ID", raising=False)

    identity = runtime_identity_module.runtime_identity(tmp_path / "missing.py")

    assert identity["build_id"] is None
    assert identity["source_sha256"] is None


def test_frozen_release_manifest_ignores_build_target_environment(tmp_path, monkeypatch):
    import sys
    from scan2cad_recovery.release_manifest import get_cargo_target_dir

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("CARGO_TARGET_DIR", str(tmp_path / "build-target"))

    assert get_cargo_target_dir(tmp_path) == tmp_path / "src-tauri" / "target"


def test_bundled_identity_is_git_free_and_shared_by_rest_and_mcp(tmp_path, monkeypatch):
    import sys
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app
    from scan2cad_recovery import mcp_server
    from scan2cad_recovery import release_manifest

    build_sha = "a" * 40
    geometry_sha = "b" * 64
    adaptive_sha = "c" * 64
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "scan2cad-build-metadata.json").write_text(json.dumps({
        "schema_version": 1,
        "build_sha": build_sha,
        "source_dirty": False,
        "product_version": "1.0.0",
        "engine_version": "0.6.0",
        "geometry_core_sha256": geometry_sha,
        "adaptive_pipeline_sha256": adaptive_sha,
    }), encoding="utf-8")
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    for name in (
        "SCAN2CAD_BUILD_SHA", "SCAN2CAD_BUILD_ID", "SCAN2CAD_RELEASE_CHANNEL",
        "CARGO_TARGET_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    def fail_if_git_identity_is_read(*_args):
        raise AssertionError("Git identity was consulted")

    monkeypatch.setattr(
        release_manifest, "get_working_tree_identity", fail_if_git_identity_is_read
    )
    monkeypatch.setattr(
        mcp_server, "_SERVER_IDENTITY", runtime_identity_module.runtime_identity(Path(mcp_server.__file__))
    )

    with TestClient(
        create_app(tmp_path / "api", token="T" * 48),
        base_url="http://127.0.0.1",
    ) as client:
        rest_manifest = client.get("/api/v1/manifest", headers={"Authorization": "Bearer " + "T" * 48}).json()
    mcp_status = mcp_server.scan2cad_server_status()

    assert rest_manifest == mcp_status["release_manifest"]
    assert rest_manifest["build_sha"] == build_sha
    assert rest_manifest["build_identity_status"] == "VERIFIED_CLEAN_COMMIT"
    assert rest_manifest["geometry_core_sha256"] == geometry_sha
    assert rest_manifest["adaptive_pipeline_sha256"] == adaptive_sha
    assert mcp_status["build_id"] == build_sha
    assert mcp_status["geometry_core_sha256"] == geometry_sha
    assert mcp_status["adaptive_pipeline_sha256"] == adaptive_sha


def test_mcp_status_tool_returns_loaded_module_identity():
    import scan2cad_recovery.mcp_server as mcp_server

    assert "scan2cad_server_status" in mcp_server.mcp.instructions
    identity = mcp_server.scan2cad_server_status()

    assert identity["server"] == "scan2cad-studio"
    assert identity["protocol_version"] == "scan2cad.mcp.v1"
    assert identity["source_sha256"] == mcp_server._SERVER_IDENTITY["source_sha256"]
    assert identity["capabilities"]["cad_build"] is mcp_server.CAD_BUILD_AVAILABLE
    assert not {"path", "token", "secret", "data_dir"}.intersection(identity)


def test_mcp_status_advertises_available_scan_workflows():
    import scan2cad_recovery.mcp_server as mcp_server

    capabilities = mcp_server.scan2cad_server_status()["capabilities"]

    assert capabilities["scan_assessment"] is True
    assert capabilities["scan_reconstruction"] is True
    assert capabilities["multi_scan_registration"] is True
    assert capabilities["fixture_removal"] is True
    assert capabilities["symmetry_repair_proposals"] is True
    assert capabilities["reference_photos"] is True
    assert capabilities["candidate_validation"] is True
    assert capabilities["candidate_export"] is True
    assert capabilities["project_management"] is True
    assert capabilities["scan_import"] is True
    assert capabilities["scale_questions"] is True
    assert capabilities["geometry_observations"] is True
    assert capabilities["frame_registration"] is True
    assert capabilities["scan_cleaning_review"] is True
    assert capabilities["candidate_edits"] is True
    assert capabilities["constraints"] is True
    assert "project_estimate_photo_camera_pose" in mcp_server._MCP_CAPABILITY_TOOLSETS["reference_photos"]
    assert "project_photo_region_projection" in mcp_server._MCP_CAPABILITY_TOOLSETS["reference_photos"]
    assert "scan_share_scale" in mcp_server._MCP_CAPABILITY_TOOLSETS["scale_questions"]
    assert "scan_cleaning_outliers_preview" in mcp_server._MCP_CAPABILITY_TOOLSETS["scan_cleaning_review"]


def test_mcp_candidate_lineage_binds_loaded_server_source(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app
    from scan2cad_recovery.store import Store
    import scan2cad_recovery.mcp_server as mcp_server

    workspace = tmp_path / "workspace"
    app = create_app(workspace, "x" * 32)
    with TestClient(
        app,
        base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer " + "x" * 32},
    ) as client:
        project = client.post("/api/v1/projects", json={"name": "MCP lineage"}).json()

    monkeypatch.setattr(mcp_server, "get_store", lambda: Store(workspace))
    result = mcp_server.cad_rebuild(
        project_id=project["id"],
        family="PLATE_FOUR_HOLES",
        parameters={
            "length": 80,
            "width": 40,
            "thickness": 5,
            "hole_diameter": 5,
            "pitch_x": 60,
            "pitch_y": 20,
        },
        expected_revision=project["revision"],
    )

    assert result["status"] == "BUILT"
    lineage = json.loads(Path(result["artifacts"]["lineage.json"]["path"]).read_text())
    assert lineage["runtime_identity"]["source_sha256"] == mcp_server._SERVER_IDENTITY["source_sha256"]
    assert not {"path", "token", "secret", "data_dir"}.intersection(
        lineage["runtime_identity"]
    )


def test_rest_version_exposes_loaded_source_identity(tmp_path):
    from fastapi.testclient import TestClient
    import scan2cad_recovery.api as api_module

    with TestClient(
        api_module.create_app(tmp_path, "x" * 32),
        base_url="http://127.0.0.1",
    ) as client:
        response = client.get("/api/v1/version", headers={"Authorization": "Bearer " + "x" * 32})

    assert response.status_code == 200
    identity = response.json()["runtime"]
    assert identity["server"] == "scan2cad-studio"
    assert identity["source_sha256"] == api_module._API_RUNTIME_IDENTITY["source_sha256"]
    assert not {"path", "token", "secret", "data_dir"}.intersection(identity)
