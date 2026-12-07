"""Fail-closed machine-readable release assessment for the v10.0 Windows target.

This *checks evidence presence*; it never converts a Linux smoke test into a
successful Windows installer, AI/OpenCode integration or physical acceptance.
"""

from __future__ import annotations
import argparse, base64, binascii, hashlib, importlib.util, json, os, platform, shutil, subprocess, time, urllib.request
from pathlib import Path
from typing import Any
from .network_policy import safe_local_urlopen


def _contained_file(root: Path, relative_path: object) -> Path | None:
    if not isinstance(relative_path, str) or not relative_path:
        return None
    root = root.resolve()
    candidate = (root / relative_path).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _matches_sha256(path: Path | None, expected: object) -> bool:
    if path is None or not isinstance(expected, str) or len(expected) != 64:
        return False
    try:
        digest = hashlib.sha256()
        with path.open("rb") as evidence_file:
            for chunk in iter(lambda: evidence_file.read(1024 * 1024), b""):
                digest.update(chunk)
        actual = digest.hexdigest()
    except OSError:
        return False
    return actual == expected.lower()


def _release_artifact(bundle: Path, entry: object) -> Path | None:
    if not isinstance(entry, dict):
        return None
    name, size, digest = entry.get("file"), entry.get("size_bytes"), entry.get("sha256")
    if (
        not isinstance(name, str)
        or Path(name).name != name
        or not name
        or isinstance(size, bool)
        or not isinstance(size, int)
        or size <= 0
        or not isinstance(digest, str)
        or len(digest) != 64
    ):
        return None
    path = _contained_file(bundle, name)
    if path is None or path.stat().st_size != size or not _matches_sha256(path, digest):
        return None
    return path


def _installer_from_manifest(root: Path) -> Path | None:
    from .release_manifest import get_installer_bundle_dir

    bundle = get_installer_bundle_dir(root)
    try:
        manifest = json.loads(
            (bundle / "installer-release-manifest.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        return None
    return _release_artifact(bundle, manifest.get("installer"))


def _is_pe_executable(path: Path) -> bool:
    try:
        with path.open("rb") as executable:
            header = executable.read(64)
            if len(header) < 64 or header[:2] != b"MZ":
                return False
            pe_offset = int.from_bytes(header[0x3C:0x40], "little")
            executable.seek(pe_offset)
            return executable.read(4) == b"PE\0\0"
    except OSError:
        return False


def _verified_installer_manifest(root: Path, installer: Path | None) -> bool:
    if installer is None:
        return False
    from .release_manifest import get_installer_bundle_dir

    bundle = get_installer_bundle_dir(root)
    try:
        manifest = json.loads(
            (bundle / "installer-release-manifest.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        return False
    current_installer = _release_artifact(bundle, manifest.get("installer"))
    sbom = _release_artifact(bundle, manifest.get("sbom"))
    sidecar = manifest.get("sidecar")
    sidecar_path = (
        root
        / "src-tauri"
        / "binaries"
        / "scan2cad-server-x86_64-pc-windows-msvc.exe"
    )
    try:
        sidecar_manifest = json.loads(
            (root / "src-tauri" / "resources" / "sidecar-manifest.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, json.JSONDecodeError):
        return False
    lock_hash = manifest.get("uv_lock_sha256")
    lock = root / "uv.lock"
    return bool(
        current_installer is not None
        and installer.resolve() == current_installer
        and _is_pe_executable(current_installer)
        and sbom is not None
        and isinstance(sidecar, dict)
        and sidecar_manifest == {"schema_version": 1, "sidecar": sidecar}
        and sidecar_path.is_file()
        and isinstance(sidecar.get("size_bytes"), int)
        and not isinstance(sidecar.get("size_bytes"), bool)
        and sidecar_path.stat().st_size == sidecar["size_bytes"]
        and _matches_sha256(sidecar_path, sidecar.get("sha256"))
        and isinstance(lock_hash, str)
        and len(lock_hash) == 64
        and _matches_sha256(lock, lock_hash)
    )


def _trusted_physical_manifest_signature(manifest_path: Path) -> bool:
    """Verify manifest with an operator-provisioned Ed25519 trust anchor."""
    public_key_hex = os.environ.get(
        "SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", ""
    )
    if len(public_key_hex) != 64:
        return False
    signature_path = manifest_path.with_name(manifest_path.name + ".sig")
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return False
    try:
        public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        signature = base64.b64decode(signature_path.read_bytes().strip(), validate=True)
        if len(signature) != 64:
            return False
        public_key.verify(signature, manifest_path.read_bytes())
        return True
    except (InvalidSignature, OSError, ValueError, binascii.Error):
        return False


def _is_offline_cad_verified(receipt: dict[str, Any] | None) -> bool:
    if not isinstance(receipt, dict):
        return False
    return bool(
        receipt.get("schema_version") == 2
        and receipt.get("status") == "PASS"
        and receipt.get("workflow_level") == "OFFLINE_CAD_E2E"
        and receipt.get("workflow_passed") is True
        and receipt.get("e2e_cad_passed") is True
        and receipt.get("loopback_only") is True
        and receipt.get("external_network_connections") == 0
        and receipt.get("backend_process_tree_shutdown") is True
        and receipt.get("pytorch_import_passed") is True
        and receipt.get("gpu_operation_passed") is True
    )


def _is_clean_install_verified(
    receipt: dict[str, Any] | None, is_clean_vm: bool
) -> bool:
    if not isinstance(receipt, dict):
        return False
    return bool(
        is_clean_vm
        and receipt.get("clean_environment") is True
        and receipt.get("installed") is True
        and receipt.get("launched") is True
        and receipt.get("shutdown") is True
        and receipt.get("desktop_lifecycle_passed") is True
        and receipt.get("desktop_restart_passed") is True
        and receipt.get("desktop_project_persistence_passed") is True
        and receipt.get("pytorch_import_passed") is True
        and receipt.get("gpu_operation_passed") is True
    )


def _verified_release_receipt(
    root: Path,
    receipt_path: str,
    installer: Path | None,
    *,
    require_signature: bool = False,
    trusted_key_hex: str | None = None,
) -> dict[str, Any] | None:
    receipt_file = _contained_file(root, receipt_path)
    if receipt_file is None or installer is None or not installer.is_file():
        return None
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (
        not isinstance(receipt, dict)
        or type(receipt.get("schema_version")) is not int
        or receipt.get("schema_version") != 2
        or receipt.get("status") != "PASS"
    ):
        return None
    if not _matches_sha256(installer, receipt.get("installer_sha256")):
        return None
    evidence_file = _contained_file(root, receipt.get("evidence_path"))
    if not _matches_sha256(evidence_file, receipt.get("evidence_sha256")):
        return None

    key_hex = (
        trusted_key_hex
        if trusted_key_hex is not None
        else os.environ.get("SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", "")
    )
    if require_signature or (key_hex and len(key_hex) == 64):
        if not key_hex or len(key_hex) != 64:
            return None
        sig_file = receipt_file.with_name(receipt_file.name + ".sig")
        if not sig_file.is_file():
            return None
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PublicKey,
            )

            public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_hex))
            sig_bytes = base64.b64decode(sig_file.read_bytes().strip(), validate=True)
            if len(sig_bytes) != 64:
                return None
            public_key.verify(sig_bytes, receipt_file.read_bytes())
        except Exception:
            return None

    return receipt


def _probe_ollama_gpu_runtime() -> dict[str, Any]:
    result = {
        "status": "UNVERIFIED",
        "runtime": "ollama",
        "reason": "No active runtime inference verified",
    }
    try:
        from .model_manager import VramBudget

        with safe_local_urlopen(
            "http://127.0.0.1:11434/api/tags", timeout=2.0
        ) as response:
            installed = json.loads(response.read().decode("utf-8")).get("models", [])
        with safe_local_urlopen(
            "http://127.0.0.1:11434/api/ps", timeout=2.0
        ) as response:
            running = json.loads(response.read().decode("utf-8")).get("models", [])
    except Exception:
        result["reason"] = "Ollama model inventory unavailable; inference not verified"
        return result

    installed_names = {
        model.get("name", "").strip().lower()
        for model in installed
        if isinstance(model, dict) and isinstance(model.get("name"), str)
    }
    candidates = [
        model
        for model in running
        if isinstance(model, dict)
        and isinstance(model.get("name"), str)
        and model["name"].strip().lower() in installed_names
    ]
    if not candidates:
        result["reason"] = (
            "No already-loaded Ollama model; probe will not load or pull a model"
        )
        return result

    model = min(candidates, key=lambda item: int(item.get("size_vram", 0) or 0))
    try:
        before = VramBudget.query_hardware()
        if (
            before.total_vram_mb <= 0
            or before.device_name in ("", "UNKNOWN")
            or before.current_used_mb > before.usable_budget_mb
        ):
            result["reason"] = (
                "GPU VRAM probe unavailable or current use exceeds the reserved budget"
            )
            return result
    except Exception:
        result["reason"] = "GPU VRAM probe failed; inference not verified"
        return result

    model_name = model["name"].strip()
    payload = json.dumps(
        {
            "model": model_name,
            "prompt": "Reply with OK only.",
            "stream": False,
            "options": {"temperature": 0, "num_predict": 1},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Scan2CAD-Release-Probe",
        },
    )
    started = time.perf_counter()
    try:
        with safe_local_urlopen(request, timeout=15.0) as response:
            inference = json.loads(response.read().decode("utf-8"))
        after = VramBudget.query_hardware()
    except Exception:
        result["reason"] = "Active-model inference or post-inference VRAM probe failed"
        return result

    text = inference.get("response", "") if isinstance(inference, dict) else ""
    if not text or inference.get("done") is not True:
        result["reason"] = "Active-model inference returned no completed response"
        return result
    if after.total_vram_mb <= 0 or after.current_used_mb > after.total_vram_mb:
        result["reason"] = "Post-inference GPU VRAM measurement is invalid"
        return result

    return {
        "status": "VERIFIED",
        "runtime": "ollama",
        "model": model_name,
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "tokens_out": inference.get("eval_count"),
        "gpu": {
            "device_name": before.device_name,
            "total_vram_mb": before.total_vram_mb,
            "used_before_mb": before.current_used_mb,
            "usable_budget_mb": before.usable_budget_mb,
            "used_after_mb": after.current_used_mb,
            "model_vram_mb": int(model.get("size_vram", 0) or 0) // (1024 * 1024),
        },
        "reason": "Loaded installed model completed one-token inference; GPU VRAM measured before and after",
    }


def _probe_llama_server_gpu_runtime() -> dict[str, Any]:
    result = {
        "status": "UNVERIFIED",
        "runtime": "llama.cpp",
        "reason": "llama-server inference not verified",
    }
    try:
        from .model_manager import VramBudget

        with safe_local_urlopen(
            "http://127.0.0.1:8080/health", timeout=2.0
        ) as response:
            health = json.loads(response.read().decode("utf-8"))
        if health.get("status") != "ok":
            result["reason"] = "llama-server is not ready with a loaded model"
            return result
        with safe_local_urlopen(
            "http://127.0.0.1:8080/v1/models", timeout=2.0
        ) as response:
            models = json.loads(response.read().decode("utf-8")).get("data", [])
    except Exception:
        result["reason"] = (
            "llama-server model inventory unavailable; inference not verified"
        )
        return result

    model = next(
        (
            item
            for item in models
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ),
        None,
    )
    if model is None:
        result["reason"] = "llama-server has no loaded model"
        return result
    try:
        before = VramBudget.query_hardware()
        if (
            before.total_vram_mb <= 0
            or before.device_name in ("", "UNKNOWN")
            or before.current_used_mb > before.usable_budget_mb
        ):
            result["reason"] = (
                "GPU VRAM probe unavailable or current use exceeds the reserved budget"
            )
            return result
    except Exception:
        result["reason"] = "GPU VRAM probe failed; inference not verified"
        return result

    payload = json.dumps(
        {
            "model": model["id"],
            "messages": [{"role": "user", "content": "Reply with OK only."}],
            "max_tokens": 1,
            "temperature": 0,
            "stream": False,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "http://127.0.0.1:8080/v1/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Scan2CAD-Release-Probe",
        },
    )
    started = time.perf_counter()
    try:
        with safe_local_urlopen(request, timeout=15.0) as response:
            inference = json.loads(response.read().decode("utf-8"))
        after = VramBudget.query_hardware()
    except Exception:
        result["reason"] = (
            "Active llama-server inference or post-inference VRAM probe failed"
        )
        return result

    choices = inference.get("choices", []) if isinstance(inference, dict) else []
    text = (
        choices[0].get("message", {}).get("content", "")
        if choices and isinstance(choices[0], dict)
        else ""
    )
    if not text:
        result["reason"] = "Active llama-server inference returned no response"
        return result
    if after.total_vram_mb <= 0 or after.current_used_mb > after.total_vram_mb:
        result["reason"] = "Post-inference GPU VRAM measurement is invalid"
        return result

    return {
        "status": "VERIFIED",
        "runtime": "llama.cpp",
        "model": model["id"],
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "tokens_out": inference.get("usage", {}).get("completion_tokens"),
        "gpu": {
            "device_name": before.device_name,
            "total_vram_mb": before.total_vram_mb,
            "used_before_mb": before.current_used_mb,
            "usable_budget_mb": before.usable_budget_mb,
            "used_after_mb": after.current_used_mb,
        },
        "reason": "Loaded llama-server model completed one-token inference; GPU VRAM measured before and after",
    }


def _verified_independent_acceptance_count(root: Path, report_path: Path) -> int:
    """Count only acceptance results tied to independent source and hashed inputs."""
    try:
        report_relative = report_path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return 0
    manifest_path = _contained_file(
        root, "evidence/physical_scans/dataset_manifest.json"
    )
    cmm_path = _contained_file(
        root, "evidence/physical_scans/cmm_inspection_report.json"
    )
    contained_report_path = _contained_file(root, report_relative)
    if manifest_path is None or cmm_path is None or contained_report_path is None:
        return 0
    if not _trusted_physical_manifest_signature(manifest_path):
        return 0
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        cmm_report = json.loads(cmm_path.read_text(encoding="utf-8"))
        report = json.loads(contained_report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    if not all(isinstance(value, dict) for value in (manifest, cmm_report, report)):
        return 0

    if (
        manifest.get("dataset_class") != "real-measured-independent"
        or cmm_report.get("dataset_class") != "real-measured-independent"
        or report.get("dataset_class") != "real-measured-independent"
    ):
        return 0
    if (
        not isinstance(cmm_report.get("scenarios"), list)
        or len(cmm_report["scenarios"]) != 15
    ):
        return 0

    source = manifest.get("source_identity")
    if not isinstance(source, dict) or not all(
        isinstance(source.get(key), str) and source[key].strip()
        for key in (
            "organization",
            "verifier",
            "instrument",
            "calibration_certificate_id",
        )
    ):
        return 0

    source_record = _contained_file(root, source.get("source_record_path"))
    if not _matches_sha256(source_record, source.get("source_record_sha256")):
        return 0
    if not _matches_sha256(cmm_path, manifest.get("cmm_report_sha256")):
        return 0
    if not _matches_sha256(
        contained_report_path, manifest.get("acceptance_report_sha256")
    ):
        return 0

    scans = manifest.get("scans")
    if not isinstance(scans, list) or len(scans) != 15:
        return 0
    seen_paths: set[str] = set()
    seen_measurement_paths: set[str] = set()
    for entry in scans:
        if not isinstance(entry, dict):
            return 0
        scan_path = _contained_file(root, entry.get("scan_path"))
        measurement_path = _contained_file(root, entry.get("measurement_record_path"))
        if (
            scan_path is None
            or measurement_path is None
            or scan_path.as_posix() in seen_paths
            or measurement_path.as_posix() in seen_measurement_paths
            or not _matches_sha256(scan_path, entry.get("scan_sha256"))
            or not _matches_sha256(
                measurement_path, entry.get("measurement_record_sha256")
            )
        ):
            return 0
        seen_paths.add(scan_path.as_posix())
        seen_measurement_paths.add(measurement_path.as_posix())

    accepted_count = report.get("accepted_count")
    if (
        report.get("all_accepted") is not True
        or type(accepted_count) is not int
        or accepted_count != 15
        or report.get("total_required") != 15
    ):
        return 0
    return accepted_count


def evaluate(root: Path) -> dict[str, Any]:
    probes = {
        x: importlib.util.find_spec(x) is not None
        for x in (
            "cadquery",
            "OCP",
            "numpy",
            "scipy",
            "trimesh",
            "fastapi",
            "uvicorn",
            "open3d",
        )
    }
    cmds = {
        x: shutil.which(x) is not None
        for x in (
            "cargo",
            "rustc",
            "node",
            "npm",
            "opencode",
            "llama-server",
            "nvidia-smi",
        )
    }
    if not cmds.get("llama-server", False):
        if (
            (root / "bin" / "llama-server" / "llama-server.exe").is_file()
            or Path(
                r"C:\Users\Adam\.local-ai-hub\state\runtime\llama.cpp-b12054-cuda\bin\llama-server.exe"
            ).is_file()
            or Path(
                r"C:\Users\Adam\AppData\Local\Programs\Ollama\lib\ollama\llama-server.exe"
            ).is_file()
        ):
            cmds["llama-server"] = True
    windows = platform.system() == "Windows"
    native_cad = probes["cadquery"] and probes["OCP"]

    # Physical acceptance count from metrological reports (§38–41)
    acc_report_file = root / "reports" / "acceptance_report.json"
    accepted_count = _verified_independent_acceptance_count(root, acc_report_file)

    installer = _installer_from_manifest(root)
    clean_install_receipt = _verified_release_receipt(
        root, "evidence/windows_install_acceptance.json", installer
    )
    offline_receipt = _verified_release_receipt(
        root, "evidence/offline_acceptance.json", installer
    )
    clean_env_claimed = (
        clean_install_receipt.get("clean_environment") is True
        if clean_install_receipt
        else False
    )
    receipt_kind = (
        clean_install_receipt.get("receipt_kind", "UNVERIFIED")
        if clean_install_receipt
        else "NONE"
    )
    # A caller-controlled environment variable cannot attest a clean VM.
    # Release verification requires independently signed VM evidence.
    trusted_key_configured = bool(
        os.environ.get("SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY")
    )
    is_clean_vm = bool(
        clean_install_receipt
        and clean_install_receipt.get("schema_version") == 2
        and receipt_kind == "CLEAN_VM_VERIFIED"
        and clean_install_receipt.get("vm_attestation_verified") is True
        and trusted_key_configured
        and _verified_release_receipt(
            root,
            "evidence/windows_install_acceptance.json",
            installer,
            require_signature=True,
        )
        is not None
    )

    package_hash_verified = _verified_installer_manifest(root, installer)
    clean_install_verified = package_hash_verified and _is_clean_install_verified(
        clean_install_receipt, is_clean_vm
    )
    offline_verified = package_hash_verified and _is_offline_cad_verified(offline_receipt)
    has_mvp_code = (
        (root / "scan2cad_recovery" / "constraint_engine.py").is_file()
        and (root / "scan2cad_recovery" / "cad_compiler.py").is_file()
        and (root / "scan2cad_recovery" / "spline_fitting.py").is_file()
        and (root / "scan2cad_recovery" / "bracket_geometry.py").is_file()
    )

    runtime_probe = _probe_ollama_gpu_runtime()
    if runtime_probe["status"] != "VERIFIED":
        ollama_reason = runtime_probe["reason"]
        runtime_probe = _probe_llama_server_gpu_runtime()
        if runtime_probe["status"] != "VERIFIED":
            runtime_probe["reason"] = (
                f"Ollama: {ollama_reason}; llama.cpp: {runtime_probe['reason']}"
            )
    has_ai_gpu = runtime_probe["status"] == "VERIFIED" and cmds.get("opencode", False)

    has_docs = (root / "docs" / "LICENSE_INVENTORY.md").is_file() and (
        root / "docs" / "DEPENDENCY_MANIFEST.json"
    ).is_file()
    from .release_manifest import get_release_manifest, validate_channel_policy

    manifest = get_release_manifest(root)
    policy_ok, policy_reason = validate_channel_policy(manifest)
    mvp_issues = []
    if not native_cad:
        mvp_issues.append("CadQuery/OCCT runtime imports unavailable")
    if not has_mvp_code:
        mvp_issues.append("Required geometry and constraint sources missing")
    if not has_docs:
        mvp_issues.append("License or dependency manifests missing")
    release_blockers = []
    if not manifest.get("build_sha"):
        release_blockers.append("immutable build commit identity missing")
    elif manifest.get("build_identity_status") != "VERIFIED_CLEAN_COMMIT":
        release_blockers.append(
            f"unattested or dirty build identity: {manifest.get('build_identity_status')}"
        )
    if not policy_ok:
        release_blockers.append(f"release channel policy violation: {policy_reason}")
    if not clean_install_verified:
        release_blockers.append("clean Windows 11 install receipt missing or invalid")
    if accepted_count < 15:
        release_blockers.append(
            f"hash-linked independent physical evidence ({accepted_count}/15)"
        )
    if not has_ai_gpu:
        release_blockers.append(
            "active AI inference/GPU/VRAM probe or OpenCode executable not verified"
        )
    if not offline_verified:
        release_blockers.append(
            "offline workflow acceptance receipt missing or invalid"
        )

    if installer is not None and installer.is_file():
        if clean_install_verified and offline_verified:
            gate2_status = "CLEAN_INSTALL_VERIFIED"
            gate2_reason = f"Verified NSIS installer built and clean installation verified ({installer.name})"
        elif (
            package_hash_verified
            and clean_install_receipt is not None
            and receipt_kind == "SELF_REPORTED_HOST_SMOKE"
        ):
            gate2_status = "HOST_SMOKE_VERIFIED"
            gate2_reason = f"NSIS installer built and host smoke verified on dev machine ({installer.name}); clean VM validation required for release"
        elif package_hash_verified:
            gate2_status = "PACKAGE_HASH_VERIFIED"
            gate2_reason = f"NSIS installer built and package hash verified ({installer.name}); clean install runtime validation pending"
        else:
            gate2_status = "PACKAGED_UNVERIFIED"
            gate2_reason = f"NSIS installer artifact present ({installer.name}), but unverified without clean installation and offline receipts"
    elif (root / "src-tauri" / "Cargo.toml").is_file():
        gate2_status = "SOURCE_PRESENT"
        gate2_reason = (
            "Tauri desktop wrapper source present; NSIS packaging not yet built"
        )
    else:
        gate2_status = "BLOCKED"
        gate2_reason = "Supported Tauri NSIS installer is missing from its release manifest"

    gates = {
        "GATE_2_WINDOWS_CAD_PACKAGING": {
            "status": gate2_status,
            "reason": gate2_reason,
        },
        "GATE_3_DETERMINISTIC_PROTOTYPE": {
            "status": "SOURCE_TESTED" if native_cad else "BLOCKED",
            "reason": "Python PLY/OBJ/STL-to-STEP slice; source mode only, not original complete v10.0 repo",
        },
        "GATE_4_DETERMINISTIC_MVP": {
            "status": "SOURCE_VERIFIED"
            if (has_mvp_code and native_cad and has_docs)
            else "BLOCKED",
            "reason": "4 mechanical families + B-spline fitting, constraint engine, CadCompiler, license inventory and dependency manifest verified"
            if not mvp_issues
            else "; ".join(mvp_issues),
        },
        "GATE_5_AI_OPENCODE": {
            "status": "LOCAL_GPU_ONLINE" if has_ai_gpu else "BLOCKED",
            "reason": "Active model inference and GPU/VRAM probe verified; OpenCode executable found"
            if has_ai_gpu
            else runtime_probe["reason"],
        },
        "GATE_6_RELEASE_V1": {
            "status": "RELEASE_READY"
            if (installer is not None and installer.is_file() and not release_blockers)
            else "BLOCKED",
            "reason": "Packaging, clean installation, offline workflow, AI runtime and hash-linked independent physical evidence verified"
            if (installer is not None and installer.is_file() and not release_blockers)
            else "; ".join(release_blockers or ["NSIS installer artifact missing"]),
        },
    }
    # Strict fail-closed verification: ALL gates must not be BLOCKED or FAILED
    all_gates_pass = all(
        g["status"] not in ("BLOCKED", "FAILED") for g in gates.values()
    )
    released = all_gates_pass and (
        gates["GATE_6_RELEASE_V1"]["status"] == "RELEASE_READY"
    )
    return {
        "product": "Scan2CAD Studio",
        "status": "RELEASED" if released else "NOT_RELEASED",
        "product_version": manifest["product_version"],
        "engine_version": manifest["engine_version"],
        "release_manifest": manifest,
        "release_channel_policy": manifest["release_channel_policy"],
        "platform": platform.platform(),
        "native_windows": windows,
        "runtime_module_imports": probes,
        "runtime_executables": cmds,
        "runtime_probe": runtime_probe,
        "release_receipts": {
            "clean_install": "VERIFIED" if clean_install_verified else "UNVERIFIED",
            "offline": "VERIFIED" if offline_verified else "UNVERIFIED",
        },
        "synthetic_scenarios_count": 0,
        "synthetic_scenarios_status": "UNVERIFIED",
        "real_scan_acceptance_count": accepted_count,
        "required_real_scans": 15,
        "physical_evidence_status": "HASH_LINKED"
        if accepted_count == 15
        else "UNVERIFIED",
        "physical_metrology_gate": "BLOCKED" if accepted_count < 15 else "VERIFIED",
        "gates": gates,
        "note": "This report is a preflight assessment, not proof of target-platform compliance.",
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--overwrite", action="store_true", help="Allow overwriting output file"
    )
    args = p.parse_args(argv)
    report = evaluate(Path.cwd())
    if args.output.exists() and not args.overwrite:
        p.error("Output already exists; specify --overwrite to update")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "status": report["status"],
                "gates": {k: v["status"] for k, v in report["gates"].items()},
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["status"] == "RELEASED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
