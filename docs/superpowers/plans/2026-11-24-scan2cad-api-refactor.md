# Scan2Cad API Router Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the FastAPI HTTP and websocket routes out of `api.py` without changing any public route, auth rule, or response.

**Architecture:** Keep `create_app`, middleware, exception handlers and lifecycle in `api.py`. Add an immutable `ApiContext` in `scan2cad_recovery/routes/context.py` and router factories in a `routes/` package. Routers receive context and the existing auth dependency explicitly; no module reads hidden global state.

**Tech Stack:** Python 3.11, FastAPI, Starlette, pytest.

**Spec:** `docs/SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md`

## Global Constraints

- Preserve dirty baseline and all user files; no stage/commit/reset/stash/clean.
- Keep route paths, methods, status codes, auth dependencies, error JSON, cookies, CSP, and websocket behavior byte-for-byte where applicable.
- Keep project CAS, SQLite transactions, path confinement, and upload streaming limits.
- Keep `create_app(data_dir, token, *, enable_terminal=False)` import and signature stable.

## Review Focus

- Unauthorized/foreign-host/foreign-origin requests stay rejected with the same status and error codes.
- Upload over limit, invalid signatures, and interrupted stream never publish a partial asset.
- Concurrent revision changes still return 409 and never overwrite lineage.
- Server restart preserves workflow interruption behavior and terminal websocket stays disabled by default.
- Every path/method in the snapshot remains registered exactly once. Initial snapshot had 135 registrations including a duplicate events route; after removing that unreachable registration, the current contract is 134 unique HTTP paths/methods and two websocket routes.

### Task 1: Capture route contract

**Files:**
- Create: `tests/test_api_route_contract.py`
- Test: existing `tests/test_api_flow.py`, `tests/test_new_features_api.py`

**Interfaces:**
- Contract tuple: `(path: str, sorted_methods: tuple[str, ...], name: str)`, excluding automatically-added HEAD/OPTIONS.

- [x] **Step 1: Add a temp-data-dir app fixture** and snapshot all route tuples plus websocket path from `create_app`.
- [x] **Step 2: Run the new test on current implementation; record expected route count and pass.** This is a behavior baseline, not a hard-coded guess. Current complete contract: 135 HTTP routes and two websocket routes.
- [x] **Step 3:** Assert duplicate routes are absent and all auth-protected project paths include auth dependencies.

### Task 2: Extract stable dependencies and first route groups

**Files:**
- Create: `scan2cad_recovery/routes/__init__.py`
- Create: `scan2cad_recovery/routes/context.py`
- Create: `scan2cad_recovery/routes/projects.py`
- Create: `scan2cad_recovery/routes/scans.py`
- Modify: `scan2cad_recovery/api.py`

**Interfaces:**
- `ApiContext`: `store: Store`, `project_service: ProjectService`, `auth: Callable[..., None]`, `reconstruction_threads: dict[str, threading.Thread]`.
- Router factories: `create_project_router(context: ApiContext) -> APIRouter`; `create_scan_router(context: ApiContext) -> APIRouter`.

- [x] **Step 1:** Move project CRUD, upload, assets, calibration, frame registration and multiscan handlers into the two router factories; keep validators and service calls unchanged.
- [x] **Step 2:** Include routers in `create_app` and verify route contract snapshot unchanged.
- [x] **Step 3:** Run `uv run --locked pytest -m integration tests/test_api_flow.py tests/test_new_features_api.py tests/test_photo_annotation_api.py --no-testmon --tb=short -q`.

### Task 3: Extract CAD, workflow and cleaning routes

**Files:**
- Create: `scan2cad_recovery/routes/cad.py`
- Create: `scan2cad_recovery/routes/workflows.py`
- Create: `scan2cad_recovery/routes/cleaning.py`
- Modify: `scan2cad_recovery/api.py`

**Interfaces:**
- `create_cad_router(context: ApiContext) -> APIRouter`; `create_workflow_router(context: ApiContext) -> APIRouter`; `create_cleaning_router(context: ApiContext) -> APIRouter`.

- [ ] **Step 1:** Extract candidate build/rebuild/validate/export/compile, workflow/question/constraint, cleaning/octree and terminal websocket handlers by domain.
- [ ] **Step 2:** Register routers and compare route contract snapshot exactly.
- [ ] **Step 3:** Run `uv run --locked pytest -m integration tests/test_general_reconstruction.py tests/test_scan_cleaning.py tests/test_smart_gpu_api.py tests/test_studio_stage_api.py --no-testmon --tb=short -q`.

### Task 4: Thin app factory and final route verification

**Files:**
- Create: `scan2cad_recovery/routes/system.py`
- Modify: `scan2cad_recovery/api.py`
- Test: route contract and browser API tests.

- [ ] **Step 1:** Extract manifest/about/version/health, AI, photo, metrology, backup, and ancillary handlers still in `api.py` into focused routers; move shared helper logic once only.
- [ ] **Step 2:** Leave `api.py` with app assembly, middleware, exception handlers and lifespan only.
- [ ] **Step 3:** Run route contract test and `uv run --locked pytest -m integration --no-testmon --tb=short -q`.
- [ ] **Step 4:** Run `uv run --locked pytest -m "e2e and not distribution" --no-testmon --tb=short -q` and `uv run --locked pytest -m browser --no-testmon --tb=short -q` (release-artifact tests have a separate `distribution` marker and inputs).
- [ ] **Step 5:** Run Ruff and `git diff --check`.

