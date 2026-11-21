# Scan2CAD Studio — Audit 16: fail-closed local CI evidence and early kNN resource checks

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Follow-up:** [AUDIT17_AGENT_REMAINING.md](./AUDIT17_AGENT_REMAINING.md) prevents zero-area/edge-on projected faces from being treated as certain photo evidence and bounds unused-vertex payloads before allocation. Review audit 17 before assigning new work.


**Date:** 2026-11-15  
**Baseline:** `f6c281bd8538d90da981b87e283dbbe3de6047d4` (audit 15).  
**Status:** `IMPLEMENTED_UNVERIFIED` — code committed; GitHub Actions still fails before exposing runnable job steps and project-level tests/Windows E2E have not been successfully executed or evidenced.  
**External blocker:** [P0 GitHub issue #1](https://github.com/Harfusha/mesh2cad-studio/issues/1).  
Read audits 13–15 for prior implementation history; this document is the new incremental handoff.

## 1. Implemented work

### AUD16-01 (P0): Windows CI can no longer report untrustworthy PASS

**Files:** `scripts/run_local_ci.ps1`, `tests/test_ci_contract.py`.

Problems found in the existing audit-13 fallback runner:
- An exception during `Get-ChildItem web/*.js` or other script-level operations could enter `finally` and emit `status=PASSED` if all previously recorded steps passed; the enclosing PowerShell might then exit with an exception, leaving **contradictory JSON evidence**.
- Missing `git` or inaccessible commit could leave `source_sha=UNKNOWN` while the summary still said `PASSED`.
- A dirty worktree meant that tests might not exercise the source identified by the SHA.
- A failure starting or stopping the transcript could leave a nominal PASS without reliable logs.

Changes:
1. Top-level unexpected errors now mark `runner-exception=EXCEPTION`, record `unexpected_error`, and force final exit 1.
2. Require a full 40-character hexadecimal Git SHA; otherwise `source-revision=MISSING_GIT_SHA`.
3. Check `git status --porcelain --untracked-files=normal` both **before and after** running tests. If git status fails or the worktree is dirty, mark `source-worktree=GIT_STATUS_FAILED` or `DIRTY` and reject PASS. The `reports/` folder is already gitignored.
4. Start-Transcript failure marks `transcript=UNAVAILABLE`. Transcript finalization happens *before* summary calculation and a stop failure marks `transcript=STOP_FAILED`. No false PASS due to missing diagnostics.
5. The JSON receipt now contains `working_tree_status` and `unexpected_error` alongside per-step statuses and SHA.
6. Added Python static regression contracts for all of the above, including checking that the pre/post git worktree probes both occur and that transcript finalization precedes summary status.
7. Added `test_audit16_windows_ci_script_parses_in_native_powershell`, which uses the native `System.Management.Automation.Language.Parser.ParseFile` to reject invalid PowerShell syntax. It skips only when PowerShell isn't installed (for example on the local Linux model environment), so a Windows developer/CI run should really parse the file.

**Important:** The script was inspected and replaced with a well-formed version after a source-edit mistake in an intermediate audit-16 commit. The final source has one `finally` block, one `Invoke-CiStep` function, and source/runner checks. This does *not* constitute execution with PowerShell or a passing test.

**Runnable command on Windows 11:**
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1
```
Do not use `-Quick` to certify release readiness: that mode intentionally disables the browser E2E requirement.

### AUD16-02 (P1): reject overlarge kNN result before O(N) self-map verification

**Files:** `scan2cad_recovery/gpu_pointcloud.py`, `tests/test_gpu_knn.py`.

Audit 15 introduced `MAX_KNN_OUTPUT_ELEMENTS = 8_388_608` to cap the dense `len(points) × k` result; however, the guard was placed *after* the potentially costly clone and coordinate-by-coordinate validation of user-supplied `query_indices`. An invalid >8M-output request could waste time and memory before being rejected.

The output-size guard and `max_tiled_comparisons` validation now run before snapshotting/validating index mappings. A new regression test injects `torch.equal` that deliberately fails if coordinate validation occurs before a 4,097×4,097 result is refused with `KNN_OUTPUT_RESOURCE_LIMIT`.

This change preserves existing range/type checks and exact-map verification for admitted requests, cached/noncached KDTrees and GPU-tiled paths.

## 2. Verified evidence versus unknowns

- GitHub repository HEAD and comparisons were checked through the connected GitHub API; source modifications and tests are committed to master.
- Latest checked workflow before this document: `43757916026` on `68271ee796223f220bf5d1cca285b30159584a1d`, `completed/failure`.
- Prior run `43756717525` on audit-15 SHA `f6c281bd...` also failed all `frontend`, `rust-check`, `python-windows` without accessible job steps or artifacts. **The root cause is not established** and cannot honestly be attributed to source code.
- The local model container cannot fetch the private GitHub repository through Git HTTPS (DNS resolution unavailable), and no `pwsh`/`powershell` executable is installed. **No real repository-wide pytest, Windows PowerShell run, GitHub Actions job log or actual Tauri/E2E verification was performed in audit 16.**
- Existing isolated NumPy/SciPy/PyTorch snippets from earlier audits are not evidence that current source regressions passed.

## 3. Owner action: resolve external CI blocker

GitHub issue: https://github.com/Harfusha/mesh2cad-studio/issues/1

1. Open the failed Actions run in GitHub UI and inspect the workflow-level message about jobs, runner provisioning, permissions, spending limits and billing.
2. Check account/repository Actions settings and Windows/Linux runner policy; do not assume actual code compilation ran without step records.
3. Obtain a workflow with readable steps, JUnit and diagnostic artifacts on one exact SHA. Do not suppress jobs or loosen gates.
4. On Windows in the meantime, execute full `scripts/run_local_ci.ps1` from a **clean cloned checkout** at the same SHA and attach `reports/local-ci-summary.json`, `reports/local-ci-junit.xml` and `reports/local-ci-transcript.txt`.

## 4. Next-agent P0 tasks

1. **Execute new audit-16 and prior regression tests.** At the latest HEAD run:
   ```powershell
   uv sync --locked --extra test
   uv run --locked pytest -q --no-testmon tests/test_ci_contract.py tests/test_gpu_knn.py tests/test_performance_and_scheduling.py tests/regression/test_gpu_precision.py
   uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py tests/test_photo_pose_ui.py
   uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
   node --check web/app.js
   cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
   cargo check --manifest-path src-tauri/Cargo.toml
   ```
   Report command, exit code, tests pass/skip/fail, OS, CPU/GPU, exact SHA, logs.
2. **Restore GitHub Actions execution** and close issue #1 only on confirmed successful runs with logs, not on CI source edits alone.
3. **Actual photo/mesh geometry verification:** homogeneous near-plane clipping, exact per-triangle visibility, bounded z-buffer, ROI boundaries and distinct VISIBLE/UNKNOWN/OCCLUDED semantics. Existing centroid-depth heuristic is not independently certified.
4. **True Windows installer E2E:** independent clean Windows 11 VM, Tauri/NSIS, sidecar/Chromium, offline trace, scan→registration→camera review→CAD→STEP, external B-Rep readback and roundtrip.
5. **Independent physical metrology:** 15 real CMM-measured parts with prefit holdout and chain-of-custody/provenance; last supported count is 0/15.

## 5. P1 follow-up optimization

- Benchmark GPU kNN across actual RTX and CPU clouds (100k/1M/2M), distinct/duplicate points, cold/warm SHA cache, P50/P95 throughput, peak RSS and VRAM.
- Specify deterministic global tie ordering among equal-distance **non-self** neighbors across tiled and SciPy backends; current code guarantees validated self identity but not full deterministic duplicate ordering.
- Add property-based differential tests over randomized and adversarial point clouds, mutable tensor aliasing, and GPU external process contention.
- Surface detailed UNKNOWN coverage and consistent geometry provenance in REST/UI/MCP/CLI without implying a photo alone proves unobserved scan geometry.

## Definition of done

For each row provide exact commit SHA, reproduced test command, actual log/JUnit artifact, platform/hardware, and one of `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN` or `EXTERNAL_BLOCKED`. Source-only changes cannot be marked tested or release-ready.
