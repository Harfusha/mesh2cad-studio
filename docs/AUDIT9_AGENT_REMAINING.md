# Scan2CAD Studio — Audit 9: numeric fidelity, ROI memory, and spatial-index integrity

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Newer update:** [AUDIT10_AGENT_REMAINING.md](./AUDIT10_AGENT_REMAINING.md) extends this audit with same-depth photo ambiguity, camera approval source/registration restoration, and self-kNN immutable query snapshots. All changes remain source-implemented pending full CI.

**Date:** 2026-11-15  
**Baseline:** `b609b9ddd588d6e1bedcda12d045000263a40a64` (audit 8)  
**Status:** SOURCE IMPLEMENTED; full-suite / Windows E2E **NOT VERIFIED**.  
**Relationship:** This file adds an implementation delta to `AUDIT8_AGENT_REMAINING.md` and `AUDIT5_AGENT_REMAINING.md`. Use the **actual latest master HEAD**, not a stale hash.

## Delivered in audit 9

### S2C-418 / S2C-504 — cancellation-resistant GPU pairwise distances

Files: `scan2cad_recovery/gpu_pointcloud.py`, `tests/regression/test_gpu_precision.py`, `tests/test_gpu_knn.py`.

- Replaced the unstable dot-product identity `||x||² + ||y||² - 2*x@y` with `torch.cdist(..., compute_mode="donot_use_mm_for_euclid_dist")` so nearby distinct points do not acquire spurious zero distances. Rebase to a common origin and retain column-chunking and `MAX_PAIRWISE_DISTANCE_ELEMENTS` budget.
- Explicit tensor device/dtype/nonfinite input validation and empty matrix handling.
- Regression coverage includes `[1000.,1000.,1000.]` versus `[1000.01,1000.,1000.]` (`float32`), translation invariance at world `1e12` (`float64`), chunked results, and full `gpu_knn(algorithm="tiled")` ordering.
- **Verified in an independent small CPU PyTorch numerical smoke**: old dot-product result was 0 for ~0.01-mm gap; direct `cdist` produced 0.010009765625 mm and agreed with direct per-component subtraction. Full project tests remain unexecuted.
- **Performance caveat:** exact direct-distance kernels are slower than tensor-core GEMM on some devices. Benchmark both and only introduce acceleration with an accurate near-zero correction oracle.

### S2C-408 / S2C-515 — vectorized 3D triangle topology signatures

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_topology_roi.py`.

- Replaced the Python loop sorting every 3D triangle's three vertex triplets with row-wise `np.lexsort(..., axis=1)` + `np.take_along_axis`.
- Quantize in a common relative coordinate frame, mitigating world-translation overflow; if 1e4 quantization cannot be represented in int64, conservatively mark all visible candidates ambiguous instead of hashing corrupt int64 values.
- Regression tests cover 128 independently permuted triangles, duplicates with large world translations, and intentional unrepresentable coordinate ranges.
- **Verified in an independent NumPy numerical smoke** that vectorized signature sorting is invariant to vertex-order permutations. Project integration still unverified.

### S2C-515 — bounded-memory photo ROI intersection

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_topology_roi.py`.

- Replaced global `vertex_uv[triangles]` and global triangle AABB arrays (about 160 MiB temporary arrays for 2M triangles, excluding masks) with `_FACE_CHUNK_SIZE` blocks of 100k faces.
- Computes per-chunk 3-vertex-in-polygon and AABB overlap; intersections are subsequently checked using only the chosen triangle's projected vertices.
- Maintains fail-closed upper bounds of 100k candidate triangles or 250k triangle×polygon-vertex candidate operations.
- Regression tests cover over-budget ROI overlaps and behavior across the 100k-face chunk boundary.
- **Still approximate:** centroid-depth grid is *not* a real z-buffer and near-plane clipping is not complete; do not claim fully observed visible faces are physically verified.

### S2C-505 / S2C-533 — remove source-hash vs cKDTree-build race

Files: `scan2cad_recovery/gpu_pointcloud.py`, `tests/test_performance_and_scheduling.py`.

- Earlier code hashed the live CPU tensor, then copied it into `cKDTree`. Concurrent input mutation between hashing and the tree copy could cache the wrong geometry under an old SHA-256.
- `kdtree_cached` now copies one private contiguous CPU `source_snapshot` **before** hashing. The SHA and spatial index use the *same frozen array*; a subsequent query recomputes the hash and rejects any changed source.
- Added deterministic regression: hook SHA computation to mutate `reference.data` immediately after hashing; the current query must use old snapshot, and the next query must rebuild from the changed source.
- The snapshot copy incurs O(N) memory traffic even on cache hits. Benchmark hot-cache hit latency and RSS. Cross-thread modifications during query reading still require a caller ownership contract.

## P0 — required verification and release blockers

1. **CI runner availability:** Earlier three independent jobs all failed without any observable steps, and logs returned HTTP 404 `BlobNotFound`. Later per-commit runs were canceled/queued. Check GitHub Actions UI: runner provisioning, spending limits/billing, repo permissions, runner policies. Do not assume Python tests are failing without runner output.
2. **Execute these exact tests on latest master HEAD:** `tests/regression/test_gpu_precision.py`, `tests/test_gpu_knn.py`, `tests/test_performance_and_scheduling.py`, `tests/test_photo_topology_roi.py`, `tests/test_photo_projection.py`, `tests/test_mesh_sections_exact.py`; then full `uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml`. Capture logs/JUnit.
3. **Benchmark GPU and CPU direct-distance kernels:** sample 2k×2k, 8M-pair resource bound, float32/float64, high-translation inputs and extremely-close points; record P50/P95, peak RSS/VRAM and nearest-neighbor oracle agreement on RTX 5070 Ti or equivalent. Performance optimizations cannot reintroduce false zeros.
4. **Photo+multiscan E2E:** use real Ferret-like scans and matched photos, manual 2D→3D point ties, camera review/confirmation, ROI projection, reload and stale revision rejection. Verify all paths in Windows/WebView2. Check large 1–2M-face meshes with 64 ROIs and edge/near-plane cases.
5. **Windows release and metrology:** build real Tauri/NSIS installer in a clean independent VM, validate backend lifecycle and STEP roundtrip to independent CAD, and obtain 15 true physical CMM measurements; synthetic tests do not prove physical acceptance.

## P1 — next implementation tasks (ordered)

- Implement bounded homogeneous near-plane triangle clipping and a conservative triangle-level visibility oracle (tile/raster z-buffer) rather than the current centroid-only depth; distinguish UNKNOWN vs OCCLUDED.
- Improve geometric/fitting independence: pre-fit train/holdout partition, exported B-Rep topology and surface distance oracle, dimension-specific metrology tolerances.
- Bound cKDTree snapshot/cache RSS with a true byte-accurate LRU and verify correctness under concurrent source mutations; benchmark SHA-256 copy overhead.
- Extend GPU VRAM scheduling beyond in-process `ContextVar` leases to external llama.cpp/Ollama processes, with hardware parity tests.
- Persist calibrated photo intrinsics/distortion with immutable SHA binding; derive camera-center uncertainty from calibrated covariance or leave it UNKNOWN.
- Add strict actual-model digest/identity verification to local LLM runtime; avoid trusting filenames/aliases alone.
- Consolidate REST/MCP/CLI domain services, real release provenance signatures and offline network trace.

## Acceptance commands

```powershell
uv sync --locked --extra test
uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
uv run --locked pytest -q --no-testmon tests/regression/test_gpu_precision.py tests/test_gpu_knn.py tests/test_performance_and_scheduling.py tests/test_photo_topology_roi.py tests/test_photo_projection.py
node --check web/app.js
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo check --manifest-path src-tauri/Cargo.toml
```

## Completion rules

Every item must contain the source commit SHA, the exact independent verification artifact (CI run/job/JUnit), and one of `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN`, `EXTERNAL_BLOCKED`. Do not weaken regression tests to get green badges. Do not claim `RELEASED` or a certified geometry oracle on synthetic fixture results.
