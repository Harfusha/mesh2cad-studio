# Rust and CUDA Hotpath Expansion

## Goal

Maximize measured Scan2CAD runtime performance by moving only proven CPU hotpaths into the existing Rust geometry core and using CUDA only where end-to-end measurements beat the current CPU implementation.

## Evidence and scope

The current benchmark shows CUDA tiled kNN loses to SciPy cKDTree on the RTX 5070 Ti, including when query and reference counts match. Preserve the current CPU selector. The assembly separator performs radius-neighbor lookup once per visited point from a Python BFS loop; this is a bounded candidate for a native spatial hash plus connected-components kernel.

Keep existing public result shape, stable size-descending body order, minimum body size filtering, CPU fallback, and geometry classifier. Do not port OpenCascade/CadQuery or spline fitting without an equivalent supported GPU implementation and end-to-end parity evidence.

## Acceptance

- Compare the existing cKDTree/BFS component partition and Rust partition on identical deterministic scans, including boundary-radius, duplicate, negative-coordinate, isolated-point, and min-size cases.
- Benchmark clustering separately and complete assembly segmentation on identical data, recording hardware, versions, point count, correctness, median and P95.
- Use Rust only when its native entry point is available; preserve Python fallback behavior.
- Run focused tests, Rust tests/format, changed-file lint, and diff checks.
- Record limitations and GPU decision in the test/performance report. No claim of universal maximum speed or physical-device acceptance.