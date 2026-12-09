"""Integration tests for MCP / REST / CLI product parity and deterministic STEP identity (S2C-100-107)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery import cli, mcp_server
from scan2cad_recovery.api import create_app

pytestmark = pytest.mark.integration

SAMPLE_CAD_IR = {
    "schema_version": 1,
    "units": "mm",
    "frame_id": "PART_LOCAL",
    "parameters": {
        "length": {"value": 50.0, "source": "USER_CONFIRMED", "locked": True},
        "width": {"value": 30.0, "source": "USER_CONFIRMED", "locked": True},
        "thickness": {"value": 8.0, "source": "USER_CONFIRMED", "locked": True},
    },
    "features": [
        {
            "id": "base_plate",
            "operation": "EXTRUDED_RECTANGLE",
            "parameters": {
                "length": "length",
                "width": "width",
                "height": "thickness",
            },
        }
    ],
    "result_feature_id": "base_plate",
}


def test_mcp_rest_cli_deterministic_step_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run identical CAD IR across REST, MCP, and CLI; verify bit-for-bit identical STEP bytes and SHA256."""
    token = "T" * 48
    ws_dir = tmp_path / "workspace"
    app = create_app(ws_dir, token=token)

    # 1. Prepare shared CAD IR JSON
    ir_file = tmp_path / "input_model.cad.json"
    ir_file.write_text(json.dumps(SAMPLE_CAD_IR, indent=2), encoding="utf-8")

    # 2. Run via CLI
    cli_out = tmp_path / "cli_output"
    cli_code = cli.main([str(ir_file), "--output", str(cli_out), "--confirm-cad"])
    assert cli_code == 0
    cli_step_file = cli_out / "model.step"
    assert cli_step_file.is_file()
    cli_step_bytes = cli_step_file.read_bytes()
    cli_step_sha = hashlib.sha256(cli_step_bytes).hexdigest()

    # 3. Run via REST API
    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {token}"}) as client:
        proj_resp = client.post("/api/v1/projects", json={"name": "Parity Project"})
        assert proj_resp.status_code == 201
        pid = proj_resp.json()["id"]

        rest_resp = client.post(f"/api/v1/projects/{pid}/cad/compile", json={"cad_ir": SAMPLE_CAD_IR, "expected_revision": 0})
        assert rest_resp.status_code == 201, rest_resp.text
        rest_data = rest_resp.json()
        assert "candidate_id" in rest_data
        rest_cand_id = rest_data["candidate_id"]

        art_resp = client.get(f"/api/v1/projects/{pid}/artifacts/{rest_data['artifacts']['model.step']['id']}")
        assert art_resp.status_code == 200
        rest_step_bytes = art_resp.content
        rest_step_sha = hashlib.sha256(rest_step_bytes).hexdigest()

    # 4. Run via MCP
    store = app.state.project_store
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    mcp_res = mcp_server.cad_compile_ir(pid, SAMPLE_CAD_IR)
    assert mcp_res["status"] == "COMPILED"
    mcp_cand_id = mcp_res["candidate_id"]

    with store.connect() as c:
        mcp_row = c.execute(
            "SELECT relative_path FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.step'",
            (pid, mcp_cand_id),
        ).fetchone()
        assert mcp_row is not None
        mcp_step_file = store.path(pid, mcp_row["relative_path"])
        mcp_step_bytes = mcp_step_file.read_bytes()
        mcp_step_sha = hashlib.sha256(mcp_step_bytes).hexdigest()

    # 5. Parity Assertions: bit-for-bit identity across CLI, REST, and MCP
    assert cli_step_sha == rest_step_sha == mcp_step_sha, (
        f"Mismatch in STEP SHA256: CLI={cli_step_sha}, REST={rest_step_sha}, MCP={mcp_step_sha}"
    )
    assert cli_step_bytes == rest_step_bytes == mcp_step_bytes
    assert len(cli_step_bytes) > 0
