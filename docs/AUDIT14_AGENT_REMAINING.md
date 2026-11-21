# Scan2CAD Studio — Audit 14: kNN self-identity and numerical consistency

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Newer continuation:** [AUDIT15_AGENT_REMAINING.md](./AUDIT15_AGENT_REMAINING.md) adds immutable query/index snapshots, dense-output limits, adaptive tiles and cross-backend numerical regressions. Read audit 15 before assigning further tasks.


**Date:** 2026-11-15  
**Audit 13 baseline:** `27c4e8f9cb90efaa8c7e3d61dfc6149db854162c`.  
**Source changes:** `0a3308a34e9a3b3217ba56d38000833159f8fc87`, `7c9b9f69bfb91e769ae75d86e39da1fded3bfa2f`, `9c740ecb898808e326efb1965391065cdf96574b`.  
**Status:** `IMPLEMENTED_UNVERIFIED` (complete repo pytest, actual Windows CI and installer E2E cannot be certified).  
Read with `AUDIT13_AGENT_REMAINING.md` and earlier audits. Do not infer successful tests from source commits.

## Reproduced bug and fixes

### AUD14-01 (P0) — duplicate vertices cause cKDTree to return another vertex as 'self'

File: `scan2cad_recovery/gpu_pointcloud.py`.

**Reproduction:** `scipy.spatial.cKDTree` over seven identical points at (0,0,0) plus another at (1,0,0). Query for the point with reference index 5. Without explicit tie-priority, the plain tree query with `k=1` returned reference index 0 instead of 5. With `k=2`, it returned indices `[1,0]`. Both have zero coordinate distance but break identity-sensitive self-neighbor workflows.

**Implementation:**

- Explicitly validate `query_indices` are 1D `torch.int32` or `torch.int64`, correct length/device and in reference range.
- Check every explicitly provided point/index map against the actual reference coordinates, in chunks. A forged or stale index is no longer allowed to force a zero distance. Throws `KNN_QUERY_INDICES_COORDINATE_MISMATCH` if a point does not equal `reference_points[query_index]`.
- `cKDTree` query ranks the *validated* self reference first even where SciPy ties by coordinate and omits that vertex from its returned top-k. The last returned tie is replaced if needed; the remaining k−1 neighbors keep their relative nearest-first order.
- The automatically generated self map for queries using the same tensor object avoids the expensive redundant equality check.

### AUD14-02 (P0) — tiled top-k can discard self among many zero-distance ties

File: `scan2cad_recovery/gpu_pointcloud.py`.

- Query/reference tile processing previously computed exact zero for self but selected `torch.topk` among many other zeros. The self index could be dropped before its reference tile was processed.
- Selection now uses a **temporary ranking key** of negative infinity for the already-verified self index, while gathering the original nonnegative distances into the final result. Thus no negative infinity leaks to callers, and self remains first across all tile boundaries.
- Regression tests parametrized for `tiled`, `kdtree`, `kdtree_cached` and `k=1,2,3` cover both self identity and nonnegative distances.

### AUD14-03 (P0) — invalid explicit self-map and inconsistent point dtype

Files: `scan2cad_recovery/gpu_pointcloud.py`, `tests/test_gpu_knn.py`.

- Incorrect explicit `query_indices` now fail instead of assigning false-zero distance; tests exercise the rejection on all three backends.
- Reject bool, float and int16 query index tensors and invalid bool/floating values of k.
- Reject integer, float16, bfloat16 or mixed reference/query coordinate dtypes. Both supported geometry backends now require matching `torch.float32` or `torch.float64`, rather than silently switching precision on the cKDTree path.
- Regression verifies that reference points at 1e12, 1e12+0.125 and 1e12+0.5 (mm) preserve distances [0, 0.125, 0.5] as float64 across tiled, cKDTree and cached cKDTree.

## Verification actually performed

- **Standalone local SciPy/PyTorch reproducer**: plain cKDTree omitted explicit index 5 among seven duplicate zero-distance points.
- **Standalone local Python implementation of the corrected ranking logic**: all combinations of `k=1,2,3` produced self-first for reference indices [5,7] in both cKDTree and tiled ranking.
- **Standalone local PyTorch direct distance check**: float64 coordinates around 1e12 retained [0,0.125,0.5] after common-origin rebase.
- These demonstrations use a minimal isolated implementation and are **not** imported execution of the actual repository source or pytest tests. New repository tests are **added**, not verified successful on a repository checkout.

## Critical outstanding actions

1. **CI availability (EXTERNAL_BLOCKED):** prior audited workflow run `43748394311` (`27c4e8f`) completed with failure in `python-windows`, `frontend`, `rust-check`, yet all jobs had no step records or artifacts. Inspect the GitHub Actions UI for runner provisioning, account billing/usage and repository Actions policy. Do not assume Python tests failed without a log.
2. **Execute targeted kNN tests** at latest source SHA. Include new AUD14 tests, audit7–audit10 cache races, full 200k+ vertex and ROI tests. Record pytest JUnit and environmental parameters.
3. **Execute full Windows local fallback** `powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1` and commit a sanitized summary + JUnit results or attach artifacts; run the nonrelease `-Quick` mode only as a separate smoke check.
4. **Benchmark kNN performance and memory** on real RTX 5070 Ti and CPU for 100k, 1M and 2M point clouds: hot-cache hash overhead, tensor transfers, SciPy memory and query throughput. Record P50/P95/peak RSS/VRAM.
5. **Geometry correctness remains P0:** homogeneous triangle clipping and true per-triangle visibility, real photo/camera confirmation reload, independent exported STEP/B-Rep CAD validation, clean Windows Tauri/NSIS installation and offline trace.
6. **Independent physical metrology remains P0:** 15 independently measured real parts/CMM, true holdout before fitting (last supported evidence: 0/15).
7. **Further kNN contract checks (P1):** explicitly define identical-coordinate duplicates without query_indices; add property-based oracle parity and concurrent external query/reference mutation tests. All explicitly mapped self results must be zero, stable and nonnegative.

### Commands

```powershell
uv sync --locked --extra test
uv run --locked pytest -q --no-testmon tests/test_gpu_knn.py tests/test_performance_and_scheduling.py tests/regression/test_gpu_precision.py
uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py
uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
node --check web/app.js
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo check --manifest-path src-tauri/Cargo.toml
powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1
```

**Acceptance rule:** each item requires an exact source SHA, actual command and result log, and `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN` or `EXTERNAL_BLOCKED`. Do not confuse isolated numerical demonstrations with a fully validated release.
