# Scan2CAD Studio — Audit 11: regression fixes, bounded ROI outputs, verification

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Follow-up:** [AUDIT12_AGENT_REMAINING.md](./AUDIT12_AGENT_REMAINING.md) tightens whole-face ROI/image visibility classification, handles concave regions conservatively, and introduces an aggregate polygon-work budget. Review this newer delta before assigning work.


**Date:** 2026-11-15  
**Audit-10 baseline:** `aab5a66dd81cb91b6818c9ca0504b780f6c45ceb`.  
**Last verified source HEAD before this document:** `cfb98040202199403fbe3c925b7b7a6dc3ff5ec6`.  
**Status:** `IMPLEMENTED_UNVERIFIED` for project-level tests / Windows E2E, **independently checked** for a small RLE encoder smoke only. This file supersedes the *priorities* in audit 10, not the historical work log.

## 1. Implemented changes

### AUD11-01 (P0) — near-plane clipping guard regression caused by ROI chunking

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_projection.py`.

**Actual regression:** Audit 8 added `fully_projectable_faces` and a guard for a triangle crossing the camera plane. Audit 9 rewrote the ROI-processing block; that edit inadvertently removed the guard. The full `np.isfinite(vertex_uv[triangles]).all(axis=(1,2))` was still computed but never used. A partially clipped triangle with two visible vertices inside an annotated polygon could therefore be promoted into `visible_face_indices` even when its third vertex was behind camera.

**Fix:** Check in bounded `_FACE_CHUNK_SIZE` batches whether *any* face has at least one projectable and one unprojectable vertex. If so, return `PHOTO_NEAR_PLANE_CLIPPING_REQUIRED` with an empty region list. This covers the centroid-outside-ROI case and avoids the former 2M-triangle temporary tensor.

**New regression tests:**

- `test_audit11_roi_two_front_vertices_cannot_hide_near_plane_crossing`: two front vertices at UV `(0.5,0.5)` and `(0.6,0.5)`, third vertex behind camera; centroid falls outside ROI but formerly could pass a two-vertex heuristic.
- `test_audit11_near_plane_guard_stays_bounded_across_face_chunks`: 100001 faces, crossing face after the 100000-face chunk boundary.

**Limitation:** Rejects the entire photo projection for **any** partially projectable triangle, even outside the ROI. This is a safe conservative choice until a bounded homogeneous near-plane clip and triangle raster oracle exist. It is not a precision-optimized final approach.

### AUD11-02 (P0) — pathological RLE mask could cause huge serialized API response

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_projection.py`.

**Actual issue:** `visible_face_indices` was limited to 10,000 values, but `mask_rle` was not limited. A 2M-face alternating mask could generate ~1M singleton RLE records, causing large JSON allocations and possible API hang.

**Fix:**

- Introduce `_MAX_OUTPUT_RLE_RUNS_PER_REGION = 10_000`.
- `_compute_rle` computes the full run count but materializes no more than 10,000 records.
- The projection **fails closed** with `PHOTO_MASK_RLE_LIMIT_EXCEEDED` and `regions=[]` if the mask cannot be fully and safely represented. It never returns a truncated mask alongside `READY_FOR_REVIEW`, preventing downstream consumers from treating incomplete geometry as complete.
- Regression tests `test_audit11_rle_encoder_caps_pathological_checkerboard_mask` and `test_audit11_photo_roi_refuses_unbounded_rle_serialization` exercise the 25,000-run encoder and an alternating >10,000-face mask. The integration test monkeypatches the duplicate-face oracle **only to isolate serialization**, not as evidence of geometry correctness.

**Verification:** Independently executed the exact RLE calculation in local Python/NumPy with the following cases:
- no indices => `([], 0)`
- indices `[1,2,3,9,10]` => `([[1,3],[9,2]], 2)`
- `np.arange(0,50000,2)` => 25,000 total runs, 10,000 encoded, final run `[19998,1]`.

The full checked-out repository pytest has **not** run in this session. These tests are source-added only.

## 2. CI blocker is real, source cause still UNKNOWN

Most recent completed run observed before changes:
- GitHub Actions **run 43739502272**, HEAD `aab5a66dd81cb91b6818c9ca0504b780f6c45ceb`.
- Overall status `completed / failure` at 2026-11-15 17:14:30 UTC.
- Jobs `rust-check` (132889326815), `python-windows` (132889326975), `frontend` (132889327033) all `failure`.
- `fetch_workflow_job_steps` returned `[]` for all three, `fetch_workflow_job_logs` returned HTTP 404 `BlobNotFound`, and there were **no artifacts**.
- Consequently there is **no evidence that checkout, Python, Node or Cargo steps actually executed**. Do not claim a code regression based solely on these statuses.
- Repository permissions/runners/billing endpoints were not exposed to the connector. Owner must examine GitHub Actions run UI and Actions spending limits, account billing, runner availability and repo policy.

## 3. Next agent tasks, strict priority

1. **Recover CI execution (P0):** inspect GitHub Actions status UI for runner setup/billing/policy, then get one exact commit through full Windows Python, Linux Node and Windows Rust checks with readable logs. Record run/job link + exit results. Do not weaken gates or fake a green badge.
2. **Run all regression tests (P0):** first the new photo projection tests, then `tests/test_photo_topology_roi.py`, `tests/test_photo_pose_ui.py`, `tests/test_performance_and_scheduling.py`, `tests/regression/test_gpu_precision.py`, and full pytest.
3. **Implement real triangle-level photo visibility (P0/P1):** homogeneous camera near-plane clipping; bounded rasterization/z-buffer or conservative ray oracle; explicitly distinguish visible, hidden, crossing and UNKNOWN. Add occlusion and ROI boundary ground truth, high-density 1–2M face memory stress.
4. **Complete camera photo browser E2E (P0):** real calibrated scans/photo, 2D↔3D point ties, explicit review hash, source and registration restoration after reload, revision conflict, stale source hash.
5. **Release proof (P0):** Windows clean independent VM, signed/stable NSIS + Tauri + sidecar, offline network trace, actual CAD B-Rep round-trip through third-party reader, closed volume and open-surface refusal.
6. **Metrology proof (P0):** 15 independent physical CMM measurements (previous verified evidence 0/15), calibration/measurement provenance and true pre-fit holdout; no synthetic substitute.

## 4. Commands and Done criteria

```powershell
uv sync --locked --extra test
uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py tests/test_photo_pose_ui.py
uv run --locked pytest -q --no-testmon tests/test_performance_and_scheduling.py tests/regression/test_gpu_precision.py tests/test_gpu_knn.py
uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
node --check web/app.js
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo check --manifest-path src-tauri/Cargo.toml
```

For each item report SHA, exact executed command and runner evidence, and one of `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN`, or `EXTERNAL_BLOCKED`. Never treat tests merely added to the repo as executed. Do not claim production readiness without independent installed-binary, geometry and physical metrology verification.
