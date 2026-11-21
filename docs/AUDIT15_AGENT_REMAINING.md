# Scan2CAD Studio — Audit 15: safe kNN snapshots, output limits and adaptive tiling

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Newest continuation:** [AUDIT16_AGENT_REMAINING.md](./AUDIT16_AGENT_REMAINING.md) hardens clean-SHA Windows CI evidence, creates a traceable Actions blocker and moves kNN resource refusal ahead of expensive index validation. Read audit 16 before continuing.


Date: 2026-11-15
Base SHA: `093ee6d31ad5ef767e60582309c4315b11102d8d` (audit 14)
Status: **IMPLEMENTED_UNVERIFIED** (full project pytest, Windows installer, and CI logs remain unavailable)
Context: follow `AUDIT14_AGENT_REMAINING.md` and earlier handoffs. Check current master, not the base SHA, before edits.

## Completed source changes

### AUD15-01 — cap dense kNN outputs and validate comparison budgets

Files: `scan2cad_recovery/gpu_pointcloud.py`, `tests/test_gpu_knn.py`.

- Introduced `MAX_KNN_OUTPUT_ELEMENTS = 8_388_608`. Reject requests where `len(points) * k` exceeds this limit **before** selecting either KDTree or tiled backend or allocating the dense distance/index outputs. Return `KNN_OUTPUT_RESOURCE_LIMIT`.
- Existing pairwise tile cap is *not* sufficient to bound final dense N×k output. The two output matrices alone require approximately 12–16 bytes per cell; intermediate KDTree ranking and tiled top-k buffers increase peak RSS.
- Reject zero, negative, floating, bool and nonfinite `max_tiled_comparisons` with `KNN_COMPARISON_BUDGET_INVALID`; it must be a positive Python integer.
- New tests verify early failure for 4097×4097 results on tiled, kdtree, kdtree_cached and auto; normal 3×3 outputs remain valid.

### AUD15-02 — freeze cKDTree query coordinates and explicit self indices

Files: `scan2cad_recovery/gpu_pointcloud.py`, `tests/test_gpu_knn.py`.

- Prior audit 9 made cached KDTree references use a frozen content-hashed point snapshot; audit 10 made same-tensor cached self-queries use this snapshot too.
- **Newly found race:** independently supplied CPU query tensor is converted via `points.detach().numpy()`, which *aliases live tensor storage*. A writer modifying query.data during hashing/tree construction could change the coordinates after the explicit identity map was validated; subsequent self-priority override would fabricate a distance zero for a location that the caller did not originally request.
- Freeze query coordinates into a private contiguous NumPy copy for *all* cKDTree invocations.
- Immediately before zero-distance self ranking, compare the frozen query coordinates against the **frozen actual tree** data at mapped indices. If not exactly equal, reject with `KNN_QUERY_INDICES_COORDINATE_MISMATCH`.
- Freeze validated query_indices into a private detached clone. Even duplicate-coordinate reference vertices with different IDs cannot induce identity drift when the caller changes the provided indices after validation.
- Added reproducible source regression tests: mutate live query on hash hook; mutate query during noncached tree construction; mutate explicit index identity from 5 to 1 during hash while both reference points are geometrically identical. The in-flight operation must preserve the original identity/distance.
- **Limit:** because tensors are mutable and lack external ownership locks, mutation during the **initial snapshot copy** remains undefined. To guarantee atomic cross-thread multi-tensor snapshots, callers must synchronize writes. We neither claim nor implement cross-process atomicity.

### AUD15-03 — automatically shrink oversized pairwise tiles

Files: `scan2cad_recovery/gpu_pointcloud.py`, `tests/test_gpu_knn.py`.

- An explicit `query_chunk_size=4096`, `reference_chunk_size=4096` creates 16,777,216 comparisons, more than the hard 8,388,608 inner distance cap; previously the inner kernel could abort the whole query despite a valid `N×k` output.
- Derive an effective query chunk as `min(query_chunk_size, max(1,len(points)), MAX_PAIRWISE_DISTANCE_ELEMENTS)`. Derive reference chunk as the minimum of caller request and `max(1, MAX_PAIRWISE_DISTANCE_ELEMENTS // effective_query_chunk)`.
- Expose effective sizes in the optional stats dictionary.
- Test reduces the same global distance cap to 40 and checks that 7 queries × 13 reference points run with tiles 7×5 and preserve the independent nearest-neighbor oracle.
- Test data were made nonuniform to avoid equidistant-neighbor ordering ambiguities.

### AUD15-04 — randomized cross-backend numerical oracle

File: `tests/test_gpu_knn.py`.

- Two fixed seeds, `float64` reference clouds of 67 points, 9 validated mapped queries, and `k in {1,3,7}`; runs against tiled, cKDTree, cached cKDTree and auto.
- Compare exact index arrays and 1e-11-tolerance distances against direct Euclidean `torch.cdist`/argsort on nondegenerate random positions.
- Actual **standalone** local Python/SciPy/PyTorch check performed for both seeds and all three k values; the KDTree identity-priority algorithm yielded the same index arrays as the direct oracle. A separate smoke verified nonuniform test points had no ties at the k=3 cutoff.
- **Not a project pytest:** the private GitHub repo has not been cloned into the runtime; user should not interpret this standalone check as executed `tests/test_gpu_knn.py`.

## Verification constraints

- Latest audited CI prior to these commits: workflow `43750782382` at `093ee6d`, all three jobs `python-windows`, `rust-check` and `frontend` reported `failure`, but there were no step records/logs or artifacts.
- During audit 15, GitHub Actions runs for intermediate commits also reported failure rapidly. Check the final run on the exact HEAD. The available connector cannot access repo-level runner/billing/permission diagnostics. This failure pattern does **not** establish that Python, Node or Cargo code failed.
- An additional local Windows fallback already exists at `scripts/run_local_ci.ps1`. It has not been executed on Windows in this session.

## Priority tasks for the next implementation agent

1. **P0 — actually execute the tests** on an authorized checkout at final exact SHA. Run:
   ```powershell
   uv sync --locked --extra test
   uv run --locked pytest -q --no-testmon tests/test_gpu_knn.py tests/test_performance_and_scheduling.py tests/regression/test_gpu_precision.py
   uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py
   uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
   powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1
   ```
   Capture source SHA, runner/platform, JUnit logs and actual pass/fail counts.
2. **P0 — restore GitHub Actions execution** using owner-side Actions UI, permissions, billing/usage and runner provisioning inspection; do not silence or disable gating tests.
3. **P0 — direct GPU validation:** CUDA nearest-neighbor tie and self-index behavior, float64 precision and GPU memory pressure on representative real scan workloads.
4. **P0 — complete actual geometry:** robust homogeneous near-plane clipping, bounded per-triangle depth/z-buffer, ROI boundaries and evidence-aware UNKNOWN/occluded/visible labels.
5. **P0 — Windows clean installed app E2E, STEP B-Rep readback** using independent CAD reader, and true offline-mode verification.
6. **P0 — physical metrology:** 15 independently measured real parts / CMM with held-out samples selected before fitting; last supported count remains 0/15.
7. **P1 — memory/perf stress:** RSS/VRAM across N×k output cap, KDTree intermediates and large query snapshots; benchmark P50/P95 and copies/evictions. Make more granular resource accounting if needed.
8. **P1 — define deterministic duplicate tie policy** and property-test exact oracle equality even in ties; prevent unsafe mutable input reuse without external locks.

## Acceptance contract

Every deliverable must give source commit SHA, executed test command, complete evidence/log, and status `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN` or `EXTERNAL_BLOCKED`. Added source regression tests and isolated numerical smoke are not full release validation. Do not claim product readiness until Windows installer, real CAD roundtrip and physical metrology are evidenced.
