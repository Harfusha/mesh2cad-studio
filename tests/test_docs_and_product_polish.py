"""Tests for documentation contract, data privacy audit, and localized error copy (S2C-429, S2C-431, S2C-433)."""
from __future__ import annotations

import re
from pathlib import Path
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
    assert "## Prvních pět kroků pro uživatele" in content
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


def test_data_privacy_and_security_audit():
    """S2C-431: Repository contains no credentials, large raw scans, or unredacted secrets."""
    report = audit_git_tracked_files(ROOT)
    assert report["status"] == "PASS"
    assert len(report["violations"]) == 0
    assert len(report["missing_gitignore_rules"]) == 0
    assert report["privacy_compliance"]["no_raw_user_scans_in_git"] is True
    assert report["privacy_compliance"]["no_personal_photos_or_tokens"] is True
    assert report["privacy_compliance"]["gitignore_comprehensive"] is True


def test_localized_czech_error_copy_codes():
    """S2C-429: Localized error copy contains user-friendly Czech messages for key scenarios."""
    error_copy_path = ROOT / "web" / "error-copy.js"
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
        assert f"{code}:" in content, f"Missing Czech error message mapping for {code}"
