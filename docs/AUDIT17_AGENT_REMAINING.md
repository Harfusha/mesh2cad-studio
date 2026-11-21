# Scan2CAD Studio — Audit 17: zero-area photo faces and preallocation mesh limits

> **Archivní auditní snímek k 16. 11. 2026.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); novější běhy hledej v release evidence a trasovatelnosti.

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

- Source and regression tests for earlier audit items are committed directly to master. Current follow-up commit `05ed86e` is local and not pushed.
- GitHub Actions owner state remains unavailable: `gh run list` reports no CLI authentication, and public fetch of issue #1 returns HTTP 404. Prior audit evidence showed failed runs without usable steps/logs; owner-side billing, runner provisioning and repository Actions policy remain unverified.
- Full marker-based pytest suites and the native PowerShell CI runner passed locally at commit `05ed86e`; no clean Windows installer test, independently read STEP output, or physical CMM validation was performed.
- The 15 independently measured physical parts required for release acceptance remain unevidenced (last supported 0/15).

## Remaining P0 release gates

1. **EXTERNAL_BLOCKED — GitHub Actions.** Inspect owner billing/usage, runner provisioning and repository Actions policy; restore readable run steps/artifacts under [issue #1](https://github.com/Harfusha/mesh2cad-studio/issues/1). Local `gh` has no authentication; public issue fetch returns HTTP 404. Keep quality gates enabled.
2. **VERIFIED — local test matrix, commit `05ed86e`.** Full `not browser` and `browser` suites, JS syntax checks, Rust format and Cargo check passed. Clean local runner returned `PASSED`/exit 0; exact command, environment, JUnit paths and counts are below.
3. **IMPLEMENTED_UNVERIFIED — photo visibility.** Near-plane clipping, image bounds, bounded per-triangle depth sampling and explicit approximate/unknown classification are implemented. Exact pixel coverage/occlusion and an independent ROI oracle remain open; do not use approximate visibility as immutable metrology evidence.
4. **OPEN — integration fixture.** Test registered photo + two scan sources + approval confirmation + reload + conflict mutation on a real, independent fixture set.
5. **OPEN — release/physical acceptance.** Clean Windows Tauri/NSIS/sidecar/offline E2E, independent STEP B-Rep readback and 15 CMM-measured physical references with prefit held-out acceptance. Current evidence: 0/15.

## P1 follow-up

- Calibrate a **pixel-resolution-dependent** minimum visible face footprint separately from purely mathematical zero-area degeneracy; preserve detail and prevent subpixel evidence from being overclaimed.
- Further optimize shared UV edge tests with geometric spatial indices and bounded ROI complexity.
- Benchmark million-face input memory/CPU and query kNN P50/P95 on actual CPU/GPU hardware.
- Reconcile REST/UI/CLI/MCP status and uncertainty fields; add mutation testing for each fail-closed output contract.

## Done policy

Every item requires source SHA, actual executed command, log/JUnit artifact, environment, and status `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN`, or `EXTERNAL_BLOCKED`. A code commit or isolated NumPy calculation cannot establish release readiness.

## Local follow-up 2026-11-15 (working tree based on `f2dae88`)

Implemented the Audit 17 P0-3 visibility follow-up in `scan2cad_recovery/photo_projection.py` with regression coverage in `tests/test_photo_projection.py`:

- Triangles crossing the camera near plane are clipped and remain reviewable as UNKNOWN where the original face crosses the plane; bounded batch processing continues past such faces.
- Vertex, centroid, and triangle projection use the same positive near-plane threshold.
- Projected triangles are clipped to the image rectangle before depth sampling. The bounded per-triangle sample-center depth buffer detects off-center occluders that the old centroid tile could miss.
- Visibility metadata identifies `BOUNDED_TRIANGLE_DEPTH_BUFFER` and explicitly reports that the result is approximate. Partial, near-plane, subpixel, and budget-limited cases remain uncertain rather than being certified visible.
- Targeted verification on this checkout: `uv run --locked --no-sync pytest -m "unit or integration" --no-testmon -q --tb=short tests/test_photo_projection.py tests/test_photo_topology_roi.py tests/test_photo_pose_ui.py` — **66 passed**, one existing Starlette/httpx deprecation warning (2026-11-15).

This does not independently verify exact pixel coverage/occlusion, the full registered-photo/two-scan approval and reload path, the full test suite, CI, installer/STEP readback, or physical CMM acceptance. The changes are local and uncommitted; they are not evidence of release completion.

## Verification update 2026-11-16 (working tree based on `f2dae88`)

- `uv run --locked --no-sync pytest -m "not browser" --no-testmon --tb=short -q` — **1586 passed, 6 skipped, 86 deselected; 44 subtests passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync pytest -m browser --no-testmon --tb=short -q` — **85 passed, 1 skipped, 1592 deselected**, one existing Starlette/httpx deprecation warning.
- `node --check` — all **15** `web/*.js` files passed.
- `cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check` — passed.
- `cargo check --manifest-path src-tauri/Cargo.toml` — passed.
- `git diff --check` — passed before this documentation-only update.

The aggregate Python runs supersede the “no full test suite” statement above. CI runner changes and later execution are recorded below. Installer/STEP readback and physical CMM acceptance remain unverified.

## CI and regression follow-up 2026-11-16

- Updated `.github/workflows/ci.yml` and `scripts/run_local_ci.ps1` to split pytest into explicit `not browser` and `browser` marker runs with separate JUnit reports. Both sync the existing `gpu` extra because 11 collected test modules import Torch; `uv sync --extra test` alone removes Torch and fails collection.
- Updated the local CI contract test for the new step names, marker arguments, and report paths.
- Full non-browser rerun after these changes: `uv run --locked --no-sync pytest -m "not browser" --no-testmon --tb=short -q` — **1586 passed, 6 skipped, 86 deselected; 44 subtests passed**; one existing Starlette/httpx deprecation warning. The ConPTY lifecycle test now waits up to five seconds for its echo marker and closes the process in `finally`; three isolated repeats and the full suite passed.
- Full browser suite through the local runner: **85 passed, 1 skipped**. All 15 `web/*.js` files passed `node --check`; Rust `cargo fmt --check` and `cargo check` passed.
- Clean-checkout local runner: `powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1 -SkipBrowserInstall` — exit **0**, summary **PASSED**, source SHA `05ed86eb141e1b9a03cab52c554932b4d0ddc080`, working tree `CLEAN`, Windows `10.0.26300.0`, PowerShell `5.1.26100.9818`. Browser installation was skipped; existing Chromium ran browser suite.
- JUnit: `reports/local-ci-non-browser.xml` — **1636 testcases, 0 failures, 0 errors, 6 skipped** (includes 44 subtests); `reports/local-ci-browser.xml` — **86 testcases, 0 failures, 0 errors, 1 skipped**. Runner also passed all 15 JS syntax checks, Rust format and Cargo check.
- Commit `05ed86e` remains local and is not pushed.
- GitHub Actions remains unverified for the authentication/visibility reasons above. No clean installer/NSIS/sidecar/offline E2E, independent STEP B-Rep readback, or physical CMM acceptance (0/15) was performed.
