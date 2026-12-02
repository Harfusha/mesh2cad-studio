from __future__ import annotations

import base64
import hashlib
import json
import importlib

import pytest

from scan2cad_recovery import release_gate
from scan2cad_recovery import release_manifest

pytestmark = pytest.mark.unit


def test_contained_file_requires_existing_file_inside_root(tmp_path) -> None:
    inside = tmp_path / "evidence.json"
    inside.write_text("{}", encoding="utf-8")
    outside = tmp_path.parent / f"{tmp_path.name}-outside.json"
    outside.write_text("{}", encoding="utf-8")

    assert release_gate._contained_file(tmp_path, "evidence.json") == inside
    assert release_gate._contained_file(tmp_path, "missing.json") is None
    assert release_gate._contained_file(tmp_path, "nested") is None
    assert release_gate._contained_file(tmp_path, str(outside)) is None
    assert release_gate._contained_file(tmp_path, "") is None
    assert release_gate._contained_file(tmp_path, None) is None


def test_matches_sha256_handles_missing_files_bad_inputs_and_case(tmp_path) -> None:
    evidence = tmp_path / "evidence.bin"
    evidence.write_bytes(b"trusted evidence")
    digest = hashlib.sha256(b"trusted evidence").hexdigest()

    assert release_gate._matches_sha256(evidence, digest)
    assert release_gate._matches_sha256(evidence, digest.upper())
    assert not release_gate._matches_sha256(None, digest)
    assert not release_gate._matches_sha256(evidence, None)
    assert not release_gate._matches_sha256(evidence, "0" * 63)
    assert not release_gate._matches_sha256(evidence, "0" * 64)


def test_installer_lookups_follow_the_selected_cargo_target_without_cross_mix(
    tmp_path, monkeypatch
) -> None:
    targets = (tmp_path / "target-a", tmp_path / "target-b")
    digests = []
    for index, target in enumerate(targets):
        bundle = target / "release" / "bundle" / "nsis"
        bundle.mkdir(parents=True)
        installer = bundle / f"installer-{index}.exe"
        installer.write_bytes(f"installer-{index}".encode())
        digest = hashlib.sha256(installer.read_bytes()).hexdigest()
        (bundle / "installer-release-manifest.json").write_text(
            json.dumps({"schema_version": 1, "installer": {
                "file": installer.name, "size_bytes": installer.stat().st_size,
                "sha256": digest,
            }}), encoding="utf-8"
        )
        digests.append(digest)

    from scripts import verify_windows_release_receipts

    for target, expected_digest in zip(targets, digests, strict=True):
        monkeypatch.setenv("CARGO_TARGET_DIR", str(target))
        bundle = release_manifest.get_installer_bundle_dir(tmp_path)
        assert release_manifest.get_installer_sha256(tmp_path) == expected_digest
        assert release_gate._installer_from_manifest(tmp_path) == (
            bundle / f"installer-{targets.index(target)}.exe"
        )
        importlib.reload(verify_windows_release_receipts)
        assert verify_windows_release_receipts.BUNDLE_DIR == bundle


def test_clean_install_receipt_requires_every_lifecycle_signal() -> None:
    receipt = {
        "clean_environment": True,
        "installed": True,
        "launched": True,
        "shutdown": True,
        "desktop_lifecycle_passed": True,
        "desktop_restart_passed": True,
        "desktop_project_persistence_passed": True,
        "pytorch_import_passed": True,
        "gpu_operation_passed": True,
    }

    assert release_gate._is_clean_install_verified(receipt, True)
    assert not release_gate._is_clean_install_verified(receipt, False)
    assert not release_gate._is_clean_install_verified(None, True)
    for key in receipt:
        incomplete = dict(receipt)
        incomplete[key] = False
        assert not release_gate._is_clean_install_verified(incomplete, True), key


def test_physical_manifest_signature_rejects_missing_or_malformed_trust_anchor(
    tmp_path, monkeypatch
) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")

    monkeypatch.delenv("SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", raising=False)
    assert not release_gate._trusted_physical_manifest_signature(manifest)
    monkeypatch.setenv("SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", "x" * 64)
    assert not release_gate._trusted_physical_manifest_signature(manifest)


def test_physical_manifest_signature_verifies_exact_bytes_and_rejects_tampering(
    tmp_path, monkeypatch
) -> None:
    serialization = pytest.importorskip("cryptography.hazmat.primitives.serialization")
    ed25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    manifest = tmp_path / "manifest.json"
    payload = b'{"dataset_class":"real-measured-independent"}\n'
    manifest.write_bytes(payload)
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    signature = private_key.sign(payload)
    (tmp_path / "manifest.json.sig").write_bytes(base64.b64encode(signature))
    monkeypatch.setenv(
        "SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", public_key.hex()
    )

    assert release_gate._trusted_physical_manifest_signature(manifest)
    manifest.write_bytes(payload + b"tampered")
    assert not release_gate._trusted_physical_manifest_signature(manifest)


def test_verified_release_receipt_requires_contained_hash_linked_evidence(
    tmp_path,
) -> None:
    installer = tmp_path / "installer.exe"
    evidence = tmp_path / "install.log"
    receipt_path = tmp_path / "receipt.json"
    installer.write_bytes(b"installer")
    evidence.write_bytes(b"clean install evidence")
    receipt = {
        "schema_version": 2,
        "status": "PASS",
        "installer_sha256": hashlib.sha256(installer.read_bytes()).hexdigest(),
        "evidence_path": evidence.name,
        "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
    }
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    assert (
        release_gate._verified_release_receipt(tmp_path, receipt_path.name, installer)
        == receipt
    )
    assert (
        release_gate._verified_release_receipt(tmp_path, "../receipt.json", installer)
        is None
    )
    assert (
        release_gate._verified_release_receipt(
            tmp_path, receipt_path.name, installer, require_signature=True
        )
        is None
    )

    evidence.write_bytes(b"modified")
    assert (
        release_gate._verified_release_receipt(tmp_path, receipt_path.name, installer)
        is None
    )


def test_release_gate_cli_refuses_overwrite_unless_explicit_and_writes_json(
    tmp_path, monkeypatch, capsys
) -> None:
    output = tmp_path / "report.json"
    monkeypatch.setattr(
        release_gate,
        "evaluate",
        lambda _root: {"status": "BLOCKED", "gates": {"GATE_1": {"status": "BLOCKED"}}},
    )

    assert release_gate.main(["--output", str(output)]) == 2
    assert json.loads(output.read_text(encoding="utf-8")) == {
        "status": "BLOCKED",
        "gates": {"GATE_1": {"status": "BLOCKED"}},
    }
    assert "BLOCKED" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        release_gate.main(["--output", str(output)])
    assert release_gate.main(["--output", str(output), "--overwrite"]) == 2


def test_release_gate_cli_returns_zero_only_for_released_status(
    tmp_path, monkeypatch
) -> None:
    output = tmp_path / "released.json"
    monkeypatch.setattr(
        release_gate,
        "evaluate",
        lambda _root: {"status": "RELEASED", "gates": {}},
    )

    assert release_gate.main(["--output", str(output)]) == 0
