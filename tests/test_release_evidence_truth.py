"""Tests for release evidence truth, receipt distinction, and offline network gating (§S2C-403, §S2C-404, §S2C-405, §S2C-415, §S2C-416)."""
import hashlib
from pathlib import Path
import json
import base64
import pytest
from scan2cad_recovery import release_gate
pytestmark = pytest.mark.slow

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_r03_fake_server_cad_failure_fails_offline_cad_e2e(tmp_path):
    """R-03: Server returning 200 on health/version but failing CAD operations must NOT pass OFFLINE_CAD_E2E."""
    from scripts import verify_windows_release_receipts as vwr

    receipt = {
        "schema_version": 1,
        "status": "PASS",
        "workflow_level": "BACKEND_STARTUP_SMOKE",
        "workflow_passed": True,
        "e2e_cad_passed": False,
        "loopback_only": True,
        "external_network_connections": 0,
    }
    # release gate must NOT consider offline_verified when only smoke passed but CAD failed
    assert not release_gate._is_offline_cad_verified(receipt), (
        "release_gate must reject offline verification if e2e_cad_passed is not True"
    )


def test_r04_unauthenticated_receipt_tampering_rejected_by_trusted_gate(tmp_path):
    """R-04: Receipt with modified log and recalculated SHA without trusted signature fails trusted gate."""
    receipt_file = tmp_path / "offline_acceptance.json"
    evidence_file = tmp_path / "offline.log"
    installer_file = tmp_path / "installer.exe"
    installer_file.write_bytes(b"dummy-installer-binary")

    evidence_file.write_text("tampered log content", encoding="utf-8")
    import hashlib
    log_sha = hashlib.sha256(b"tampered log content").hexdigest()
    inst_sha = hashlib.sha256(b"dummy-installer-binary").hexdigest()

    receipt_data = {
        "schema_version": 1,
        "status": "PASS",
        "installer_sha256": inst_sha,
        "workflow_passed": True,
        "e2e_cad_passed": True,
        "evidence_path": str(evidence_file.relative_to(tmp_path)),
        "evidence_sha256": log_sha,
    }
    receipt_file.write_text(json.dumps(receipt_data), encoding="utf-8")

    # In strict/trusted mode with a public key configured, missing or invalid signature fails
    fake_key = "a" * 64
    res = release_gate._verified_release_receipt(
        tmp_path, str(receipt_file.relative_to(tmp_path)), installer_file, require_signature=True, trusted_key_hex=fake_key
    )
    assert res is None, "Tampered receipt without valid Ed25519 signature must be rejected"


def test_r05_dev_host_with_python_cannot_claim_clean_vm():
    """R-05: Receipt generated on dev host (with Python present) must have receipt_kind SELF_REPORTED_HOST_SMOKE."""
    from scripts import verify_windows_release_receipts as vwr

    kind = vwr.detect_environment_kind()
    assert kind in ("SELF_REPORTED_HOST_SMOKE", "HOST_INSTALL_SMOKE"), (
        f"Environment on dev host must be detected as host smoke, got {kind}"
    )


def test_r07_wildcard_listening_fails_network_check():
    """R-07: Server listening on 0.0.0.0 or external address must fail network check."""
    from scripts import verify_windows_release_receipts as vwr

    sample_netstat_wildcard = (
        "  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING       12345\n"
        "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       12345\n"
    )
    is_safe, count, reasons = vwr.inspect_netstat_lines(sample_netstat_wildcard, target_pid=12345)
    assert not is_safe, "0.0.0.0 wildcard listening must be flagged unsafe"
    assert any("0.0.0.0" in r for r in reasons)


def test_s2c_415_nonblocking_stream_reader():
    """S2C-415: StreamReader must time out without blocking indefinitely on incomplete lines."""
    from scripts import verify_windows_release_receipts as vwr
    import io

    class SlowPipe:
        def readline(self):
            import time
            time.sleep(2.0)
            return "line\n"

    reader = vwr.NonBlockingLineReader(SlowPipe())
    line = reader.readline(timeout=0.2)
    assert line is None, "LineReader must return None on timeout rather than blocking indefinitely"
    reader.stop()


def test_audit5_v1_or_incomplete_offline_receipt_is_not_release_evidence():
    from scan2cad_recovery.release_gate import _is_offline_cad_verified
    valid = {
        "schema_version": 2, "status": "PASS", "workflow_level": "OFFLINE_CAD_E2E",
        "workflow_passed": True, "e2e_cad_passed": True,
        "loopback_only": True, "external_network_connections": 0,
        "backend_process_tree_shutdown": True,
        "pytorch_import_passed": True, "gpu_operation_passed": True,
    }
    assert _is_offline_cad_verified(valid)
    for field in valid:
        corrupted = dict(valid)
        corrupted.pop(field)
        assert not _is_offline_cad_verified(corrupted), field
    stale = dict(valid, schema_version=1)
    assert not _is_offline_cad_verified(stale)
    smoke = dict(valid, workflow_level="BACKEND_STARTUP_SMOKE")
    assert not _is_offline_cad_verified(smoke)
    assert not _is_offline_cad_verified({**valid, "gpu_operation_passed": False})


def test_packaged_runtime_receipt_requires_torch_and_gpu_capabilities():
    from scripts.verify_windows_release_receipts import packaged_runtime_capabilities

    assert packaged_runtime_capabilities({"capabilities": {
        "smart_reconstruction": True, "smart_gpu_reconstruction": True,
    }}) == {"pytorch_import_passed": True, "gpu_operation_passed": True}
    assert packaged_runtime_capabilities({"capabilities": {
        "smart_reconstruction": False, "smart_gpu_reconstruction": False,
    }}) == {"pytorch_import_passed": False, "gpu_operation_passed": False}


def test_audit5_unidentified_build_does_not_have_invented_sha(tmp_path, monkeypatch):
    from scan2cad_recovery import runtime_identity
    from scan2cad_recovery.release_manifest import get_build_sha
    monkeypatch.delenv("SCAN2CAD_BUILD_SHA", raising=False)
    monkeypatch.setattr(runtime_identity, "_build_metadata", lambda: {})
    assert get_build_sha(tmp_path) is None


def test_installer_digest_requires_current_release_manifest(tmp_path, monkeypatch):
    from scan2cad_recovery.release_manifest import get_installer_sha256
    path = tmp_path / "src-tauri/target/release/bundle/nsis/custom-release-artifact.exe"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"real installer bytes")
    path.with_name(path.name + ".sha256").write_text("a" * 64, encoding="utf-8")
    monkeypatch.delenv("SCAN2CAD_INSTALLER_SHA256", raising=False)
    assert get_installer_sha256(tmp_path) is None
    (path.parent / "installer-release-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "installer": {
            "file": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        },
    }), encoding="utf-8")
    assert get_installer_sha256(tmp_path) == hashlib.sha256(b"real installer bytes").hexdigest()
