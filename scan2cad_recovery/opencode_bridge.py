"""OpenCode and ConPTY integration bridge (§33).

Generates and registers Scan2CAD Studio MCP server into OpenCode configuration,
and validates executable presence, permissions, and tool contracts.
"""

from __future__ import annotations
import argparse, json, os, platform, shutil, subprocess, sys, tempfile
from pathlib import Path
from typing import TypeAlias
from .data_paths import default_data_dir

JsonValue: TypeAlias = (
    str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
)
JsonObject: TypeAlias = dict[str, JsonValue]


def find_opencode() -> str | None:
    found = shutil.which("opencode")
    if found:
        return found
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs/OpenCode-LocalAIHub/2.2.5/opencode.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/OpenCode/opencode.exe",
        Path("C:/Program Files/OpenCode/opencode.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def get_opencode_config_path() -> Path:
    config_dir = Path(os.environ.get("USERPROFILE", ".")) / ".config" / "opencode"
    return config_dir / "opencode.json"


def _write_config_entry(path: Path, section: tuple[str, ...], entry: JsonObject) -> None:
    """Fail closed on invalid files and existing, different server settings."""
    if path.is_symlink():
        raise ValueError("CONFIG_SYMLINK_NOT_SUPPORTED")
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("INVALID_EXISTING_CONFIG") from exc
    else:
        config = {}
    if not isinstance(config, dict):
        raise ValueError("INVALID_EXISTING_CONFIG")
    node = config
    for key in section:
        node = node.setdefault(key, {})
        if not isinstance(node, dict):
            raise ValueError("INVALID_EXISTING_CONFIG")
    if "scan2cad" in node:
        if node["scan2cad"] != entry:
            raise ValueError("EXISTING_SCAN2CAD_CONFIG")
        return
    node["scan2cad"] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as temp:
            temp_name = temp.name
            temp.write(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def ensure_opencode_mcp_registered(
    workspace_root: Path, data_dir: Path | None = None
) -> JsonObject:
    """Write a project-local proposal; do not change global configuration."""
    data_path = (data_dir or default_data_dir()).resolve()
    python_exe = sys.executable

    mcp_config: JsonObject = {
        "type": "local",
        "command": [
            python_exe,
            "-m",
            "scan2cad_recovery.mcp_server",
            "--data-dir",
            str(data_path),
        ],
        "cwd": str(workspace_root.resolve()),
        "environment": {
            "SCAN2CAD_DATA_DIR": str(data_path),
            "PYTHONPATH": str(workspace_root.resolve()),
        },
        "codemode": False,
    }

    # 1. Project local opencode.json
    local_cfg_path = workspace_root / "opencode.json"
    _write_config_entry(local_cfg_path, ("mcp", "servers"), mcp_config)

    return {
        "status": "CONFIG_WRITTEN_NOT_VERIFIED",
        "local_config": str(local_cfg_path),
        "global_config": None,
        "server_name": "scan2cad",
        "data_dir": str(data_path),
    }


def verify_opencode_integration(workspace_root: Path) -> JsonObject:
    """Report executable presence without modifying or claiming client setup."""
    exe = find_opencode()
    return {
        "status": "NOT_VERIFIED",
        "opencode_executable": exe,
        "conpty_supported": platform.system() == "Windows",
        "mcp_server_registered": None,
        "client_connection": "NOT_CHECKED",
    }


def ensure_antigravity_mcp_registered(
    workspace_root: Path, data_dir: Path | None = None
) -> JsonObject:
    """Register scan2cad MCP server for Google Antigravity / Gemini."""
    data_path = (data_dir or default_data_dir()).resolve()
    python_exe = sys.executable

    mcp_entry: JsonObject = {
        "command": python_exe,
        "args": [
            "-m",
            "scan2cad_recovery.mcp_server",
            "--data-dir",
            str(data_path),
        ],
        "env": {
            "SCAN2CAD_DATA_DIR": str(data_path),
            "PYTHONPATH": str(workspace_root.resolve()),
        },
    }

    # 1. Project local .gemini/antigravity/mcp.json
    local_dir = workspace_root / ".gemini" / "antigravity"
    local_file = local_dir / "mcp.json"
    _write_config_entry(local_file, ("mcpServers",), mcp_entry)

    return {
        "status": "CONFIG_WRITTEN_NOT_VERIFIED",
        "agent": "Antigravity",
        "config_path": str(local_file),
        "server_name": "scan2cad",
    }


def ensure_codex_mcp_registered(
    workspace_root: Path, data_dir: Path | None = None
) -> JsonObject:
    """Return connection parameters without writing an unsupported config file."""
    data_path = (data_dir or (workspace_root / ".local-workspace")).resolve()
    return {
        "status": "MANUAL_SETUP_REQUIRED",
        "agent": "Codex",
        "server_name": "scan2cad",
        "command": sys.executable,
        "args": ["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_path)],
        "env": {
            "SCAN2CAD_DATA_DIR": str(data_path),
            "PYTHONPATH": str(workspace_root.resolve()),
        },
    }


def verify_agent_integration(workspace_root: Path) -> JsonObject:
    """Read-only report; installed client configuration is not runtime proof."""
    opencode_status = verify_opencode_integration(workspace_root)
    return {
        "status": "NOT_VERIFIED",
        "antigravity": {"status": "NOT_CHECKED"},
        "codex": {"status": "NOT_CHECKED"},
        "opencode": opencode_status,
        "tools_count": None,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Scan2CAD OpenCode Bridge")
    p.add_argument(
        "--verify",
        action="store_true",
        help="Report integration status without changing configuration",
    )
    p.add_argument("--root", type=Path, default=Path.cwd())
    args = p.parse_args()
    report = verify_opencode_integration(args.root)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
