# Rust and CUDA Hotpath Expansion Plan

**Goal:** Maximize measured Scan2CAD runtime performance without changing geometry contracts or forcing slower CUDA execution.

**Spec:** `docs/superpowers/specs/rust-cuda-hotpaths-design.md`
**Baseline:** `reports/rust_hotpath_benchmark_2026-11-29.json`, `reports/performance_gpu_knn_crossover_2026-11-29.json`
**New evidence:** `docs/superpowers/evidence/rust-assembly-clustering-2026-11-29.json`

## Tasks

- [x] Add Rust spatial-hash connected components and a safe ctypes bridge; retain current Python fallback.
- [x] Add partition parity tests covering edge cases and runtime dispatch/fallback.
- [x] Benchmark old and new clustering and full assembly segmentation on same deterministic point clouds; save raw evidence.
- [x] Run focused Python and Rust validation; inspect broader regressions.
- [x] Append measured Rust/CUDA findings, limits and blockers to `docs/TEST_COVERAGE_REPORT_2026-11-28.md`.
- [x] Review diff and verify no pre-existing dirty work was discarded.

## Done / Next / Blocked

- Done: Rust assembly clustering gives 8.09x at 100k points and full segmentation gives 6.91x with parity; 31 focused Python tests and 15 Rust tests pass; release build and report complete.
- Next: repeat full suite on a frozen checkout and rebuild/install the release package before claiming release-level acceptance.
- Blocked: live Local AI Hub tools unavailable in this session; Agent OS lifecycle/receipts cannot be updated. Physical Quest/CMM/real-scan evidence also unavailable. Do not edit `.local-ai-hub/` storage.
