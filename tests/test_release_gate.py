import hashlib
import json

from scan2cad_recovery.release_gate import evaluate
import pytest
pytestmark = pytest.mark.slow


def test_acceptance_report_alone_cannot_claim_independent_physical_evidence(tmp_path):
    report_path = tmp_path / "reports" / "acceptance_report.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(
        json.dumps({"accepted_count": 15, "all_accepted": True}),
        encoding="utf-8",
    )

    report = evaluate(tmp_path)

    assert report["real_scan_acceptance_count"] == 0
    assert report["physical_evidence_status"] == "UNVERIFIED"
    assert report["gates"]["GATE_6_RELEASE_V1"]["status"] == "BLOCKED"
    assert report["status"] == "NOT_RELEASED"


def test_gpu_and_server_tool_presence_does_not_claim_runtime_online(tmp_path, monkeypatch):
    import urllib.request
    import scan2cad_recovery.release_gate as release_gate

    class OllamaVersionResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, *_args):
            return b'{"version":"0.5.0"}'

    monkeypatch.setattr(release_gate.shutil, "which", lambda command: f"C:/tools/{command}")
    monkeypatch.setattr(release_gate.importlib.util, "find_spec", lambda module: object())
    monkeypatch.setattr(release_gate.platform, "system", lambda: "Windows")
    monkeypatch.setattr(release_gate, "safe_local_urlopen", lambda *args, **kwargs: OllamaVersionResponse())

    report = release_gate.evaluate(tmp_path)

    gate = report["gates"]["GATE_5_AI_OPENCODE"]
    assert gate["status"] == "BLOCKED"
    assert "loaded model" in gate["reason"].lower()
    assert report["runtime_probe"]["status"] == "UNVERIFIED"


def test_runtime_gate_requires_inference_from_an_already_loaded_model(tmp_path, monkeypatch):
    import json
    import urllib.request
    from types import SimpleNamespace
    import scan2cad_recovery.release_gate as release_gate
    from scan2cad_recovery.model_manager import VramBudget

    class JsonResponse:
        status = 200

        def __init__(self, value):
            self.value = json.dumps(value).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return self.value

    calls = []

    def urlopen(request, timeout):
        url = request.full_url if isinstance(request, urllib.request.Request) else request
        calls.append((url, timeout))
        if url.endswith("/api/tags"):
            return JsonResponse({"models": [{"name": "qwen2.5-coder:3b"}]})
        if url.endswith("/api/ps"):
            return JsonResponse({"models": [{"name": "qwen2.5-coder:3b", "size_vram": 2_200_000_000}]})
        if url.endswith("/api/generate"):
            payload = json.loads(request.data)
            assert payload["model"] == "qwen2.5-coder:3b"
            assert payload["options"]["num_predict"] == 1
            return JsonResponse({"model": payload["model"], "response": "OK", "done": True, "eval_count": 1})
        raise OSError("runtime endpoint unavailable")

    monkeypatch.setattr(release_gate.shutil, "which", lambda command: f"C:/tools/{command}")
    monkeypatch.setattr(release_gate.importlib.util, "find_spec", lambda module: object())
    monkeypatch.setattr(release_gate.platform, "system", lambda: "Windows")
    monkeypatch.setattr(release_gate, "safe_local_urlopen", urlopen)
    monkeypatch.setattr(
        VramBudget,
        "query_hardware",
        classmethod(lambda cls: SimpleNamespace(
            device_name="Test NVIDIA GPU",
            total_vram_mb=16_000,
            current_used_mb=8_000,
            usable_budget_mb=13_440,
        )),
    )

    report = release_gate.evaluate(tmp_path)

    gate = report["gates"]["GATE_5_AI_OPENCODE"]
    assert gate["status"] == "LOCAL_GPU_ONLINE"
    assert report["runtime_probe"]["status"] == "VERIFIED"
    assert report["runtime_probe"]["model"] == "qwen2.5-coder:3b"
    assert report["runtime_probe"]["gpu"]["device_name"] == "Test NVIDIA GPU"
    assert any(url.endswith("/api/generate") for url, _timeout in calls)


def test_runtime_gate_supports_loaded_llama_server_model(tmp_path, monkeypatch):
    import json
    import urllib.request
    from types import SimpleNamespace
    import scan2cad_recovery.release_gate as release_gate
    from scan2cad_recovery.model_manager import VramBudget

    class JsonResponse:
        status = 200

        def __init__(self, value):
            self.value = json.dumps(value).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return self.value

    def urlopen(request, timeout):
        url = request.full_url if isinstance(request, urllib.request.Request) else request
        if "11434" in url:
            raise OSError("Ollama unavailable")
        if url.endswith("/health"):
            return JsonResponse({"status": "ok"})
        if url.endswith("/v1/models"):
            return JsonResponse({"data": [{"id": "loaded-gguf-model"}]})
        if url.endswith("/v1/chat/completions"):
            payload = json.loads(request.data)
            assert payload["max_tokens"] == 1
            return JsonResponse({"choices": [{"message": {"content": "OK"}}], "usage": {"completion_tokens": 1}})
        raise OSError("unexpected runtime endpoint")

    monkeypatch.setattr(release_gate.shutil, "which", lambda command: f"C:/tools/{command}")
    monkeypatch.setattr(release_gate.importlib.util, "find_spec", lambda module: object())
    monkeypatch.setattr(release_gate.platform, "system", lambda: "Windows")
    monkeypatch.setattr(release_gate, "safe_local_urlopen", urlopen)
    monkeypatch.setattr(
        VramBudget,
        "query_hardware",
        classmethod(lambda cls: SimpleNamespace(
            device_name="Test NVIDIA GPU",
            total_vram_mb=16_000,
            current_used_mb=8_000,
            usable_budget_mb=13_440,
        )),
    )

    report = release_gate.evaluate(tmp_path)

    assert report["gates"]["GATE_5_AI_OPENCODE"]["status"] == "LOCAL_GPU_ONLINE"
    assert report["runtime_probe"]["runtime"] == "llama.cpp"
    assert report["runtime_probe"]["model"] == "loaded-gguf-model"


def test_gate4_blocked_reason_does_not_claim_verified_without_cad_runtime(tmp_path, monkeypatch):
    import urllib.request
    import scan2cad_recovery.release_gate as release_gate

    for relative in (
        "scan2cad_recovery/constraint_engine.py",
        "scan2cad_recovery/cad_compiler.py",
        "scan2cad_recovery/spline_fitting.py",
        "scan2cad_recovery/bracket_geometry.py",
        "docs/LICENSE_INVENTORY.md",
        "docs/DEPENDENCY_MANIFEST.json",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf-8")

    monkeypatch.setattr(release_gate.importlib.util, "find_spec", lambda module: None if module in {"cadquery", "OCP"} else object())
    monkeypatch.setattr(release_gate.shutil, "which", lambda command: None)
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("no local runtime")),
    )

    report = release_gate.evaluate(tmp_path)

    gate = report["gates"]["GATE_4_DETERMINISTIC_MVP"]
    assert gate["status"] == "BLOCKED"
    assert "verified" not in gate["reason"].lower()
    assert "runtime imports unavailable" in gate["reason"]


def test_runtime_probe_does_not_load_installed_but_inactive_model(tmp_path, monkeypatch):
    import json
    import urllib.request
    import scan2cad_recovery.release_gate as release_gate
    from scan2cad_recovery.model_manager import VramBudget

    class JsonResponse:
        status = 200

        def __init__(self, value):
            self.value = json.dumps(value).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return self.value

    calls = []

    def urlopen(request, timeout):
        url = request.full_url if isinstance(request, urllib.request.Request) else request
        calls.append(url)
        if url.endswith("/api/tags"):
            return JsonResponse({"models": [{"name": "installed-but-inactive:7b"}]})
        if url.endswith("/api/ps"):
            return JsonResponse({"models": []})
        raise OSError("no loaded runtime")

    monkeypatch.setattr(release_gate.shutil, "which", lambda command: f"C:/tools/{command}")
    monkeypatch.setattr(release_gate.importlib.util, "find_spec", lambda module: object())
    monkeypatch.setattr(release_gate.platform, "system", lambda: "Windows")
    monkeypatch.setattr(release_gate, "safe_local_urlopen", urlopen)
    monkeypatch.setattr(
        VramBudget,
        "query_hardware",
        classmethod(lambda cls: (_ for _ in ()).throw(AssertionError("must not probe VRAM without loaded model"))),
    )

    report = release_gate.evaluate(tmp_path)

    assert report["gates"]["GATE_5_AI_OPENCODE"]["status"] == "BLOCKED"
    assert "will not load or pull" in report["runtime_probe"]["reason"]
    assert not any(url.endswith("/api/generate") for url in calls)


def test_release_gate_requires_hashed_clean_install_and_offline_receipts(tmp_path, monkeypatch):
    import scan2cad_recovery.release_gate as release_gate

    monkeypatch.setenv("CARGO_TARGET_DIR", str(tmp_path / "cargo-target"))
    from scan2cad_recovery.release_manifest import get_installer_bundle_dir
    installer = get_installer_bundle_dir(tmp_path) / "custom-release-artifact.exe"
    installer.parent.mkdir(parents=True)
    installer.write_bytes(b"installer")
    (installer.parent / "installer-release-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "installer": {
            "file": installer.name,
            "size_bytes": installer.stat().st_size,
            "sha256": hashlib.sha256(installer.read_bytes()).hexdigest(),
        },
    }), encoding="utf-8")
    for relative in (
        "scan2cad_recovery/constraint_engine.py",
        "scan2cad_recovery/cad_compiler.py",
        "scan2cad_recovery/spline_fitting.py",
        "scan2cad_recovery/bracket_geometry.py",
        "docs/LICENSE_INVENTORY.md",
        "docs/DEPENDENCY_MANIFEST.json",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf-8")

    monkeypatch.setattr(release_gate, "_verified_independent_acceptance_count", lambda root, report: 15)
    monkeypatch.setattr(release_gate, "_probe_ollama_gpu_runtime", lambda: {
        "status": "VERIFIED", "runtime": "ollama", "model": "test", "gpu": {"device_name": "test"}
    })
    monkeypatch.setattr(release_gate.shutil, "which", lambda command: f"C:/tools/{command}")
    monkeypatch.setattr(release_gate.importlib.util, "find_spec", lambda module: object())
    monkeypatch.setattr(release_gate.platform, "system", lambda: "Windows")

    report = release_gate.evaluate(tmp_path)

    assert report["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["status"] == "PACKAGED_UNVERIFIED"
    assert "unverified" in report["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["reason"].lower()
    assert "verified nsis installer" not in report["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["reason"].lower()
    assert report["gates"]["GATE_5_AI_OPENCODE"]["status"] == "LOCAL_GPU_ONLINE"
    assert report["gates"]["GATE_6_RELEASE_V1"]["status"] == "BLOCKED"
    assert report["status"] == "NOT_RELEASED"
    assert "clean windows 11 install" in report["gates"]["GATE_6_RELEASE_V1"]["reason"].lower()
    assert "offline" in report["gates"]["GATE_6_RELEASE_V1"]["reason"].lower()

    installer_sha = hashlib.sha256(installer.read_bytes()).hexdigest()
    install_log = tmp_path / "evidence" / "install.log"
    offline_log = tmp_path / "evidence" / "offline.log"
    install_log.parent.mkdir(parents=True)
    install_log.write_text("clean install, launch, shutdown", encoding="utf-8")
    offline_log.write_text("offline workflow with loopback only", encoding="utf-8")
    install_sha = hashlib.sha256(install_log.read_bytes()).hexdigest()
    offline_sha = hashlib.sha256(offline_log.read_bytes()).hexdigest()
    (tmp_path / "evidence" / "windows_install_acceptance.json").write_text(json.dumps({
        "schema_version": 1,
        "status": "PASS",
        "installer_sha256": installer_sha,
        "clean_environment": True,
        "installed": True,
        "launched": True,
        "shutdown": True,
        "evidence_path": "evidence/install.log",
        "evidence_sha256": install_sha,
    }), encoding="utf-8")
    (tmp_path / "evidence" / "offline_acceptance.json").write_text(json.dumps({
        "schema_version": 1,
        "status": "PASS",
        "installer_sha256": installer_sha,
        "workflow_passed": True,
        "loopback_only": True,
        "external_network_connections": 0,
        "evidence_path": "evidence/offline.log",
        "evidence_sha256": offline_sha,
    }), encoding="utf-8")

    verified = release_gate.evaluate(tmp_path)

    # Legacy v1 self-reported receipts cannot make the application releasable.
    assert verified["release_receipts"] == {"clean_install": "UNVERIFIED", "offline": "UNVERIFIED"}
    assert verified["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["status"] == "PACKAGED_UNVERIFIED"
    assert verified["gates"]["GATE_6_RELEASE_V1"]["status"] == "BLOCKED"
    assert verified["status"] == "NOT_RELEASED"


def test_legacy_physical_scan_directory_is_registered_as_synthetic():
    from pathlib import Path
    from scan2cad_recovery.release_gate import _verified_independent_acceptance_count
    repo = Path(__file__).resolve().parents[1]
    registry = json.loads((repo / "fixtures" / "dataset_registry.json").read_text(encoding="utf-8"))
    dataset = next(item for item in registry["datasets"]
                   if item["dataset_id"] == "legacy_synthetic_physical_scans")
    manifest_path = repo / dataset["manifest_path"]
    manifest_bytes = manifest_path.read_bytes()

    assert dataset["dataset_class"] == "synthetic"
    assert hashlib.sha256(manifest_bytes).hexdigest() == dataset["manifest_sha256"]
    manifest = json.loads(manifest_bytes)
    assert manifest["dataset_class"] == "synthetic"
    assert len(manifest["scan_files"]) == 15
    for item in manifest["scan_files"]:
        assert hashlib.sha256((repo / item["path"]).read_bytes()).hexdigest() == item["sha256"]
    report_item = manifest["reference_report"]
    assert hashlib.sha256((repo / report_item["path"]).read_bytes()).hexdigest() == report_item["sha256"]
    acceptance_item = manifest["geometry_acceptance_report"]
    assert hashlib.sha256((repo / acceptance_item["path"]).read_bytes()).hexdigest() == acceptance_item["sha256"]
    cmm = json.loads((repo / "evidence" / "physical_scans" / "cmm_inspection_report.json").read_text(encoding="utf-8"))
    assert cmm["dataset_class"] == "synthetic"
    assert all("synthetic_reference_parameters" in item["cmm_measurements"] for item in cmm["scenarios"])
    assert all("measured_parameters" not in item["cmm_measurements"] for item in cmm["scenarios"])
    assert all(item["cmm_measurements"]["calibration_certificate_id"] is None for item in cmm["scenarios"])
    ferret = next(item for item in registry["datasets"]
                  if item["dataset_id"] == "creality_ferret_multiscan_acceptance")
    assert ferret["status"] == "AWAITING_REAL_SCANS"
    assert ferret["scan_files"] == []
    assert ferret["pass"] is False
    acceptance = json.loads((repo / "reports" / "acceptance_report.json").read_text(encoding="utf-8"))
    assert acceptance["dataset_class"] == "synthetic"
    assert acceptance["physical_evidence_status"] == "UNVERIFIED"
    assert _verified_independent_acceptance_count(repo, repo / "reports" / "acceptance_report.json") == 0


def test_physical_acceptance_requires_trusted_manifest_signature_and_hashes(tmp_path, monkeypatch):
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    evidence_dir = tmp_path / "evidence" / "physical_scans"

    def write_hashed(relative_path, data):
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    source_path = "evidence/physical_scans/source-record.pdf"
    source_hash = write_hashed(source_path, b"signed-source-record")
    cmm_path = "evidence/physical_scans/cmm_inspection_report.json"
    cmm_content = json.dumps({
        "dataset_class": "real-measured-independent",
        "scenarios": [{"scenario_id": index} for index in range(15)],
    }).encode()
    cmm_hash = write_hashed(cmm_path, cmm_content)
    report_path = "reports/acceptance_report.json"
    report_content = json.dumps({
        "dataset_class": "real-measured-independent",
        "accepted_count": 15,
        "total_required": 15,
        "all_accepted": True,
    }).encode()
    report_hash = write_hashed(report_path, report_content)

    scans = []
    for index in range(15):
        scan_path = f"evidence/physical_scans/scan_{index:02d}.ply"
        measurement_path = f"evidence/physical_scans/measurement_{index:02d}.pdf"
        scans.append({
            "scan_path": scan_path,
            "scan_sha256": write_hashed(scan_path, f"scan-{index}".encode()),
            "measurement_record_path": measurement_path,
            "measurement_record_sha256": write_hashed(measurement_path, f"measurement-{index}".encode()),
        })

    manifest = {
        "dataset_class": "real-measured-independent",
        "source_identity": {
            "organization": "independent lab",
            "verifier": "reviewer-1",
            "instrument": "CMM-1",
            "calibration_certificate_id": "CERT-1",
            "source_record_path": source_path,
            "source_record_sha256": source_hash,
        },
        "cmm_report_sha256": cmm_hash,
        "acceptance_report_sha256": report_hash,
        "scans": scans,
    }
    manifest_path = evidence_dir / "dataset_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    manifest_bytes = manifest_path.read_bytes()

    monkeypatch.delenv("SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", raising=False)
    unsigned = evaluate(tmp_path)
    assert unsigned["real_scan_acceptance_count"] == 0
    assert unsigned["physical_evidence_status"] == "UNVERIFIED"

    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    monkeypatch.setenv("SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY", public_key.hex())
    signature = private_key.sign(manifest_bytes)
    manifest_path.with_name(manifest_path.name + ".sig").write_bytes(base64.b64encode(signature))

    signed = evaluate(tmp_path)
    assert signed["real_scan_acceptance_count"] == 15

    report_file = tmp_path / report_path
    float_report = json.loads(report_content)
    float_report["accepted_count"] = 15.0
    float_report_bytes = json.dumps(float_report).encode()
    report_file.write_bytes(float_report_bytes)
    manifest["acceptance_report_sha256"] = hashlib.sha256(float_report_bytes).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    manifest_bytes = manifest_path.read_bytes()
    manifest_path.with_name(manifest_path.name + ".sig").write_bytes(
        base64.b64encode(private_key.sign(manifest_bytes))
    )
    assert evaluate(tmp_path)["real_scan_acceptance_count"] == 0

    report_file.write_bytes(report_content)
    manifest["acceptance_report_sha256"] = report_hash
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    manifest_bytes = manifest_path.read_bytes()
    manifest_path.with_name(manifest_path.name + ".sig").write_bytes(
        base64.b64encode(private_key.sign(manifest_bytes))
    )

    manifest_path.write_bytes(manifest_bytes + b" ")
    tampered_manifest = evaluate(tmp_path)
    assert tampered_manifest["real_scan_acceptance_count"] == 0
    manifest_path.write_bytes(manifest_bytes)

    (tmp_path / report_path).write_text(
        json.dumps({"accepted_count": 15, "all_accepted": True, "status": "RELEASED"}),
        encoding="utf-8",
    )
    edited_report = evaluate(tmp_path)

    assert edited_report["real_scan_acceptance_count"] == 0
    assert edited_report["physical_evidence_status"] == "UNVERIFIED"


def test_t3_02_packaging_status_matrix(tmp_path, monkeypatch):
    import scan2cad_recovery.release_gate as release_gate
    from scan2cad_recovery.release_manifest import get_installer_bundle_dir

    monkeypatch.setenv("CARGO_TARGET_DIR", str(tmp_path / "cargo-target"))

    # 1. No installer, no wrapper -> BLOCKED
    res1 = release_gate.evaluate(tmp_path)
    assert res1["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["status"] == "BLOCKED"

    # 2. Source present (src-tauri/Cargo.toml) -> SOURCE_PRESENT
    (tmp_path / "src-tauri").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src-tauri" / "Cargo.toml").write_text('[package]\nname = "test"\n', encoding="utf-8")
    res2 = release_gate.evaluate(tmp_path)
    assert res2["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["status"] == "SOURCE_PRESENT"

    # 3. Obsolete standalone exe does not satisfy the supported Tauri package gate.
    frozen = tmp_path / "dist" / "windows" / "Scan2CAD_Studio" / "Scan2CAD_Studio.exe"
    frozen.parent.mkdir(parents=True, exist_ok=True)
    frozen.write_bytes(b"dummy")
    res3 = release_gate.evaluate(tmp_path)
    assert res3["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["status"] == "SOURCE_PRESENT"

    # 4. Installer file exists, but receipts missing -> PACKAGED_UNVERIFIED
    installer = get_installer_bundle_dir(tmp_path) / "custom-release-artifact.exe"
    installer.parent.mkdir(parents=True, exist_ok=True)
    installer.write_bytes(b"fake installer binary")
    (installer.parent / "installer-release-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "installer": {
            "file": installer.name,
            "size_bytes": installer.stat().st_size,
            "sha256": hashlib.sha256(installer.read_bytes()).hexdigest(),
        },
    }), encoding="utf-8")
    res4 = release_gate.evaluate(tmp_path)
    assert res4["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["status"] == "PACKAGED_UNVERIFIED"
    assert "verified nsis installer" not in res4["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["reason"].lower()
    assert "unverified" in res4["gates"]["GATE_2_WINDOWS_CAD_PACKAGING"]["reason"].lower()

    # Synthetic scenarios vs physical evidence reporting check
    assert res4["synthetic_scenarios_count"] == 0
    assert res4["synthetic_scenarios_status"] == "UNVERIFIED"
    assert res4["real_scan_acceptance_count"] == 0
    assert res4["physical_metrology_gate"] == "BLOCKED"
