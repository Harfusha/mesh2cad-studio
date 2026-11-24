# Scan2Cad Reconstruction Pipeline Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Break the 4,160-line general reconstruction file into testable geometry phases with the existing public imports preserved.

**Architecture:** Keep `general_reconstruction.py` as the orchestration and compatibility facade for one release cycle. Move mesh conditioning, observed primitive inference, open-surface draft generation and B-Rep surface assembly into focused modules; pass arrays/meshes explicitly and do not change scoring thresholds or candidate status semantics.

**Tech Stack:** Python 3.11, NumPy, Trimesh, PyMeshLab, CadQuery/OpenCascade, pytest.

**Spec:** `docs/SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md`

## Global Constraints

- Preserve all pre-existing user changes and scan/model/report data.
- Keep public names imported by API/MCP/tests; keep output bytes/metadata where deterministic.
- Preserve strict fail-closed scan validation, observed-vs-hypothesis distinction, unknown surfaces and CAD validity rules.
- Keep source deterministic under identical inputs and seed.

## Review Focus

- Empty, malformed, non-finite and very large point clouds retain existing typed errors and bounded memory.
- Open shell versus solid classification remains exact.
- CAD build errors never turn into a successful candidate.
- Optional OpenCascade/PyMeshLab paths still degrade only where currently supported.
- RNG and thread parallelism do not leak across requests.

### Task 1: Capture public reconstruction contract

**Files:**
- Create: `tests/test_general_reconstruction_contract.py`
- Test: `tests/test_general_reconstruction.py`

**Interfaces:**
- Contract fields: result status, family, solid/open-surface state, artifact names/hash fields, key dimensional/error metrics.

- [ ] **Step 1:** Add deterministic fixture-backed tests for plate, open organic shell, invalid scan and nonmanifold boundary.
- [ ] **Step 2:** Run on current code; capture stable output invariants (not machine-specific elapsed time).
- [ ] **Step 3:** Add import contract asserting API, tests and CLI can still import the established public symbols.

### Task 2: Extract mesh conditioning and geometric evidence

**Files:**
- Create: `scan2cad_recovery/reconstruction/mesh_conditioning.py`
- Create: `scan2cad_recovery/reconstruction/geometric_evidence.py`
- Create: `scan2cad_recovery/reconstruction/observed_features.py`
- Modify: `scan2cad_recovery/general_reconstruction.py`
- Test: `tests/test_general_reconstruction.py`

**Interfaces:**
- `mesh_conditioning.reduce_triangle_mesh(...)`; `geometric_evidence.detect_geometric_primitives(...)`; observed feature functions keep current names/signatures.

- [ ] **Step 1:** Move `open_boundary_envelopes`, mesh simplification and feature weights to `mesh_conditioning.py`.
- [ ] **Step 2:** Move primitive detection, plane/cylinder/hole evidence and observed-operation inference by cohesive feature family.
- [ ] **Step 3:** Keep facade re-exports and run targeted general reconstruction tests.

### Task 3: Extract open-surface and B-Rep assembly stages

**Files:**
- Create: `scan2cad_recovery/reconstruction/open_surface.py`
- Create: `scan2cad_recovery/reconstruction/brep_surface.py`
- Modify: `scan2cad_recovery/general_reconstruction.py`
- Test: `tests/test_open_surface_draft.py`, `tests/test_general_reconstruction_boundary_fallback.py`

**Interfaces:**
- Preserve `prepare_open_surface_draft` and `reconstruct_arbitrary_scan` public call signatures and result schemas.

- [ ] **Step 1:** Move planar patch tolerance, section validation, face budgets and open-surface generation into `open_surface.py`.
- [ ] **Step 2:** Move analytic cylinder face, boundary loop and indexed shell builders into `brep_surface.py`.
- [ ] **Step 3:** Have the facade orchestrate modules; test ordinary, open, nonmanifold and B-Rep-invalid candidates.
- [ ] **Step 4:** Run `uv run --locked pytest -m "unit or integration" tests/test_general_reconstruction.py tests/test_open_surface_draft.py tests/test_general_reconstruction_boundary_fallback.py --no-testmon --tb=short -q`.

### Task 4: Full reconstruction flow

**Files:**
- Test: reconstruction integration and E2E suites.
- Modify: `docs/SCAN2CAD_AUDIT_TRACEABILITY.md`.

- [ ] **Step 1:** Run full deterministic organic/mechanical representative benchmark with fixed point/time budgets.
- [ ] **Step 2:** Compare candidate statuses and geometry metrics to baseline; investigate any score delta instead of widening tolerances.
- [ ] **Step 3:** Run E2E suite and log exact runtime evidence and unresolved physical/CMM limits.

