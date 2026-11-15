import json
import os
from pathlib import Path
import sys

import anyio
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from scan2cad_recovery.data_paths import default_data_dir, resolve_data_dir
from scan2cad_recovery.api import create_app
from scan2cad_recovery.opencode_bridge import (
    ensure_antigravity_mcp_registered,
    ensure_opencode_mcp_registered,
)
import pytest
pytestmark = pytest.mark.integration


def test_shared_default_uses_environment_then_per_user_path(monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("SCAN2CAD_DATA_DIR", raising=False)
    assert default_data_dir() == (home / ".scan2cad-recovery").resolve()

    configured = tmp_path / "shared-data"
    monkeypatch.setenv("SCAN2CAD_DATA_DIR", str(configured))
    assert default_data_dir() == configured.resolve()
    assert resolve_data_dir() == configured.resolve()


def test_explicit_data_directory_overrides_shared_default(monkeypatch, tmp_path):
    monkeypatch.setenv("SCAN2CAD_DATA_DIR", str(tmp_path / "environment"))
    explicit = tmp_path / "explicit"
    assert resolve_data_dir(explicit) == explicit.resolve()


def test_mcp_registrations_default_to_studio_data_directory(monkeypatch, tmp_path):
    configured = tmp_path / "shared-data"
    monkeypatch.setenv("SCAN2CAD_DATA_DIR", str(configured))

    opencode_root = tmp_path / "opencode"
    opencode_root.mkdir()
    opencode = ensure_opencode_mcp_registered(opencode_root)
    config = json.loads((opencode_root / "opencode.json").read_text(encoding="utf-8"))
    server = config["mcp"]["servers"]["scan2cad"]
    assert Path(opencode["data_dir"]) == configured.resolve()
    assert Path(server["command"][-1]) == configured.resolve()
    assert Path(server["environment"]["SCAN2CAD_DATA_DIR"]) == configured.resolve()

    antigravity_root = tmp_path / "antigravity"
    antigravity = ensure_antigravity_mcp_registered(antigravity_root)
    antigravity_config = json.loads(
        (antigravity_root / ".gemini" / "antigravity" / "mcp.json").read_text(encoding="utf-8")
    )
    server = antigravity_config["mcpServers"]["scan2cad"]
    assert Path(server["args"][-1]) == configured.resolve()
    assert Path(server["env"]["SCAN2CAD_DATA_DIR"]) == configured.resolve()
    assert antigravity["status"] == "CONFIG_WRITTEN_NOT_VERIFIED"


def test_project_created_in_studio_is_visible_through_stdio_mcp(monkeypatch, tmp_path):
    configured = tmp_path / "shared-data"
    monkeypatch.setenv("SCAN2CAD_DATA_DIR", str(configured))
    token = "S" * 48
    app = create_app(resolve_data_dir(), token=token)

    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {token}"}) as client:
        created = client.post("/api/v1/projects", json={"name": "Shared project"})
        assert created.status_code == 201, created.text
        project_id = created.json()["id"]

    async def inspect_project():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server"],
            env=dict(os.environ),
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                result = await session.call_tool(
                    "project_get_context", {"project_id": project_id}
                )
                assert not result.isError
                context = json.loads(result.content[0].text)
                assert context["status"] == "OK"
                assert context["project"]["id"] == project_id

    anyio.run(inspect_project)
