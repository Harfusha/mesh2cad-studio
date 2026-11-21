# S2C-051 Fillet and Groove Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Add conservative, source-bound fillet and groove evidence for triangulated meshes; keep every result review-only.

**Architecture:** Extend the existing primitive detector to inspect transition facets on the original mesh and emit candidates only when neighboring supports, profile fit, and residual agree. Reuse existing deterministic feature IDs and the geometry-evidence validator; do not alter mesh geometry or add confirmed CAD operations.

**Tech Stack:** Python 3.11, NumPy, trimesh, pytest. No new dependency.

**Spec:** docs/S2C-051_FILLET_GROOVE_EVIDENCE_DESIGN.md

## Global Constraints

- Preserve the shared dirty worktree; do not stage, commit, reset, stash, or overwrite unrelated changes.
- Do not edit `.local-ai-hub/` directly.
- Keep mesh, source hash, and candidate geometry immutable; output evidence remains review-only.
- Reuse scan-derived fit tolerance and existing evidence validation; ambiguous or insufficient support cannot be marked PROPOSED.
- Typed fillet/groove proposals require a watertight, consistently wound single-body mesh; normalize winding by signed volume. Open meshes have no reliable material side and produce no typed proposal.
- Label radius-fit covariance as a model heuristic, not calibrated physical uncertainty.
- Mesh-only recognition in this task does not establish point-cloud-only or physical measurement support.
- Mark every new test file with a registered pytest marker; local test runs always use `-m` and `--no-testmon`.

## Review Focus

- Rounded planar facets must not absorb or remove the transition patch before feature detection.
- Partial or occluded transitions must not become confident fillet/groove proposals.
- Orientation must distinguish outward fillets from inward grooves; reversed winding must not reverse meaning.
- Tessellation density and triangle ordering must not change feature identity or support provenance.
- Existing plane, cylinder, circular patch, hole, and feature-graph evidence must remain unchanged.

## File Map

- Modify `scan2cad_recovery/general_reconstruction.py`: generate fillet/groove candidates from the original indexed mesh.
- Reuse `scan2cad_recovery/geometry_evidence.py`: validate and expose existing `fillets`/`grooves` evidence keys.
- Modify `tests/test_general_primitive_evidence.py`: synthetic swept-profile meshes and focused candidate assertions.
- Modify `tests/test_geometry_evidence.py` only if needed to prove candidate evidence propagation and validation.
- Update `docs/SCAN2CAD_AUDIT_TRACEABILITY.md` after tests pass; retain S2C-051 PARTIAL until real scans and broader families are verified.

## Tasks

### Task 1: Pin positive fillet and groove evidence with failing tests

**Files:**
- Modify: `tests/test_general_primitive_evidence.py`
- Test: `scan2cad_recovery/general_reconstruction.py::detect_geometric_primitives`

**Interfaces:**
- Consumes: `detect_geometric_primitives(vertices, faces)`.
- Produces: `fillets` and `grooves` lists with `feature_id`, `status`, `support_face_indices`, `fit_residual_mm`, `fit_tolerance_mm`, `uncertainty_mm`, `confidence`, and `confidence_basis`.

- [x] Add bounded parameterized swept quarter-round and concave-round mesh fixtures in `test_general_primitive_evidence.py`.
- [x] Assert kind, PROPOSED status on full closed exact fixtures, transition-only supports, finite residual/uncertainty and fit basis, and deterministic IDs after face reorder and winding reversal.
- [x] Run `uv run --locked pytest -m unit tests/test_general_primitive_evidence.py -k 'swept_round_profiles' --no-testmon --tb=short -q`; **RED** confirmed both candidate keys were absent before implementation.

### Task 2: Reject false and incomplete transition evidence

**Files:**
- Modify: `tests/test_general_primitive_evidence.py`

**Interfaces:**
- Consumes: the synthetic mesh helper from Task 1.
- Produces: negative behavior tests for the same detector contract.

- [x] Add tests for a low-segment quarter-round, partial arc, reversed winding, out-of-tolerance profile, convex bead false positive, and open-mesh fail-closed behavior.
- [x] Assert transition facets remain available; winding reversal preserves ID/classification; incomplete, ambiguous, convex-bead and out-of-tolerance evidence cannot become PROPOSED.
- [x] Focused TDD run exposed missing coarse-facet evidence and an out-of-tolerance false proposal; corrected the profile fixture when review revealed it modeled a convex bead instead of a concave groove.

### Task 3: Implement conservative source-mesh transition detection

**Files:**
- Modify: `scan2cad_recovery/general_reconstruction.py`

**Interfaces:**
- Consumes: original vertices/faces, connected-face topology, existing scan-derived fit tolerance, and stable feature IDs.
- Produces: separate `fillets` and `grooves` candidate lists in the existing primitive result.

- [x] Segment candidate transition patches using original face adjacency and strict normal/profile consistency; keep original face indices.
- [x] Fit only candidates with sufficient neighboring supports; classify via oriented support geometry after normalizing winding by signed volume.
- [x] Use existing tolerance to reject excess residual; record radius, support indices, fit covariance estimate, confidence, and explicit bases.
- [x] Return no typed proposal when support or material side is insufficient. Existing plane/cylinder/circle/hole outputs stay unchanged.
- [x] Run the focused transition tests; all pass.

### Task 4: Verify evidence propagation and regressions

**Files:**
- Modify only if required: `tests/test_geometry_evidence.py`
- Verify: `tests/test_general_primitive_evidence.py`, `tests/test_geometry_evidence.py`, `tests/test_scan_feature_graph.py`

**Interfaces:**
- Consumes: primitive candidates from Task 3.
- Produces: review-only inferred-region evidence through existing `build_geometry_evidence` validation.

- [x] Assert propagated feature IDs, support indices, residuals, uncertainty basis, and review-only status.
- [x] Assert the scan feature graph retains the source SHA and emits no editable operations from these candidates.
- [x] Unit verification: **79 passed**, 1 Starlette deprecation warning.
- [x] Integration verification: **51 passed**, 6 warnings (1 Starlette and 5 Trimesh zero-volume regression-fixture warnings).
- [x] Fresh combined unit/integration recheck across the four geometry/evidence modules: **133 passed**, 6 warnings in 135.38s; Ruff passed.
- [x] Ruff check: **All checks passed**.
- [x] Update the S2C-051 traceability and completion-plan notes; retain PARTIAL for real scans, point-cloud-only support, and physical metrology.

## Execution rulings

- Ruling: Require a closed, consistently wound single-body mesh for typed outward-fillet or inward-groove proposals — open surfaces do not establish which side contains material — recall is lower for partial scans, but ambiguous labels are prevented.
- Ruling: Add and propagate `uncertainty_basis` for the radius covariance estimate — residual is not calibrated physical uncertainty — the evidence schema carries one additional optional field.
- Ruling: Use one parameterized positive-fixture test for both profiles — assertions and fixture behavior are identical — individual pytest node names differ from the originally sketched names.
- Ruling: Require at least 90° angular coverage with 0.001° numerical slack — 60° partial support could otherwise reach `PROPOSED` while imported STL rounding measured 89.999976° — exact partial profiles fail closed and harmless numerical drift remains accepted.
- Ruling: Keep candidate-only evidence graphs free of editable operations; allow a separate S2C-053 FILLET proposal only after planar plus transition supports cover every source face — candidate evidence alone does not select an operation — the CAD operation remains unconfirmed and the B-Rep stays the reconstruction result.
- Post-review verification 2026-11-19: four geometry/evidence and reconstruction modules **136 passed**, 6 warnings; backup suites **19 passed, 1 skipped**, 1 warning. The focused Audit2 backup E2E also passed with an 84 MiB high-entropy payload spanning at least 75 authenticated chunks; post-restore CAD build uses the valid project source asset. Ruff and scoped diff check passed.
