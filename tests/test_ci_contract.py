"""Contract tests for CI workflow, uv version alignment, and diagnostics (§S2C-401, §S2C-402, §S2C-427)."""
from pathlib import Path
import re
import pytest
from scripts.benchmark_multiscan_registration_rust_nn import _emit_report
from scripts.benchmark_multiscan_voxel_rust import _emit_report as _emit_voxel_report
from scripts.benchmark_multiscan_voxel_average import _emit_report as _emit_voxel_average_report
from scripts.screen_multiscan_query_workers import _emit_report as _emit_query_workers_report
pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]
CI_YML = REPO_ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = REPO_ROOT / "pyproject.toml"
UV_LOCK = REPO_ROOT / "uv.lock"


def test_ci_workflow_exists():
    assert CI_YML.is_file(), "CI workflow file .github/workflows/ci.yml must exist"
    assert PYPROJECT.is_file(), "pyproject.toml must exist"
    assert UV_LOCK.is_file(), "uv.lock must exist"


def test_uv_version_contract_alignment():
    pyproject_text = PYPROJECT.read_text(encoding="utf-8")
    ci_text = CI_YML.read_text(encoding="utf-8")

    # Extract required-version from pyproject.toml
    match_pyproject = re.search(r'required-version\s*=\s*"==([^"]+)"', pyproject_text)
    assert match_pyproject is not None, "pyproject.toml must declare [tool.uv] required-version = '==...'"
    required_uv_ver = match_pyproject.group(1).strip()

    # Extract setup-uv version from ci.yml
    match_ci = re.search(r'uses:\s*astral-sh/setup-uv@\S+\s+with:\s+version:\s*"([^"]+)"', ci_text)
    if not match_ci:
        match_ci = re.search(r'version:\s*"([^"]+)"', ci_text)
    assert match_ci is not None, "ci.yml must declare setup-uv version"
    ci_uv_ver = match_ci.group(1).strip()

    assert ci_uv_ver == required_uv_ver, (
        f"CI uv version ({ci_uv_ver}) does not match pyproject.toml required-version ({required_uv_ver})"
    )


def test_ci_workflow_has_junit_and_diagnostics():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert "--junitxml=" in ci_text or "junit" in ci_text.lower(), (
        "CI workflow must generate JUnit XML or test summaries for diagnostics (§S2C-402)"
    )
    assert "upload-artifact" in ci_text, (
        "CI workflow must upload test reports or logs as artifacts (§S2C-402)"
    )


def test_ci_strictly_typechecks_benchmarks_and_geometry_helpers():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert "MYPYPATH: scripts" in ci_text
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_ascii_ply_faces_rust.py "
        "scripts/check_checkpoint_photo_reference_swap.py scripts/profile_planar_fandisk.py "
        "scripts/check_checkpoint_photo_malformed.py scripts/screen_balanced_world_grid.py "
        "scripts/screen_feature_edge_grouping.py scripts/benchmark_octree_copy_modes.py "
        "scripts/measure_feature_edge_memory.py scripts/screen_hull_projection_cache.py "
        "scripts/screen_binary_ply_capture.py scripts/screen_hull_front_projection.py "
        "scripts/benchmark_preview_ply_extract.py scripts/benchmark_binary_stl_sampling.py"
    ) in ci_text


def test_ci_strictly_typechecks_mesh_topology_component_benchmark():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_mesh_topology_components.py"
    ) in ci_text


def test_ci_strictly_typechecks_stl_upload_benchmark():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_stl_upload_rust.py"
    ) in ci_text


def test_ci_strictly_typechecks_photo_projection_clip_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_photo_projection_clip_rust.py"
    ) in ci_text


def test_ci_strictly_typechecks_photo_depth_ties_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_photo_projection_depth_ties_rust.py"
    ) in ci_text


def test_ci_strictly_typechecks_photo_projection_raster_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_photo_projection_raster_rust.py"
    ) in ci_text


def test_ci_strictly_typechecks_fused_photo_raster_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_photo_projection_raster_fused_rust.py"
    ) in ci_text


def test_ci_strictly_typechecks_photo_visibility_batch_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_photo_projection_visibility_batch_rust.py"
    ) in ci_text


def test_ci_strictly_typechecks_photo_cuda_raster_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_photo_projection_raster_cuda_screen.py"
    ) in ci_text


def test_ci_strictly_typechecks_pointcloud_preview_profile():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/profile_preview_pointcloud.py"
    ) in ci_text


def test_ci_strictly_typechecks_multiscan_registration_benchmark():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict --explicit-package-bases "
        "scripts/benchmark_multiscan_registration_rust_nn.py"
    ) in ci_text


def test_multiscan_benchmark_report_is_stdout_only_by_default(tmp_path, capsys):
    output = tmp_path / "evidence.json"
    _emit_report('{"ok": true}', None)
    assert capsys.readouterr().out == '{"ok": true}\n'
    assert not output.exists()

    _emit_report('{"ok": true}', output)
    assert output.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert capsys.readouterr().out.endswith(f"Evidence: {output}\n")

    output.unlink()
    _emit_voxel_report('{"ok": true}', None)
    assert capsys.readouterr().out == '{"ok": true}\n'
    assert not output.exists()

    _emit_voxel_report('{"ok": true}', output)
    assert output.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert capsys.readouterr().out.endswith(f"Evidence: {output}\n")

    output.unlink()
    _emit_query_workers_report('{"ok": true}', None)
    assert capsys.readouterr().out == '{"ok": true}\n'
    assert not output.exists()

    _emit_query_workers_report('{"ok": true}', output)
    assert output.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert capsys.readouterr().out.endswith(f"Evidence: {output}\n")

    output.unlink()
    _emit_voxel_average_report('{"ok": true}', None)
    assert capsys.readouterr().out == '{"ok": true}\n'
    assert not output.exists()

    _emit_voxel_average_report('{"ok": true}', output)
    assert output.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert capsys.readouterr().out.endswith(f"Evidence: {output}\n")


def test_ci_strictly_typechecks_feature_and_geometry_screens():
    ci_text = CI_YML.read_text(encoding="utf-8")
    gate = re.search(
        r"(?ms)^      - name: Check strict standalone script types\n"
        r"(.*?)(?=^      - name:|\Z)",
        ci_text,
    )
    assert gate is not None
    assert "MYPYPATH: scripts" in gate.group(1)
    assert "mypy --strict --explicit-package-bases" in gate.group(1)
    assert "scripts/benchmark_feature_edge_dispatch.py" in gate.group(1)
    assert "scripts/screen_planar_many_loops.py" in gate.group(1)
    assert "scripts/screen_photo_backend_bounds.py" in gate.group(1)
    assert "scripts/benchmark_feature_extraction_mesh.py" in gate.group(1)


def test_ci_strictly_typechecks_ascii_ply_vertex_parser_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_ascii_ply_vertices_rust.py "
        "scripts/benchmark_ascii_ply_metadata_http.py "
        "scripts/benchmark_ascii_ply_vertices_http.py"
    ) in ci_text


def test_ci_strictly_typechecks_quest_json_response_benchmark():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_quest_json_response.py"
    ) in ci_text


def test_ci_strictly_typechecks_stereo_lr_backend_benchmark():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_stereo_lr_backends.py"
    ) in ci_text


def test_ci_strictly_typechecks_stereo_lr_grid_screen():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_stereo_lr_grid.py"
    ) in ci_text


def test_ci_strictly_typechecks_quest_pack_benchmark():
    ci_text = CI_YML.read_text(encoding="utf-8")
    assert (
        "uv run --locked mypy --strict "
        "scripts/benchmark_quest_pack_numpy.py"
    ) in ci_text


def test_ci_rust_check_runs_on_supported_platform():
    ci_text = CI_YML.read_text(encoding="utf-8")
    # For Windows Tauri desktop application, cargo check must run on windows-latest
    rust_section = re.search(r'(?ms)^  rust-check:\n(.*?)(?=^  \S|\Z)', ci_text)
    assert rust_section is not None, "CI must contain rust-check job"
    assert "runs-on: windows-latest" in rust_section.group(1), (
        "rust-check for Windows Tauri must run on windows-latest runner (§S2C-402)"
    )
    assert (
        "cargo clippy --locked --all-targets --manifest-path src-tauri/Cargo.toml -- -D warnings"
        in rust_section.group(1)
    ), (
        "Tauri desktop must pass Clippy with warnings denied"
    )
    assert (
        "cargo clippy --locked --all-targets --manifest-path "
        "crates/scan2cad-geometry-core/Cargo.toml -- -D warnings"
    ) in rust_section.group(1), "Geometry crate Clippy must cover all targets with warnings denied"
    assert "cargo test --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml" in rust_section.group(1)
    assert "cargo check --locked --manifest-path src-tauri/Cargo.toml" in rust_section.group(1)


def test_ci_contract_deliberate_drift_failure():
    """Verify that version mismatch detection fails-closed when drift is injected."""
    fake_pyproject = '[tool.uv]\nrequired-version = "==0.11.30"\n'
    fake_ci_old = '- uses: astral-sh/setup-uv@v5\n  with:\n    version: "0.5.11"\n'

    m_py = re.search(r'required-version\s*=\s*"==([^"]+)"', fake_pyproject)
    m_ci = re.search(r'version:\s*"([^"]+)"', fake_ci_old)
    assert m_py and m_ci
    assert m_py.group(1) != m_ci.group(1), "Deliberate drift must be detected"


def test_audit6_ci_full_suite_must_not_use_testmon_test_selection():
    import tomllib
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    args = config["tool"]["pytest"]["ini_options"]["addopts"]
    ci = CI_YML.read_text(encoding="utf-8")
    assert "--testmon" not in args, "Opt-in only; developers may use --testmon locally"
    assert "--no-testmon" in ci, "Release CI must explicitly disable test selection"


def test_audit6_ci_release_gate_failure_not_ignored():
    ci = CI_YML.read_text(encoding="utf-8")
    assert "continue-on-error: true" not in ci
    assert "--junitxml=" in ci
    assert "if: always()" in ci


def test_audit13_windows_local_ci_fallback_keeps_release_gates():
    """Local fallback must not silently turn release CI into a smoke-only run."""
    script = (REPO_ROOT / "scripts" / "run_local_ci.ps1").read_text(encoding="utf-8")
    for contract in (
        "uv-sync", "--locked", "--extra", "test", "gpu",
        "playwright-chromium", "SCAN2CAD_REQUIRE_BROWSER_E2E",
        "python-non-browser-suite", "python-browser-suite",
        "--no-testmon", "-m', 'not browser", "-m', 'browser",
        "--junitxml=reports/local-ci-non-browser.xml",
        "--junitxml=reports/local-ci-browser.xml", "junit_paths = if ($Quick)",
        "node-", "--check",
        "rust-format", "rust-check", "Cargo.toml",
        "local-ci-summary.json", "local-ci-transcript.txt",
        "source_sha", "failed_steps",
    ):
        assert contract in script, f"Missing local CI contract: {contract}"
    assert "exit 1" in script
    assert "$summary.status -ne 'PASSED'" in script


def test_audit13_local_ci_quick_mode_cannot_claim_full_windows_e2e():
    script = (REPO_ROOT / "scripts" / "run_local_ci.ps1").read_text(encoding="utf-8")
    assert "[switch]$Quick" in script
    assert "if ($Quick)" in script
    assert "$env:SCAN2CAD_REQUIRE_BROWSER_E2E = if ($Quick) { '0' } else { '1' }" in script
    assert "quick_mode = [bool]$Quick" in script


def test_audit16_local_windows_ci_must_fail_closed_on_missing_execution_evidence():
    script = (REPO_ROOT / "scripts" / "run_local_ci.ps1").read_text(encoding="utf-8")
    assert "$commit -notmatch '^[0-9a-fA-F]{40}$'" in script
    assert "MISSING_GIT_SHA" in script
    assert "$steps['transcript'] = 'UNAVAILABLE'" in script
    assert "catch {" in script and "$steps['runner-exception'] = 'EXCEPTION'" in script
    assert "unexpected_error = $unexpectedFailure" in script
    assert "$summary.status -ne 'PASSED'" in script
    assert script.count("finally {") == 1
    assert script.count("function Invoke-CiStep") == 1


def test_audit16_local_ci_receipt_requires_clean_versioned_source():
    script = (REPO_ROOT / "scripts" / "run_local_ci.ps1").read_text(encoding="utf-8")
    for token in (
        "git status --porcelain --untracked-files=normal",
        "$workingTreeStatus = 'CLEAN'",
        "$workingTreeStatus = 'DIRTY'",
        "$steps['source-worktree'] = 'DIRTY'",
        "GIT_STATUS_FAILED",
        "working_tree_status = $workingTreeStatus",
        "$finalStatusOutput = @(& git status --porcelain --untracked-files=normal",
    ):
        assert token in script, f"CI receipt missing source integrity check: {token}"
    assert "$summary.status -ne 'PASSED'" in script
    # Evidence must be checked both before and after the test workload.
    assert script.count("git status --porcelain --untracked-files=normal") == 2
    assert "$steps['transcript'] = 'STOP_FAILED'" in script
    assert script.index("Stop-Transcript | Out-Null") < script.index(
        "$failed = @($steps.GetEnumerator()"
    )


def test_audit16_windows_ci_script_parses_in_native_powershell():
    """Actual PowerShell parser catches corruption static string tests miss.

    On Linux/macOS systems without PowerShell this integration prerequisite
    is unavailable and must not be misreported as a real Windows syntax pass.
    """
    import shutil
    import subprocess
    script_path = REPO_ROOT / "scripts" / "run_local_ci.ps1"
    host = shutil.which("pwsh") or shutil.which("powershell")
    if not host:
        pytest.skip("Native PowerShell is required for script syntax validation")
    quoted = str(script_path).replace("'", "''")
    command = (
        "$tokens=$null; $errors=$null; "
        "[System.Management.Automation.Language.Parser]::ParseFile("
        f"'{quoted}', [ref]$tokens, [ref]$errors) | Out-Null; "
        "if ($errors.Count -gt 0) { "
        "$errors | ForEach-Object { Write-Output $_.ToString() }; exit 1 "
        "}; exit 0"
    )
    result = subprocess.run(
        [host, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
