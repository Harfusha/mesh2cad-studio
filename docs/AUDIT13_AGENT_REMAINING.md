# Scan2CAD Studio — Audit 13: stale approvals, bounded vertex projection and local CI fallback

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Latest follow-up:** [AUDIT14_AGENT_REMAINING.md](./AUDIT14_AGENT_REMAINING.md) repairs duplicate-point kNN self identity across tiled and cKDTree backends and normalizes geometry coordinate dtype contracts. Check audit 14 before assigning remaining work.


Date: 2026-11-15  
Baseline: `a98131102c9f5b572cee8f42bf2241d094e6fe43` (audit 12).  
Status: **SOURCE IMPLEMENTED, PARTIALLY ISOLATED-TESTED, FULL PROJECT CI UNVERIFIED**.

Read this alongside `docs/AUDIT12_AGENT_REMAINING.md` and earlier audits. Use the latest master HEAD, not this baseline, when continuing work.

## Implemented this round

### AUD13-01 — camera pose confirmation TOCTOU guard

Files: `scan2cad_recovery/photo_pose_review.py`, `tests/test_photo_projection.py`.

- Previously `confirmed_photo_pose` checked project revision, loaded workflow receipt, performed expensive camera re-estimation, then returned approved pose. A concurrent transaction could bump project revision during re-estimation, leaving a stale confirmation trusted by callers.
- After checking the fresh pose fingerprint, it now reopens SQLite, rechecks the expected revision and verifies the same workflow is still CONFIRMED with identical serialized payload.
- Regression test deliberately bumps project revision during re-estimation, expects `PROJECT_REVISION_CONFLICT`.
- Another test revokes/changes the confirmation receipt during re-estimation, expects `PHOTO_POSE_CONFIRMATION_STALE`.
- The final transaction is short. It narrows, but cannot completely eliminate, the race between that last read and returning the result. Callers committing geometry must independently use the project revision CAS.
- **Tests added, not yet executed against the full checked-out repo.**

### AUD13-02 — vertex projections use bounded memory

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_topology_roi.py`.

- `_project_vertices` originally created full-scene camera coordinates and full-scene 4-column homogeneous/projection arrays. For multi-million-vertex scans, those temporary allocations were large.
- It now computes UV projections in `_FACE_CHUNK_SIZE=100_000` blocks. Preserves normalized camera projection and rejects vertices behind camera or with invalid homogeneous denominator.
- New test compares 200,003 points including chunk boundaries at indices 99,999, 100,000 and 100,001 with independent projective-camera oracle, including invalid/behind-camera vertices.
- **Actual independent isolated test executed in local Python/NumPy** on the exact newly authored chunked function: two tests passed. Verified 200k points and translated camera projection. The second test oracle produced harmless division warnings for deliberately invalid camera points; these were not the function under test.
- Full project pytest has **not** run.

### AUD13-03 — final revision check for persisted ROI proposals

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_projection.py`.

- `propose_project_photo_regions` already checked revision and photo/asset DB bindings before and after triangulated projection, then integrity-verified files. A concurrent project writer could commit while the final file hashes were being read.
- Added a final `store.check(... expected_revision)` after `verify_checked` for photo and all source meshes, before returning a proposal.
- Test injects a project revision bump during the final asset integrity check; API operation must reject with `PROJECT_REVISION_CONFLICT`.
- Again, final downstream geometry writes must independently use CAS.

### AUD13-04 — reproducible Windows local CI fallback

Files: `scripts/run_local_ci.ps1`, `tests/test_ci_contract.py`.

- One-command Windows fallback reproduces `uv sync --locked --extra test`, Chromium Playwright installation, **full pytest** with `SCAN2CAD_REQUIRE_BROWSER_E2E=1`, syntax checking of each `web/*.js`, `cargo fmt --check`, `cargo check`.
- Generates `reports/local-ci-summary.json` with exact Git SHA and per-step status, `reports/local-ci-junit.xml`, and `reports/local-ci-transcript.txt`.
- Continues to the next independent step after a failed step and exits nonzero if any required step failed.
- Optional `-Quick` uses selected regression tests and explicitly disables the browser E2E requirement; summary records `quick_mode=true`. **Never present a Quick run as a full release test**.
- Static contract tests ensure the mandatory commands, full-suite semantics, source SHA, logging and fail-closed exit status remain in the script.
- PowerShell is not available in the current analysis environment: **script is committed but has NOT been executed on Windows**. It must be validated there before relying on its output.

Run locally from repository root on Windows 11:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1
# Optional nonrelease smoke:
powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1 -Quick
```

If prerequisites are missing, the summary records `MISSING_EXECUTABLE` for each affected stage. Do not mark those stages as PASSED.

## Actual CI status / external blocker

- Latest fully inspected audit-12 run before these changes: `43747346824` for HEAD `a98131102c9f5b572cee8f42bf2241d094e6fe43`.
- All `python-windows`, `frontend`, `rust-check` jobs showed FAILURE with no steps or logs in the connected GitHub API. No evidence of actual Python/Node/Cargo execution. The GitHub Actions UI, account-level runner/billing limits and repository Actions policies require investigation.
- After this audit’s commits, check the actual latest HEAD workflow; never attach a stale failed run to a different commit.
- Native Windows installed Tauri/NSIS browser and STEP B-Rep E2E has not run; 15 independent physical CMM datasets remain outstanding (last verified count: 0/15).

## P0 next-agent tasks

1. **Execute the committed local CI script on a Windows 11 developer machine**. Capture full report files, validate the script itself, and make source fixes based on concrete test failures. Do not claim this has already happened.
2. Get GitHub Actions running with readable jobs; inspect account billing/runner provisioning/policy if all jobs fail before checkout. Do not disable required tests.
3. Execute all audit-8 through audit-13 regression suites and full project pytest on the final exact commit.
4. Implement verified homogeneous near-plane triangle clipping and bounded triangle-level depth visibility; the current ROI pipeline is conservative but centroid-based and approximate.
5. Validate a real photo+calibrated scan+multiscan registration workflow through UI reload and explicit SHA-confirmation, including concurrent updates.
6. Real independent Windows installer/sidecar and CAD STEP/B-Rep roundtrip test; no release status until signed evidence exists.
7. Independent physical scan/CMM acceptance: 15 real parts, train/holdout split before fitting, actual output STEP geometry oracle and provenance.

## Done criteria

Every claim must have an issue ID, exact source SHA, executed test command, JUnit/runner log, and status `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN` or `EXTERNAL_BLOCKED`. Small isolated NumPy demonstrations, static test definitions and source commits are not substitutes for full Windows E2E and independent metrology.
