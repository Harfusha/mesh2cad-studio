"""Tests for documentation contract, data privacy audit, and localized error copy (S2C-429, S2C-431, S2C-433)."""
from __future__ import annotations

import ast
from collections import Counter
import re
from pathlib import Path
import subprocess
import pytest

from scan2cad_recovery.release_manifest import PRODUCT_VERSION, ENGINE_VERSION
from scripts.audit_data_privacy import audit_git_tracked_files
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def test_readme_documentation_contract_and_links():
    """S2C-433: Validate canonical README structure, version consistency, and relative links."""
    readme_path = ROOT / "README.md"
    assert readme_path.is_file(), "README.md is missing!"
    content = readme_path.read_text(encoding="utf-8")

    # 1. Version consistency
    assert f"Verze produktu:** {PRODUCT_VERSION}" in content
    assert f"Jádro engine:** {ENGINE_VERSION}" in content
    assert "BETA_NON_CERTIFIED" in content

    # 2. Required sections
    assert "## Rychlá instalace a spuštění" in content
    assert "## První model ve třech krocích" in content
    assert "## Podporované formáty a standardy" in content
    assert "## Bezpečnost dat a offline politika" in content
    assert "## Použití přes MCP (Model Context Protocol)" in content
    assert "## Řešení potíží (Troubleshooting)" in content

    # 3. Relative markdown link existence check
    link_pattern = re.compile(r"\[([^\]]+)\]\((docs/[^\)]+)\)")
    matches = link_pattern.findall(content)
    assert len(matches) >= 3, "Expected at least 3 documentation links in README"
    for label, rel_link in matches:
        target = ROOT / rel_link
        assert target.is_file(), f"Broken documentation link in README: {rel_link} (label: {label})"


def test_mcp_documentation_inventory_matches_registered_tools():
    """Keep the documented tool catalog aligned without loading the MCP runtime."""
    source = ast.parse(
        (ROOT / "scan2cad_recovery" / "mcp_server.py").read_text(encoding="utf-8")
    )
    registered_tools = []
    for node in ast.walk(source):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator, ast.Call) else decorator
            if not (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "mcp"
                and target.attr == "tool"
            ):
                continue
            tool_name = node.name
            if isinstance(decorator, ast.Call):
                explicit_names = [
                    keyword.value for keyword in decorator.keywords if keyword.arg == "name"
                ]
                if decorator.args:
                    explicit_names.insert(0, decorator.args[0])
                assert len(explicit_names) <= 1, f"Ambiguous MCP tool name: {node.name}"
                if explicit_names:
                    explicit_name = ast.literal_eval(explicit_names[0])
                    if explicit_name is not None:
                        assert isinstance(explicit_name, str) and explicit_name
                        tool_name = explicit_name
            registered_tools.append(tool_name)
    assert registered_tools, "No MCP tool registrations found in source"

    content = (ROOT / "docs" / "MCP_CAPABILITY_MATRIX.md").read_text(encoding="utf-8")
    inventory = re.search(
        r"^## Registered tool inventory\s*\n(.*?)(?=^## |\Z)",
        content,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert inventory is not None, "MCP reference is missing its registered tool inventory"
    documented_tools = []
    for line in inventory.group(1).splitlines():
        if not line.startswith("|"):
            continue
        columns = line.strip().strip("|").split("|")
        assert len(columns) == 3, f"Malformed MCP inventory row: {line}"
        # The behavior column may mention another tool; only the catalog column counts.
        documented_tools.extend(re.findall(r"`([^`]+)`", columns[1]))

    duplicates = sorted(name for name, count in Counter(documented_tools).items() if count > 1)
    assert not duplicates, f"MCP tools listed more than once: {duplicates}"
    assert Counter(documented_tools) == Counter(registered_tools), (
        f"Missing tools: {sorted(set(registered_tools) - set(documented_tools))}; "
        f"unknown tools: {sorted(set(documented_tools) - set(registered_tools))}"
    )


def test_data_privacy_and_security_audit():
    """S2C-431: Repository has no detected credential or oversized-file findings."""
    report = audit_git_tracked_files(ROOT)
    assert report["status"] == "PASS"
    assert len(report["violations"]) == 0
    assert len(report["missing_gitignore_rules"]) == 0
    assert report["privacy_compliance"]["no_raw_user_scans_in_git"] is True
    assert report["privacy_compliance"]["no_detected_credentials"] is True
    assert report["privacy_compliance"]["gitignore_comprehensive"] is True


def test_data_privacy_audit_fails_on_large_tracked_file(tmp_path):
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text(
        ".env\n*.log\nreports/\ndist/\ntarget/\n*.s2cbak\n", encoding="utf-8"
    )
    oversized = tmp_path / "raw-scan.bin"
    with oversized.open("wb") as output:
        output.seek(10 * 1024 * 1024)
        output.write(b"x")
    subprocess.run(["git", "add", "raw-scan.bin"], cwd=tmp_path, check=True)

    report = audit_git_tracked_files(tmp_path)

    assert report["status"] == "FAIL"
    assert report["privacy_compliance"]["no_raw_user_scans_in_git"] is False


def test_data_privacy_audit_rejects_comment_only_gitignore_rules(tmp_path):
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text(
        "# .env\n# *.log\n# reports/\n# dist/\n# target/\n# *.s2cbak\n",
        encoding="utf-8",
    )
    (tmp_path / ".git" / "info" / "exclude").write_text(
        ".env\n*.log\nreports/\ndist/\ntarget/\n*.s2cbak\n", encoding="utf-8"
    )

    report = audit_git_tracked_files(tmp_path)

    assert report["status"] == "FAIL"
    assert report["missing_gitignore_rules"] == [
        ".env", "*.log", "reports/", "dist/", "target/", "*.s2cbak"
    ]


def test_data_privacy_audit_detects_known_token_formats_without_disclosing_value(tmp_path):
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text(
        ".env\n*.log\nreports/\ndist/\ntarget/\n*.s2cbak\n", encoding="utf-8"
    )
    credential = "AKIA" + "0123456789ABCDEF"
    (tmp_path / "credential.txt").write_text(credential, encoding="utf-8")
    subprocess.run(["git", "add", "credential.txt"], cwd=tmp_path, check=True)

    report = audit_git_tracked_files(tmp_path)

    assert report["status"] == "FAIL"
    assert report["credential_content_findings"] == ["credential.txt"]
    assert credential not in str(report)


def test_localized_czech_error_copy_codes():
    """S2C-429: Localized error copy contains user-friendly Czech messages for key scenarios."""
    error_copy_path = ROOT / "web" / "app" / "error-copy.mts"
    assert error_copy_path.is_file()
    content = error_copy_path.read_text(encoding="utf-8")

    # Verify key error codes are mapped to clear Czech messages
    required_codes = [
        "MISSING_SCALE",
        "UNKNOWN_GEOMETRY",
        "UNITS_NOT_DECLARED",
        "PHOTO_REVIEW_REQUIRED",
        "POSE_CONFIRMATION_REQUIRED",
        "MODEL_IDENTITY_MISMATCH",
        "CALIBRATION_CONFIRMATION_REQUIRED",
        "OPEN_SURFACE",
        "INVALID_GEOMETRY",
    ]
    for code in required_codes:
        assert re.search(rf"\bget\s+{re.escape(code)}\s*\(\s*\)\s*\{{\s*return\s+t\(", content), (
            f"Missing localized error message mapping for {code}"
        )
