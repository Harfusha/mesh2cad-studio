"""Unit and integration tests for Windows desktop shell and NSIS packaging (§37)."""
from __future__ import annotations
import json
import os
from pathlib import Path
import shutil
import subprocess
import pytest
pytestmark = [pytest.mark.integration, pytest.mark.e2e, pytest.mark.slow]

ROOT = Path(__file__).resolve().parents[1]


def test_windows_installer_uses_the_tauri_nsis_bundle():
    config = json.loads((ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")

    assert config["tauri"]["bundle"]["targets"] == ["nsis"]
    assert '& cargo tauri build' in build_script
    assert 'release/bundle/nsis' in build_script


def test_pyinstaller_keeps_torch_cuda_direct_dependencies():
    spec = (ROOT / "packaging" / "scan2cad-server.spec").read_text(encoding="utf-8")
    exclusions = spec.split("excluded_patterns = [", 1)[1].split("]", 1)[0].lower()

    assert "'cufft'" not in exclusions
    assert "'cudnn64_9.dll'" not in exclusions
    assert "'cudnn_adv64_9.dll'" in exclusions
    assert "'cusolvermg'" in exclusions


def test_tauri_configuration():
    tauri_conf = ROOT / "src-tauri" / "tauri.conf.json"
    cargo_toml = ROOT / "src-tauri" / "Cargo.toml"
    build_script = ROOT / "src-tauri" / "build.rs"
    assert tauri_conf.is_file()
    assert cargo_toml.is_file()
    assert build_script.is_file()
    assert "tauri_build::build();" in build_script.read_text(encoding="utf-8")

    data = json.loads(tauri_conf.read_text(encoding="utf-8"))
    assert data["package"]["productName"] == "Scan2CAD Studio"
    assert "http" not in data["tauri"]["allowlist"]
    assert "nsis" in data["tauri"]["bundle"]["targets"]
    csp = data["tauri"]["security"]["csp"]
    directives = {
        part.split(None, 1)[0]: part.split(None, 1)[1]
        for part in csp.split(";") if part.strip()
    }
    assert "'unsafe-eval'" not in csp
    assert "'unsafe-inline'" not in directives["script-src"]
    assert "http://127.0.0.1:*" not in directives["script-src"]
    assert "object-src 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "frame-ancestors 'none'" in csp

    assert data["tauri"]["bundle"]["externalBin"] == ["binaries/scan2cad-server"]
    assert data["tauri"]["windows"][0]["visible"] is False
    assert '"process-command-api"' in cargo_toml.read_text(encoding="utf-8")

    rust = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
    assert 'Command::new_sidecar("scan2cad-server")' in rust
    assert '.args(sidecar_args())' in rust
    assert 'fn sidecar_args() -> [&\'static str; 4]' in rust
    assert '["server", "--port", "0", "--shutdown-on-stdin-eof"]' in rust
    assert "LISTEN_SOCKET_BOUND" in rust
    assert '"/health"' in rust and '"/api/v1/version"' in rust
    assert "Authorization: Bearer" in rust
    assert "restart_backend" in rust
    assert "monitor_backend" in rust
    assert "Backend stopped" in rust and "Backend se zastavil" in rust
    assert "Backend unavailable" in rust and "Backend se nepodařilo spustit" in rust
    assert "Diagnostics" in rust and "Diagnostika" in rust
    assert "status.setAttribute('role', 'status')" in rust and "retry.focus()" in rust
    assert "diagnostic_tail" in rust and "[redacted]" in rust
    assert '.stderr(Stdio::piped())' in rust
    assert "generate_handler![" in rust
    assert "pcvr_status" in rust and "launch_pcvr" in rust
    assert "verify_sidecar_integrity" in rust
    assert "PAYLOAD_HASH_MISMATCH" in rust
    assert "SidecarManifest" in rust

    assert data["build"].get("withGlobalTauri") is True
    assert data["tauri"]["bundle"]["resources"].get(
        "resources/sidecar-manifest.*"
    ) == "."
    assert data["tauri"]["bundle"]["resources"].get("resources/pcvr/") == "pcvr/"
    build_config = (ROOT / "src-tauri" / "build.rs").read_text(encoding="utf-8")
    assert "TAURI_CONFIG" not in build_config

    build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")
    assert "standalone bootstrap is not a release fallback" in build_script
    assert "scan2cad-server-$targetTriple.exe" in build_script
    assert "Get-FileHash -LiteralPath" in build_script
    assert "-Algorithm SHA256" in build_script
    assert "sidecar-manifest.json" in build_script
    spec_path = ROOT / "packaging" / "scan2cad-server.spec"
    assert spec_path.is_file(), "clean checkout must include the versioned PyInstaller recipe"
    assert 'packaging/scan2cad-server.spec' in build_script
    spec = spec_path.read_text(encoding="utf-8")
    assert "repo_root = os.path.abspath(os.path.join(SPECPATH, os.pardir))" in spec
    assert "os.path.join(repo_root, 'scripts', 'run_cli.py')" in spec
    assert "pathex=[repo_root]" in spec
    assert "web_dir = os.path.join(repo_root, 'web')" in spec
    assert "datas = [(web_dir, 'web')]" in spec
    assert "os.environ.get('SCAN2CAD_BUILD_GEOMETRY_DLL')" in spec
    assert "Frozen geometry DLL does not match the build metadata" in spec
    assert "scan2cad_geometry_core.dll" in spec
    assert '"packaging/scan2cad-server.spec"' in build_script


def test_tauri_launcher_uses_server_handshake_and_random_loopback_port():
    main_rs = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
    assert '"--port", "0"' in main_rs
    assert "LISTEN_SOCKET_BOUND" in main_rs
    assert "127.0.0.1" in main_rs
    assert "wait_for_health" in main_rs
    assert "window.location.replace" in main_rs
    assert "let port = 8765" not in main_rs


def test_tauri_sidecar_paths_are_bundle_anchored_and_cwd_independent():
    main_rs = (ROOT / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
    tauri_conf = json.loads(
        (ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
    )
    bundle = tauri_conf["tauri"]["bundle"]

    assert bundle["externalBin"] == ["binaries/scan2cad-server"]
    assert bundle["resources"]["resources/sidecar-manifest.*"] == "."
    assert bundle["resources"]["resources/pcvr/"] == "pcvr/"
    build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")
    manifest_helper = (ROOT / "scripts" / "pcvr_build_manifest.ps1").read_text(encoding="utf-8")
    assert 'Assert-PCVRBuildManifest -ManifestPath $pcvrManifestPath' in build_script
    _, after_manifest_copy = build_script.split(
        'Copy-Item -LiteralPath $pcvrManifestPath', maxsplit=1
    )
    assert 'Assert-PCVRBuildManifest' in after_manifest_copy
    assert '-ManifestPath (Join-Path $pcvrResource "Scan2CAD_VR.build-manifest.json")' in after_manifest_copy
    assert '-ExecutablePath $bundledPcvrExecutable' in after_manifest_copy
    assert '-DataDirectory $bundledPcvrData' in after_manifest_copy
    assert 'scan2cad.pcvr.windows-build.v2' in manifest_helper
    assert 'executable_sha256 -ne $executableHash' in manifest_helper
    assert 'data_sha256 -ne $data.Sha256' in manifest_helper
    assert 'data_file_count -ne $data.FileCount' in manifest_helper
    assert 'PCVR distribution absent; desktop installer will omit the optional companion.' in build_script
    assert main_rs.count('.resolve_resource("sidecar-manifest.json")') == 2
    assert main_rs.count('.join("scan2cad-server.exe")') >= 2
    assert 'Command::new_sidecar("scan2cad-server")' in main_rs
    assert "std::env::current_dir()" not in main_rs
    assert "std::env::var(\"PATH\")" not in main_rs


def test_pcvr_companion_manifest_requires_clean_matching_source():
    build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")

    assert '$pcvrSourceCommit = [string](& git -C $repoRoot rev-parse --verify HEAD 2>$null)' in build_script
    assert "$pcvrManifest.source_commit -ne $pcvrSourceCommit" in build_script
    assert "$pcvrManifest.source_dirty -ne $false" in build_script
    _, staged_validation = build_script.split(
        'Copy-Item -LiteralPath $pcvrManifestPath', maxsplit=1
    )
    assert "$stagedPcvrManifest.source_commit -ne $pcvrSourceCommit" in staged_validation
    assert "$stagedPcvrManifest.source_dirty -ne $false" in staged_validation


def test_official_tauri_build_fails_closed_on_missing_payload_and_binds_release_hashes():
    build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")

    assert "standalone bootstrap is not a release fallback" in build_script
    assert 'if (-not (Test-Path -LiteralPath $sidecarSource -PathType Leaf))' in build_script
    assert "if ($sidecarItem.Length -le 0)" in build_script
    assert 'Get-FileHash -LiteralPath $sidecarTarget -Algorithm SHA256' in build_script
    assert '$env:CARGO_TARGET_DIR' in build_script
    assert '$bundleDir = Join-Path $tauriTargetRoot "release/bundle/nsis"' in build_script
    assert 'Installer generated in $bundleDir' in build_script
    assert "$manifestCheck.sidecar.sha256 -ne $sidecarHash" in build_script
    assert "Get-FreshInstallerArtifact" in build_script
    assert "$releaseManifestCheck.installer.sha256 -ne $installerHash" in build_script
    assert "$releaseManifestCheck.sidecar.sha256 -ne $sidecarHash" in build_script
    assert "$releaseManifestCheck.sbom.sha256 -ne $releaseSbomHash" in build_script


@pytest.mark.parametrize("unexpected_entry", [False, True])
def test_sidecar_manifest_copy_repairs_only_its_known_nested_directory(tmp_path, unexpected_entry):
    if os.name != "nt":
        pytest.skip("release manifest helper is Windows PowerShell")
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if not powershell:
        pytest.skip("PowerShell is unavailable")

    source = tmp_path / "source.json"
    source.write_text('{"schema_version":1}', encoding="utf-8")
    destination = tmp_path / "release" / "sidecar-manifest.json"
    destination.mkdir(parents=True)
    nested = destination / "sidecar-manifest.json"
    nested.write_text('{"schema_version":0}', encoding="utf-8")
    extra = destination / "keep.txt"
    if unexpected_entry:
        extra.write_text("preserve", encoding="utf-8")

    helper = ROOT / "scripts" / "release_artifact_integrity.ps1"
    env = {
        **os.environ,
        "SCAN2CAD_TEST_HELPER": str(helper),
        "SCAN2CAD_TEST_SOURCE": str(source),
        "SCAN2CAD_TEST_DESTINATION": str(destination),
    }
    command = (
        "$helperPath = $env:SCAN2CAD_TEST_HELPER; . $helperPath; "
        "Copy-SidecarManifestFile -SourcePath $env:SCAN2CAD_TEST_SOURCE "
        "-DestinationPath $env:SCAN2CAD_TEST_DESTINATION"
    )
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    if unexpected_entry:
        assert result.returncode != 0
        assert "SIDECAR_MANIFEST_DESTINATION_UNEXPECTED" in result.stderr
        assert extra.read_text(encoding="utf-8") == "preserve"
        assert nested.read_text(encoding="utf-8") == '{"schema_version":0}'
    else:
        assert result.returncode == 0, result.stderr
        assert destination.is_file()
        assert destination.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")


def test_official_release_uses_locked_python_dependencies_and_hash_bound_sbom():
    build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")
    sbom_script = (ROOT / "scripts" / "enrich_release_sbom.py").read_text(encoding="utf-8")

    assert "Get-Command py" in build_script
    assert "-3.11" in build_script
    assert '$uvCommand.Source sync --locked' in build_script
    assert '$uvCommand.Source export --locked' in build_script
    assert "--format cyclonedx1.5" in build_script
    assert "uv.lock" in build_script
    assert '"--sidecar"' in sbom_script
    assert '"--installer"' in sbom_script
    assert '"--lock"' in sbom_script
    assert "sha256" in sbom_script
    assert '"metadata", "--format-version", "1", "--frozen"' in sbom_script
    assert 'Path("src-tauri/Cargo.toml")' in sbom_script
    assert 'Path("crates/scan2cad-geometry-core/Cargo.toml")' in sbom_script
    assert '"scan2cad:dependency-kinds"' in sbom_script
    assert '"scan2cad:license-review", "value": "UNVERIFIED"' in sbom_script
    assert "C:\\Users\\" not in build_script


def test_frozen_executable_defaults_to_studio_but_preserves_cli_subcommands():
    from scripts.run_cli import entrypoint_args
    assert entrypoint_args([], frozen=True) == ["server", "--browser"]
    assert entrypoint_args(["reconstruct", "--help"], frozen=True) == ["reconstruct", "--help"]
    assert entrypoint_args([], frozen=False) == []
