"""Tests for unified release manifest, release channel policy, and desktop lifecycle (S2C-420, S2C-421, S2C-430)."""
from __future__ import annotations

from pathlib import Path
import pytest
from scan2cad_recovery.release_manifest import (
    get_release_manifest,
    validate_channel_policy,
    format_about_summary,
    redact_sensitive_tokens,
    PRODUCT_VERSION,
    ENGINE_VERSION,
    SCHEMA_VERSION,
)
from scan2cad_recovery.release_gate import evaluate
pytestmark = [pytest.mark.integration, pytest.mark.e2e, pytest.mark.slow]

ROOT = Path(__file__).resolve().parents[1]


def test_unified_release_manifest_contract() -> None:
    """Verify manifest schema version, product version, engine version, and channel defaults (S2C-421)."""
    manifest = get_release_manifest(ROOT)
    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest["schema_version"] == 1
    assert manifest["product_name"] == "Scan2CAD Studio"
    assert manifest["product_version"] == PRODUCT_VERSION
    assert manifest["product_version"] == "1.0.0"
    assert manifest["engine_version"] == ENGINE_VERSION
    assert manifest["engine_version"] == "0.6.0"
    build_sha = manifest["build_sha"]
    assert isinstance(build_sha, str)
    assert len(build_sha) >= 7
    assert manifest["channel"] in ("alpha", "beta", "stable")
    assert manifest["product_status"] in ("SOURCE_PREVIEW_NOT_RELEASED", "BETA_NON_CERTIFIED", "METROLOGY_CERTIFIED")
    assert manifest["metrology_status"] in ("UNVERIFIED", "HASH_LINKED", "METROLOGY_CERTIFIED")
    assert "release_channel_policy" in manifest


def test_release_channel_policy_enforcement() -> None:
    """S2C-430: Stable channel requires metrology certification; beta allows BETA_NON_CERTIFIED."""
    # Beta channel with UNVERIFIED metrology: allowed as BETA_NON_CERTIFIED
    beta_manifest = get_release_manifest(ROOT, channel_override="beta")
    ok, reason = validate_channel_policy(beta_manifest)
    assert ok is True
    assert reason == "POLICY_COMPLIANT"

    # Stable channel with UNVERIFIED metrology: strictly forbidden
    stable_manifest = get_release_manifest(ROOT, channel_override="stable")
    ok, reason = validate_channel_policy(stable_manifest)
    assert ok is False
    assert reason == "STABLE_REQUIRES_METROLOGY_CERTIFICATION"

    # Cannot claim METROLOGY_CERTIFIED when metrology is UNVERIFIED
    forged_manifest = dict(beta_manifest, product_status="METROLOGY_CERTIFIED", metrology_status="UNVERIFIED")
    ok, reason = validate_channel_policy(forged_manifest)
    assert ok is False
    assert reason == "UNAUTHORIZED_METROLOGY_CLAIM"


def test_format_about_summary() -> None:
    """Verify localized Czech About summary."""
    manifest = get_release_manifest(ROOT, channel_override="beta")
    summary = format_about_summary(manifest)
    assert "Scan2CAD Studio v1.0.0" in summary
    assert "Jádro 0.6.0" in summary
    assert "Beta" in summary
    assert "Build commit:" in summary


def test_token_redaction() -> None:
    """S2C-420, S2C-431: Ensure sensitive tokens and keys are redacted from logs."""
    raw = (
        "Server started with --token release-acceptance-token-1234567890abcdef\n"
        "Authorization: Bearer secret-auth-token-9876543210fedcba\n"
        '{"status": "ok", "session_token": "super-secret-key-1122334455"}\n'
        "token=abcdef0123456789abcdef0123456789"
    )
    redacted = redact_sensitive_tokens(raw)
    assert "1234567890abcdef" not in redacted
    assert "9876543210fedcba" not in redacted
    assert "super-secret-key" not in redacted
    assert "[redacted]" in redacted


def test_release_gate_includes_manifest_and_channel_policy() -> None:
    """Verify release gate evaluate() includes manifest and channel policy."""
    report = evaluate(ROOT)
    assert "release_manifest" in report
    manifest = report["release_manifest"]
    assert manifest["product_version"] == "1.0.0"
    assert manifest["engine_version"] == "0.6.0"
    assert "release_channel_policy" in report


def test_api_version_and_manifest_endpoints(tmp_path: Path) -> None:
    """Verify REST API returns unified manifest data matching contract."""
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    token = "test-token-12345678-abcdef012345"
    app = create_app(tmp_path, token)
    client = TestClient(app, base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}

    for path in ("/version", "/manifest", "/about"):
        assert client.get(path, headers=headers).status_code == 404
        assert client.get(f"/api/v1{path}").status_code == 401

    # /api/v1/version
    resp = client.get("/api/v1/version", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["product_version"] == "1.0.0"
    assert data["engine_version"] == "0.6.0"
    assert "version" not in data
    assert "product_status" in data
    assert "release_manifest" in data

    # /api/v1/manifest
    resp_m = client.get("/api/v1/manifest", headers=headers)
    assert resp_m.status_code == 200
    manifest = resp_m.json()
    assert manifest["product_version"] == "1.0.0"
    assert manifest["schema_version"] == 1

    # /api/v1/about
    resp_a = client.get("/api/v1/about", headers=headers)
    assert resp_a.status_code == 200
    about_data = resp_a.json()
    assert "Scan2CAD Studio" in about_data["summary"]
