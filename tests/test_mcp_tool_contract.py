from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def test_mcp_public_tool_names_schemas_and_descriptions_are_stable() -> None:
    from scan2cad_recovery import mcp_server

    tools = asyncio.run(mcp_server.mcp.list_tools())
    actual = [
        {
            "name": tool.name,
            "inputSchema": tool.inputSchema,
            "description": tool.description,
        }
        for tool in tools
    ]
    names = [tool["name"] for tool in actual]

    assert len(names) == 90
    assert len(set(names)) == len(names)
    expected = json.loads(
        (ROOT / "tests" / "fixtures" / "mcp_tool_contract.json").read_text(
            encoding="utf-8"
        )
    )
    assert actual == expected
