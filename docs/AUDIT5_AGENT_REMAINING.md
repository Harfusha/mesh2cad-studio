# Scan2CAD Studio — audit 5 handoff for next development agent

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Updated:** 2026-11-15. **Baseline:** `66fb79c565b413bc11f8559dea1144646a9fa6ba`.
This document describes work **remaining after direct commits to `master`**, not a claim of a complete implementation or a passed build. Always inspect the actual latest HEAD and commit diffs before acting.

## Already changed in source; run tests before claiming VERIFIED

- S2C-501/527: pytest-testmon is opt-in, CI invokes `--no-testmon`.
- S2C-504: section distances use exact AABB/BVH pruning; additional fix removes incorrect 1e-18 squared-length floor for microscopic segments and guards overflows when spacing is extremely small. Tests added for zero-length, tiny segments and over-budget spacing. Full randomized oracle/benchmark still require execution.
- S2C-505/533: explicit-only cKDTree cache now uses **both tensor version and SHA-256 of actual content**, builds cKDTree on an isolated immutable copy (`copy_data=True`), with estimated 256 MiB cap. A standalone PyTorch/SciPy experiment verified that `tensor.data` bypasses `_version` and that a snapshot tree remains unchanged. Check memory accounting and real performance in the full suite.
- S2C-506/509: in-process VRAM leases are now atomically reserved and inputs validated. This is **not** a cross-process hard guarantee.
- S2C-507: main `get_torch_device()` observes `SCAN2CAD_FORCE_CPU`; extend to all GPU workers.
- S2C-510/511: llama.cpp inference refuses unverified or approximate model matches; test runtime digest, reload races and alias policy.
- S2C-513/514: Brown-Conrady camera correction uses camera intrinsics K; unsupported camera-center uncertainty in mm returns UNKNOWN/None.
- S2C-516/517/536: legacy v1 smoke receipts are rejected for offline E2E. User-set clean-VM flags are not independent attestations. Desktop lifecycle smoke cannot claim complete pass.
- S2C-502: installer acceptance script now exercises the existing REST API routes, isolated workspace and a labeled synthetic cube. **A real successful Windows E2E has not been demonstrated.**
- S2C-518–520/537: removed invented build SHA and unverified sidecar installer hash trust, distinguished physical measurement from formal certification.
- S2C-521/532: previously stored audit3 release report marked as HISTORICAL, not current.
- S2C-522: REST project create/list/get now delegate to ProjectService; service ID uses CSPRNG.
- S2C-523–525: CadService validates actual OCCT-imported geometry; MetrologyService/ScanService reject nonfinite/invalid inputs.
- S2C-531: validation train/holdout are measured against one frozen training-derived reference, pending real B-Rep oracle.
- S2C-528/535: README and AGENTS no longer claim unsupported Linux desktop or unverified zero outbound network traffic.

## Audit 6 follow-up (2026-11-15) — direct GitHub changes, NOT YET VERIFIED IN CI

- S2C-503 / photo pose: new `scan2cad_recovery/photo_pose_review.py` persists a hash-bound, one-revision user-approval workflow. REST `POST /api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirm`, MCP `project_confirm_photo_camera_pose`, and GUI button are connected. `propose_project_photo_regions` now requires `confirmed_pose_workflow_id` and recalculates/rechecks source binding before read-only projection. New regression tests cover review hash, stale revision and REST/MCP paths. **Implementation present; full browser/Windows/physical test unverified.**
- S2C-506/507/508 / GPU: `GPUScheduler.lease_vram` now establishes a context-local admitted backend, which `gpu_pointcloud.get_torch_device()` reads; the actual `smart_gpu_reconstruct` REST path now holds a lease during `SmartGPUEngine.process_and_reconstruct()` and records admitted backend where the engine exposes execution metadata. Multithread and exception release tests added. Still not cross-process or external llama.cpp coordination.
- S2C-515 (partial): photo ROI detection now includes triangle-polygon intersection after bounding-box filtering, handling crossing triangles and collinear boundaries. Depth visibility still uses a **coarse centroid grid** and is not an exact raster visibility solver.
- S2C-530/531 (partial): `acceptance_validator.py` no longer presents post-fit subsampling of a model already trained on the entire scan as independent holdout. It now reports `IN_SAMPLE_SUBSAMPLED`, `holdout_validation_residual_rms_mm: null` and `topology_verified_on_exported_brep: false`. Tests assert these honesty gates. Real holdout must split BEFORE reconstruction and validate the actual exported B-Rep.
- Keep future S2C-503 tasks scoped to integrated real UI browser E2E, durable UX across navigation/reload, source-binding security adversarial tests and optional immutable pose serialization, not reimplementation of the already delivered API.
- Do not count a purely synthetic imported scan or papered-over failing test as evidence that the real 3D scanner + photo workflow works.

## Audit 7 follow-up — further direct GitHub implementation, NOT full release verification

- **Photo pose rehydration**: `photo_pose_review.py` now stores the approved full pose snapshot in a confirmed workflow, checks the snapshot hash, rechecks live photo/scan/registration bindings, and provides `active_photo_pose_confirmation()`. New REST `GET .../camera-pose/confirmed`, MCP `project_get_confirmed_photo_camera_pose`, GUI `restoreConfirmedPhotoPose()`. Tests exercise browser reload contract, project revision expiration, snapshot tampering and fresh Store instances.
- **kNN content integrity**: cached tree key now checks SHA-256 on real tensor contents on every cached use; tree constructor uses `copy_data=True`. Tests specifically mutate through `tensor.data` without bumping tensor `_version`.
- **Exact geometry corner cases**: degenerate segment remains a point; nonzero microscopic segment uses its true squared length; sample budget rejects floating overflow *before* int64 casting.
- **ROI boundary correctness**: `photo_projection.py` now detects polygon/triangle intersections even when a triangle centroid is outside the image; these faces are labeled AMBIGUOUS (not incorrectly visible) until a proper depth rasterizer exists. Intersection work is bounded by candidate-triangle and polygon complexity.
- **Malformed approval safety**: non-object or invalid JSON in historic pose workflows is ignored during discovery or refused with a typed conflict during direct lookup, rather than crashing the API.
- **Runtime/CI blocker**: latest known completed CI prior to this batch still had three failed jobs (`frontend`, `rust-check`, `python-windows`) with `steps: []` and unavailable logs. Diagnose runner provisioning, Actions spending/usage limits and workflow permissions from the GitHub Actions UI; do not infer a test failure without a runner log.
- **Verification level**: code committed and additional regressions committed; project-wide tests and native Windows GUI E2E have **not** been executed successfully. One isolated PyTorch/SciPy behavior demonstration passed, which is not equivalent to a full test.

## Audit 8 follow-up

**See [AUDIT8_AGENT_REMAINING.md](./AUDIT8_AGENT_REMAINING.md) for the current detailed delta and next-agent work.** This update adds: fail-closed near-plane ROI projection and regression tests, bounded-batch recovery of approved photo poses after more than 128 historical workflows, and thread-safe shared cKDTree cache operations and concurrent stress tests. These changes are **IMPLEMENTED_UNVERIFIED** until executed on exact HEAD. GitHub runner/log accessibility remains an external verification blocker.

## P0 — complete before other work

1. **CI:** capture real runner/job logs and make Windows Python/Rust and Linux frontend checks green on exact HEAD. Prior jobs repeatedly reported `failure` with `steps:[]`; reason was not available. Check runner availability/settings before assuming code failures.
2. **Photo pose integration validation:** persisted immutable confirmed pose + REST/MCP/UI reload retrieval are implemented; run full browser and Windows E2E, verify automatic recovery from real annotated photos and multiple registered scans, session races, hash/revision binding. Keep `user_confirmed` fail-closed.
3. **Exact geometric metrology:** run BVH random/adversarial oracle, degenerate and zero-length segments, rotation/translation invariance and 10k×500 performance without sacrificing exactness.
4. **Windows E2E:** run actual NSIS/Tauri/WebView2 and frozen sidecar with a representative scan. Verify import -> calibration -> reconstruction -> candidate review -> valid closed-solid STEP download and independent readback, alongside OPEN_SURFACE negative case. Correct real defects encountered.
5. **GPU:** core smart reconstruction now uses a context-local in-process lease and CPU fallback; validate hardware execution and multithread stability. Extend admission to cross-process workers and external AI runtimes or explicitly downgrade capability status. Add GPU-specific runtime probes on target Windows/NVIDIA machine.

## P1 — essential production closure

6. S2C-507/508: shared ComputeContext + GPU scheduler across RANSAC, normals, metrology and reconstruction; verify forced CPU and external-memory behavior.
7. S2C-510/511: exact runtime GGUF/digest identity and stability across requests.
8. S2C-512/513/514: persist per-photo K, distortion and source binding; calibrated camera poses and real uncertainty/UNKNOWN state.
9. S2C-515: polygon overlap, collinear segments, out-of-viewport centroid uncertainty and work budget now implemented; still need exact-ish bounded occlusion/visibility oracle beyond coarse centroid grid, with CPU/GPU performance, camera clipping and adversarial imagery.
10. S2C-516–521/532/537: signed release manifest and independently attested clean Windows VM, host vs desktop vs full E2E receipts with build/installer SHA binding. Keep formal certification distinct from 15 physical tests.
11. S2C-522/523/525/526/534: migrate scan/candidate/metrology REST, MCP and CLI paths to shared domain services, preserving CAS, SHA, event history, OPEN_SURFACE vs SOLID.
12. S2C-524/530/531: placeholder holdout/certification claims are now removed; implement a genuine pre-fit train/holdout split, B-Rep geometry distance oracle, exported topology checks and dimension-aware tolerance methodology.
13. S2C-533: immutable cKDTree snapshot + per-call content hash now implemented; measure throughput, RSS and VRAM, enforce a byte-accurate bounded LRU and stress GC/alias/view mutability under real pipeline.

## P2 — finish and verify product quality

14. S2C-528: clean Windows installation instructions; Linux source-only explicitly experimental until proven.
15. S2C-529: representative real/synthetic benchmark suite with accuracy, P50/P95, RSS/VRAM, CPU/GPU parity.
16. S2C-535: offline network trace incl. optional AI runtimes, privacy transparency.
17. S2C-538: three real workflows including parametric editable B-Rep, photographs + multiscan and external CAD verification.

## External blockers, never fake

- Independently measured physical/CMM reference corpus (the last published report said 0/15).
- Trusted clean Windows VM and signing/attestation infrastructure.
- Representative real Ferret scan and reference photos; real installed GPU/AI runtime for contention validation.
- External CAD readback of actual parametric solids.

## Minimum commands (Windows)

```powershell
uv sync --locked --extra test
uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo check --manifest-path src-tauri/Cargo.toml
```

Do not change failing test expectations merely to make CI pass. A code change is IMPLEMENTED_UNVERIFIED until tests are actually executed. Document each audit ID `S2C-501..538` with commit SHA, test evidence and status; if physical evidence is missing, use EXTERNAL_BLOCKED. No claim of RELEASED/certified without independent proof.
