# Scan2CAD Hotpath and GPU Audit Plan

> **For agentic workers:** Execute each checked task in order. Preserve the existing dirty baseline and do not edit `.local-ai-hub/`.

**Goal:** Measure real Scan2CAD hotpaths, verify CPU/GPU selection and fallback behavior, close high-value coverage gaps, and retain only parity-safe measured speedups.

**Architecture:** Reuse current benchmark and pytest marker setup. Compare identical inputs and query/reference counts; separate scheduler assignment from measured kernel behavior. Keep NumPy/CPU fallbacks and native CAD operations intact unless paired evidence justifies a change.

**Tech Stack:** Python 3.11, pytest, PyTorch CUDA, NumPy/SciPy, Rust geometry crate, Windows RTX 5070 Ti.

**Spec:** User goal objective in this Codex task; baseline evidence in `docs/TEST_COVERAGE_REPORT_2026-11-28.md`.

## Global Constraints

- Keep geometry outputs exact or within existing explicit tolerances.
- Do not force GPU use where measured work or memory bounds favor CPU.
- Do not rewrite OpenCascade/CadQuery or device-bound paths without end-to-end evidence.
- Preserve existing user changes and all CPU/native fallbacks.
- Record physical headset and CMM acceptance separately from emulator/software tests.

## Review Focus

- Unequal CPU/GPU query counts can make benchmark timings misleading; assert same query and reference counts.
- CUDA availability can differ from successful allocation; test fallback and report actual selected paths.
- GPU kernels may lose after transfer or small-input overhead; retain only measured wins.
- Native Rust ABI paths need parity and fallback tests for callers that use them.
- Synthetic GPU and scan inputs cannot establish physical Quest or metrology acceptance.

---

### Task 1: Repair comparable GPU kNN benchmark

**Files:**
- Modify: `scripts/benchmark_performance.py`
- Create: `tests/test_performance_benchmark.py`
- Output: `reports/performance_gpu_audit_2026-11-29-v2.json`

- [x] Add GPU-marked test requiring equal query/reference counts in the CPU sample and CUDA tiled records, plus exact distance/index parity.
- [x] Run test and confirm it fails because the comparable CPU sample result is absent.
- [x] Time cKDTree on the exact sampled query rows used by CUDA; keep the existing full-cloud CPU result separately labeled.
- [x] Run focused test, then benchmark 1k/10k/50k/100k/250k on current hardware; preserve all output in the new JSON artifact.

### Task 2: Close measured Rust/GPU acceptance gaps

**Files:**
- Inspect: `scan2cad_recovery/rust_geometry.py`, `scan2cad_recovery/gpu_pointcloud.py`, `scan2cad_recovery/mesh_acceleration.py`, `scan2cad_recovery/gpu_ransac.py`, `scan2cad_recovery/gpu_metrology.py`, `scan2cad_recovery/adaptive/backends/registry.py`
- Test: existing focused modules plus only concrete missing parity/fallback cases.

- [x] Map actual CPU, CUDA, and Rust paths with source references and runtime evidence.
- [x] Profile and benchmark Rust-capable kernels against their NumPy/CPU implementation on matched data, including output parity.
- [x] Add regression tests before GPU telemetry/selection changes; change only measured hotpaths.
- [x] Run affected focused tests, relevant GPU suite, Rust crate tests/format, and changed-file lint.

### Task 3: Record final evidence and blockers

**Files:**
- Modify: `docs/TEST_COVERAGE_REPORT_2026-11-28.md`

- [x] Append new date-stamped audit findings, exact benchmark artifacts/results, focused test results, and qualified Rust decision.
- [x] List physical Quest/controller/passthrough, native fresh-install GUI, and contact-CMM/real-scan evidence as unverified unless available.
- [x] Run `git diff --check` and verify no user files were discarded.
