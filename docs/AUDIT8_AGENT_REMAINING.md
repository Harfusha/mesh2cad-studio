# Scan2CAD Studio — Audit 8 implementation delta and next-agent work

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Date:** 2026-11-15  
**Baseline:** `7db5da5d3887516464efb62dcb87024de75e0bd7` (audit 7).  
**Evidence class:** **IMPLEMENTED_UNVERIFIED**. No complete green CI / installed Windows E2E has been observed.

**Newer work:** [AUDIT9_AGENT_REMAINING.md](./AUDIT9_AGENT_REMAINING.md) covers cancellation-safe direct point-cloud distance calculations, vectorized and bounded-memory ROI processing, and immutable kNN cache hash/snapshot atomicity. These changes are source-implemented but still need complete CI and Windows release testing.

This is a delta to [AUDIT5_AGENT_REMAINING.md](./AUDIT5_AGENT_REMAINING.md), not a replacement. Work directly against **the latest master HEAD**, not this file's baseline. Do not redo completed changes.

## Implemented in audit 8

1. **S2C-515, near-camera-plane guard**: `scan2cad_recovery/photo_projection.py` refuses review-only ROI projection if the face centroid is within the ROI but any vertex crosses behind the camera, returning `PHOTO_NEAR_PLANE_CLIPPING_REQUIRED`. This avoids falsely treating an unclipped triangle as visible. Regression tests in `tests/test_photo_projection.py` check a straddling near-plane triangle and an all-behind-camera triangle. **Proper homogeneous near-plane clipping and z-buffer remain OPEN.**
2. **S2C-503, workflow history longevity**: `scan2cad_recovery/photo_pose_review.py` scans the camera confirmation history in bounded 128-row batches, rather than looking at only the newest 128 total confirmations. A valid approval for the current project revision cannot be hidden merely by other photos' workflows. Regression test adds 140 unrelated newer records. **Database concurrency, browser/WebView2 reload, real data remain unverified.**
3. **S2C-505/533, concurrent kNN cache**: `scan2cad_recovery/gpu_pointcloud.py` protects the shared cKDTree cache against concurrent lookups, replacements, evictions, clearing and byte-accounting with `RLock`. Cached trees are still content-SHA-verified and copied from mutable input tensors (audit 7). A new stress test launches concurrent cached queries and evictions. **Exact resident memory accounting and concurrent unsafe tensor mutation are not solved.**

## Critical blockers (P0)

**P0-01: Get CI runners executing.** Prior completed runs reported all `frontend`, `python-windows`, `rust-check` as `failure` with **zero reported steps**. GitHub connector could not fetch job logs (404 `BlobNotFound`) or annotations (endpoint denied). Newer per-commit runs were queued or canceled under `cancel-in-progress: true`. First open GitHub Actions UI for the latest head, check runner availability, GitHub account billing/action minutes and repository restrictions, then review *actual* logs. Do not label this a code-test regression until runners ran a step. Do not weaken CI.

**P0-02: Execute the complete tests on latest head.** On Windows:
```powershell
uv sync --locked --extra test
uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
node --check web/app.js
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo check --manifest-path src-tauri/Cargo.toml
```
Prioritize newly changed:
```powershell
uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py tests/test_photo_pose_ui.py tests/test_mesh_sections_exact.py tests/test_performance_and_scheduling.py
```
Use measured PASS/FAIL, never only test existence as proof.

**P0-03: Independent installed Windows lifecycle + CAD E2E.** Install actual NSIS/Tauri/WebView2 build on a clean Windows 11 VM, import real scan, calibrate, reconstruct, user-confirm, export STEP, independently read real closed B-Rep, test OPEN_SURFACE refusal. Provide build SHA, installer SHA, logs and independent VM attestation. Do not issue a `PASS` receipt based only on host process staying alive or synthetic cube import.

**P0-04: Independent scan/photo/pose E2E.** From real photos and calibrated scans, check all image→3D ties, camera fit, UI review, explicit consent SHA/revision, projection, browser reload and after-source-change invalidation. Assess scenes with near-plane crossings and depth occlusion; current ROI method is explicitly approximate and fail-closed on unsupported clipping.

## P1 remaining algorithm and architecture

- **S2C-504:** Run full BVH exact geometric oracle against brute force, including microscopic, zero-length and rotated segments; stress large mesh section budgets.
- **S2C-505/533:** Measure SHA hashing and cKDTree copy cost; implement true byte-accounted bounded cache and safe concurrent tensor snapshot semantics under real GPU/CPU load.
- **S2C-506/507/508:** Coordinate GPU VRAM across processes and external llama.cpp / Ollama; in-process leases are not a cross-process guarantee.
- **S2C-510/511:** Verify GGUF loaded model by actual digest/runtime identity, not merely a matching /v1/models name.
- **S2C-512/513/514:** Persist per-photo K/lens distortion; physically grounded uncertainty instead of guessed millimetres.
- **S2C-515:** Bounded true triangle rasterization/depth visibility and proper homogeneous clipping, including partial faces, open topology and negative Z; don't claim certain visibility from one face centroid.
- **S2C-516–521/537:** Sign immutable release manifests and independently verify installer/VM identity.
- **S2C-522–526/534:** Consolidate scan/CAD/metrology domain paths across REST, MCP and CLI using versioned state transitions.
- **S2C-524/530/531:** Independent train/holdout split **before model fitting**, actual exported B-Rep topology/geometry oracle and dimension-aware tolerances.
- **S2C-529/535:** Reproducible benchmark suite, offline network traces and transparent runtime limitations.
- **S2C-538:** Physical CMM/provenance corpus with 15 independent reference measurements (last known verified count: 0/15).

## Definition of Done

Every issue needs a commit SHA, an independently executed test, an attributable runner/job log, and status `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN`, or `EXTERNAL_BLOCKED`. Never equate a green synthetic fixture with external physical certification. No `RELEASED` claim without trustworthy installed binary, scan→STEP evidence, green CI, and independent metrology.
