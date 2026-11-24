# Scan2Cad Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Python wheel and Windows sidecar builds reproducible from a clean checkout and ship the same Studio UI/native geometry capabilities.

**Architecture:** Keep root `web/` canonical for Tauri and source runs. Package its assets under `share/scan2cad/web` for wheels; resolve source, wheel, and PyInstaller resource roots explicitly. Version the PyInstaller recipe under `packaging/`, leaving ignored user `.spec` files untouched.

**Tech Stack:** Python 3.11, uv 0.11.30, setuptools, PyInstaller, FastAPI, PowerShell, pytest.

**Spec:** `docs/SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md`

## Global Constraints

- Preserve the existing dirty Git baseline and every ignored local model, scan, report, environment, build and release artifact.
- Never stage, commit, reset, stash, clean, or edit `.local-ai-hub/`.
- Keep Python 3.11 and use `uv`; no bare pip.
- Preserve desktop sidecar HTTP paths, bearer auth, CSP, startup handshake, and public CLI entry points.
- Do not claim Windows clean-install proof without a fresh VM receipt.

## Review Focus

- Wheel install without source checkout still serves `/studio/` and every relative static asset.
- Wheel and frozen sidecar find `scan2cad_geometry_core.dll`; CPU fallback still works if optional native load fails.
- Runtime web path with spaces, symlinks, and frozen `sys._MEIPASS`.
- A clean checkout has the tracked PyInstaller recipe; the user's ignored root `.spec` files remain unchanged.
- Regular CI never requires Git-ignored `dist/windows`; artifact tests run only against explicitly built release outputs.

### Task 1: Versioned release inputs and CI artifact boundary

**Files:**
- Create: `packaging/scan2cad-server.spec`
- Modify: `scripts/build_windows_dist.ps1`
- Modify: `pyproject.toml`
- Modify: `.github/workflows/ci.yml`
- Modify: `tests/test_windows_packaging.py`
- Modify: `tests/test_standalone_distribution.py`
- Modify: `AGENTS.md`

**Interfaces:**
- The release script resolves the recipe as `<repo>/packaging/scan2cad-server.spec`.
- Release-only tests use pytest marker `distribution`; regular CI command excludes it, while `uv run --locked pytest -m distribution --no-testmon` runs after packaging.

- [x] **Step 1: Add failing clean-checkout assertions** in `tests/test_windows_packaging.py` for the versioned recipe path and PowerShell use of that path. In `tests/test_standalone_distribution.py`, mark artifact-only tests `distribution`; regular non-browser test selection must not require `dist/windows`.
- [x] **Step 2: Run focused tests and confirm the new assertions fail** because the recipe is not tracked and release artifacts are absent from a clean checkout.
- [x] **Step 3: Add `distribution` marker** to `pyproject.toml`, exclude release-artifact tests from the normal CI pytest expression, and document `pytest -m "e2e and not distribution"` plus post-package `pytest -m distribution` in `AGENTS.md`. Update the packaging test to read the versioned recipe.
- [x] **Step 4: Add `packaging/scan2cad-server.spec`** rooted at the repository; include `web/` and the tracked Rust DLL under `scan2cad_recovery`. Update `scripts/build_windows_dist.ps1` to resolve this path and fail early if missing.
- [x] **Step 5: Run focused packaging tests and verify pass.**

### Task 2: Wheel static/native resources

**Files:**
- Create: `scan2cad_recovery/package_resources.py`
- Modify: `pyproject.toml`
- Modify: `scan2cad_recovery/api.py`
- Modify: `tests/test_standalone_distribution.py`
- Test: `tests/test_windows_packaging.py`

**Interfaces:**
- `resolve_studio_web_root(repo_root: Path, package_root: Path, prefix: Path, frozen_root: Path | None) -> Path`
- Resolution order: frozen `<frozen_root>/web`; source `<repo_root>/web`; wheel `<prefix>/share/scan2cad/web`. Raise `FileNotFoundError("STUDIO_ASSETS_NOT_FOUND")` if no complete asset directory exists.
- Setuptools data files install web assets into `share/scan2cad/web`; package data includes `scan2cad_geometry_core.dll`.

- [x] **Step 1: Write path-resolution and wheel-manifest tests** for source, frozen and wheel roots, missing assets, and DLL presence.
- [x] **Step 2: Run tests and confirm failures.**
- [x] **Step 3: Implement `resolve_studio_web_root`** and route both `/studio` handlers and `StaticFiles` through its result.
- [x] **Step 4: Configure setuptools wheel data for all `web/*` HTML, JS, CSS and declarations plus the package DLL.**
- [x] **Step 5: Build wheel to a temporary directory; install it into an isolated `uv` environment/target; import the installed package outside the checkout; request `/studio/` and one JS/CSS path; confirm Rust library path resolves.**
- [x] **Step 6: Run `uv run --locked pytest -m distribution --no-testmon --tb=short -q` against built artifacts and targeted packaging tests.**

### Task 3: Docs and cross-check

**Files:**
- Modify: `README.md`
- Modify: `docs/SCAN2CAD_AUDIT_TRACEABILITY.md`
- Test: packaging and standalone distribution tests.

- [x] **Step 1:** Update README's local test counts from the current verified matrix and document wheel/server runtime assets plus separate release artifact tests.
- [x] **Step 2:** Record exact wheel hash, resource entries, DLL discovery, and any blocked Windows clean-install evidence in the audit traceability document.
- [x] **Step 3:** Run `uv run --locked ruff check . --output-format concise`, `uv lock --check`, packaging tests, and `git diff --check`.

