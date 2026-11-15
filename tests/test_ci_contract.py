"""Contract tests for CI workflow, uv version alignment, and diagnostics (§S2C-401, §S2C-402, §S2C-427)."""
from pathlib import Path
import re
import pytest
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


def test_ci_rust_check_runs_on_supported_platform():
    ci_text = CI_YML.read_text(encoding="utf-8")
    # For Windows Tauri desktop application, cargo check must run on windows-latest
    rust_section = re.search(r'rust-check:.*?(?=\n\s*\w+:|$)', ci_text, re.DOTALL)
    assert rust_section is not None, "CI must contain rust-check job"
    assert "runs-on: windows-latest" in rust_section.group(0), (
        "rust-check for Windows Tauri must run on windows-latest runner (§S2C-402)"
    )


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
