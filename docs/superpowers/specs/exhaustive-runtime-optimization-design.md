# Exhaustive Scan2CAD Runtime Optimization

## Goal

User requires every runtime function, processing stage, and PC/VR component to be inventoried and examined for maximum practical speed. Move CPU work to Rust and use CUDA where matched benchmarks prove a useful end-to-end gain without output drift.

## Scope

- Python processing, API/workers, imports, cleaning, registration, reconstruction, metrology, CAD/export, and existing Rust/CUDA dispatch.
- Unity PC/VR C# components, frame callbacks, managed allocations, GPU shaders, and PC/web UI runtime code.
- Tests, fixtures, benchmark scripts, build inclusion, and installation/runtime gates affected by any change.

## Method and constraints

- Inventory every production function and component with file and line; record production callers, relevant tests, runtime backend, and whether representative profiling evidence exists.
- Profile representative end-to-end workflows plus dominant function candidates. Benchmark equivalent inputs, report median/P95 and memory where available, and compare output parity before switching implementations.
- Preserve CPU fallback, cancellation, validation, data-loss protection, Unity serialized/public contracts, and user changes already present in the dirty worktree.
- Do not port OpenCascade/CadQuery or hardware-bound functions based on static intuition. Keep unsupported hardware or unavailable editors as explicit blockers.

## Acceptance

- Machine-readable inventory covers all in-scope production functions/components; uncovered runtime paths and tests are explicit.
- Each viable Rust/CUDA candidate receives benchmark/parity evidence or a concrete reason to reject it.
- Safe measured wins are implemented with regression coverage and build/package wiring.
- Targeted unit/integration, Rust, browser/PCVR static, stress/performance checks run where host capabilities permit.
- Final report separates measured, static-only, hardware-only and unverified evidence.
