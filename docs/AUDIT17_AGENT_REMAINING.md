# Scan2CAD Studio — Audit 17: zero-area photo faces and preallocation mesh limits

**Date:** 2026-11-15  
**Baseline SHA:** `ea038175cff2843ded98b9c929690b49c1060262` (Audit 16).  
**Status:** `IMPLEMENTED_UNVERIFIED` — changes committed to master; no full project pytest or native Windows CAD/E2E run was verified.  
**CI blocker:** [GitHub issue #1](https://github.com/Harfusha/mesh2cad-studio/issues/1).  
**Context:** Follow `AUDIT16_AGENT_REMAINING.md` and previous audits; this document covers the *new* changes only.

## Implemented fixes

### AUD17-01 (P0) — projected triangles with no image area can no longer be verified visible

**Files:** `scan2cad_recovery/photo_projection.py`, `tests/test_photo_projection.py`, `web/app.js`, `tests/test_photo_pose_ui.py`.

**Defect:** The ROI classifier previously used in-image face centroid and at least two ROI-covered vertices to identify a candidate. Audit 12 required all three face vertices to lie within a convex ROI and within the image for whole-face certification, but it did **not** require the projected triangle to have nonzero area. A face with repeated vertex indices or a nondegenerate 3D triangle viewed exactly edge-on could therefore be classified as a fully visible observed surface even when its projected triangle had zero area.

**Implementation:**
- During the existing 100k-face bounded photo projection pass, calculate each face's projected signed double area in normalized UV coordinates from two relative triangle edges.
- Mark fully finite triangles with `abs(twice_area) <= 1e-14` as `projected_face_degenerate`. Only nondegenerate triangles can enter the `fully_in_image` whole-face verification gate.
- A degenerate candidate overlapping a region is returned as **UNKNOWN** through `ambiguous_face_indices`; it never enters `visible_face_indices`, `occluded_face_indices` or visible mask RLE/SHA.
- Add response metadata `degenerate_projected_face_count` for the scene and `degenerate_projected_face_uncertain` for each region.
- Keep `partial_roi_or_image_face_uncertain` disjoint from the new degenerate count, so a single zero-area triangle is not misleadingly reported as a partially observed triangle as well.
- The Czech web review UI explicitly describes zero-area/edge-on faces as uncertain rather than established photo evidence.

**Added regression cases:**
1. Face with `[0,1,1]` repeated vertex index inside ROI: status READY_FOR_REVIEW but zero visible/hidden, exactly one ambiguous and one degenerate.
2. Genuine noncollinear 3D face lying edge-on relative to the pinhole camera: still UNKNOWN with one degenerate.
3. Legitimate extremely thin, **nonzero-area** projected triangle: remains visible and is *not* incorrectly erased by the tolerance.
4. UI static contract checks the new reason/counter.

**Executed isolated numerical check:** NumPy reproduced the exact signed-area criterion: repeated-vertex and edge-on UV triangles had double area exactly zero; a genuine sliver produced approximately `1e-8` and stayed nondegenerate. The isolated calculation is **not** the full repository implementation imported into pytest.

**Remaining limitations:** A very thin nonzero-area face may still be smaller than one camera pixel; no calibrated sensor-resolution threshold or pixel coverage oracle exists. The centroid-depth-grid visibility label remains approximate. Do not claim the entire visible triangle's physical surface has been proved by a single photo.

### AUD17-02 (P1) — reject excessive unreferenced vertices and face payloads before coercion

**Files:** `scan2cad_recovery/photo_projection.py`, `tests/test_photo_projection.py`.

- Existing `_MAX_FACES=2_000_000` restricted triangle count but did not restrict the number of unused source vertices. A mesh could have very few faces plus tens of millions of unreferenced vertices, causing high CPU and RAM cost in `_project_vertices`.
- Introduced `_MAX_VERTICES = 3 * _MAX_FACES`. In a triangle mesh, the maximum number of referenced distinct vertices cannot exceed three per face. This generous fixed cap rejects pathological unused-vertex inputs without preventing valid 2M-face meshes.
- Validate raw input lengths before `np.asarray(...)` when the source implements `__len__`, avoiding coerced huge list/object-array allocations solely to find out that the input is too big.
- Verify lengths and finite coordinates again after NumPy coercion; `PHOTO_PROJECTION_VERTEX_LIMIT_EXCEEDED` explicitly rejects oversized vertex inputs, and `INVALID_PHOTO_PROJECTION_FACES` rejects excessive faces.
- Tests lower the cap via monkeypatch; verify just-above-limit rejection and exact-cap acceptance. Additional sentinel input sequences deliberately raise if NumPy conversion/iteration starts; oversized inputs must be refused before that expensive work.

**Known limitation:** Python generators without `__len__` still need materialization before count validation. Source mesh imports usually provide array-backed vertices; to support untrusted streaming generators, enforce parser-/transport-level upload ceilings too.

## Verification / blocker status

- Source and regression tests are committed directly to master. The current authorized context cannot execute private GitHub source via the local container or remote CI because private Git HTTPS is unavailable and all monitored GitHub Actions jobs finish with no usable steps/logs.
- Recent GitHub Actions runs in the audit-17 series still show `completed/failure` for all three jobs, and issue #1 remains open. Verify latest exact SHA in the Actions UI; do not infer that Python/Cargo/Node tests failed based solely on missing-step failure.
- No full pytest, no native PowerShell syntax/run, no clean Windows installer test, no independently read STEP output, and no physical CMM validation was performed this round.
- The 15 independently measured physical parts required for release acceptance remain unevidenced (last supported 0/15).

## Next P0 implementation tasks

1. Restore GitHub Actions execution and actual readable run steps/artifacts under [issue #1](https://github.com/Harfusha/mesh2cad-studio/issues/1). Check owner Actions billing/usage limits, runner provisioning, organization/repo Actions policy and detailed run UI diagnostics; do **not** disable quality gates.
2. Run the exact latest checkout:
   ```powershell
   uv sync --locked --extra test
   uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py tests/test_photo_pose_ui.py
   uv run --locked pytest -q --no-testmon tests/test_gpu_knn.py tests/test_performance_and_scheduling.py tests/regression/test_gpu_precision.py
   uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
   powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1
   ```
   Record SHA, operating system, actual exit code and JUnit/test counts. Fix concrete failures; do not only append more hypothetical tests.
3. Implement real camera near-plane triangle clipping (including bound checks), per-triangle screen-depth/z-buffer visibility, and independently verified occlusion/ROI clipping. Current coarse centroid grid can miss occluders with centroids far from the pixels they cover. Until exact visibility exists, surface the classification explicitly as approximate and avoid using it as immutable metrology evidence.
4. Test the full registered photo + two scan sources + approval confirmation + reload + conflict mutation path on a real and independent fixture set.
5. Perform clean Windows Tauri/NSIS/sidecar/offline E2E with independent STEP B-Rep readback; then 15 true CMM-measured physical reference objects with prefit held-out acceptance.

## P1 follow-up

- Calibrate a **pixel-resolution-dependent** minimum visible face footprint separately from purely mathematical zero-area degeneracy; preserve detail and prevent subpixel evidence from being overclaimed.
- Further optimize shared UV edge tests with geometric spatial indices and bounded ROI complexity.
- Benchmark million-face input memory/CPU and query kNN P50/P95 on actual CPU/GPU hardware.
- Reconcile REST/UI/CLI/MCP status and uncertainty fields; add mutation testing for each fail-closed output contract.

## Done policy

Every item requires source SHA, actual executed command, log/JUnit artifact, environment, and status `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN`, or `EXTERNAL_BLOCKED`. A code commit or isolated NumPy calculation cannot establish release readiness.
