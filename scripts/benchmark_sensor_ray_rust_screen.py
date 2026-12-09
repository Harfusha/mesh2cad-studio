"""Screen a Rust ray-coordinate kernel against EvidenceMap's Python arithmetic."""

from __future__ import annotations

import ctypes
import argparse
import json
import math
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, cast
from unittest.mock import patch

import numpy as np

from scan2cad_recovery.adaptive import evidence_map


RUST = r'''
use std::collections::HashSet;

#[unsafe(no_mangle)]
pub unsafe extern "C" fn s2c_ray_coords(
    points: *const f32, n: usize, origin: *const f32, voxel: f64, inv: f64,
    out: *mut i32, counts: *mut usize,
) -> i32 {
    if points.is_null() || origin.is_null() || out.is_null() || counts.is_null() || voxel <= 0.0 {
        return -1;
    }
    let pts = unsafe { std::slice::from_raw_parts(points, n * 3) };
    let org = unsafe { std::slice::from_raw_parts(origin, 3) };
    let dst = unsafe { std::slice::from_raw_parts_mut(out, n * 2000 * 3) };
    let cnt = unsafe { std::slice::from_raw_parts_mut(counts, n) };
    for ray in 0..n {
        let base = ray * 3;
        let dx = pts[base] - org[0];
        let dy = pts[base + 1] - org[1];
        let dz = pts[base + 2] - org[2];
        let dist = (dx * dx + dy * dy + dz * dz).sqrt();
        cnt[ray] = 0;
        if !dist.is_finite() || (dist as f64) < voxel * 2.0 { continue; }
        let ux = dx / dist;
        let uy = dy / dist;
        let uz = dz / dist;
        let max_t = (dist as f64) - voxel * 1.5;
        if max_t <= 0.0 { continue; }
        let step = voxel * 0.5;
        if max_t - voxel > step * 2000.0 { return -2; }
        let mut cur_t = voxel.max(max_t - step * 2000.0);
        let mut visited = HashSet::new();
        let mut steps = 0usize;
        while cur_t < max_t && steps < 2000 {
            steps += 1;
            let x = ((org[0] + (ux * cur_t as f32)) as f64 * inv) as f32;
            let y = ((org[1] + (uy * cur_t as f32)) as f64 * inv) as f32;
            let z = ((org[2] + (uz * cur_t as f32)) as f64 * inv) as f32;
            let coord = (x.floor() as i32, y.floor() as i32, z.floor() as i32);
            if visited.insert(coord) {
                let pos = (ray * 2000 + cnt[ray]) * 3;
                dst[pos] = coord.0;
                dst[pos + 1] = coord.1;
                dst[pos + 2] = coord.2;
                cnt[ray] += 1;
            }
            cur_t += step;
        }
    }
    0
}
'''


def _python(points: np.ndarray, origin: np.ndarray, voxel: float) -> list[list[tuple[int, int, int]]]:
    step = max(1, len(points) // 500)
    result = []
    for pt in points[::step]:
        direction = pt - origin
        dist = float(np.linalg.norm(direction))
        ray: list[tuple[int, int, int]] = []
        if not math.isfinite(dist) or dist < voxel * 2.0:
            result.append(ray)
            continue
        unit = direction / dist
        max_t = dist - voxel * 1.5
        if max_t <= 0.0:
            result.append(ray)
            continue
        cur_t = max(voxel, max_t - voxel * 0.5 * 2000)
        visited = set()
        for _ in range(2000):
            if not cur_t < max_t:
                break
            sample = origin + unit * cur_t
            coord = (
                int(math.floor(float(sample[0] * (1.0 / voxel)))),
                int(math.floor(float(sample[1] * (1.0 / voxel)))),
                int(math.floor(float(sample[2] * (1.0 / voxel)))),
            )
            if coord not in visited:
                visited.add(coord)
                ray.append(coord)
            cur_t += voxel * 0.5
        result.append(ray)
    return result


def _rust(
    lib: ctypes.CDLL, points: np.ndarray, origin: np.ndarray, voxel: float
) -> tuple[list[list[tuple[int, int, int]]], str | None]:
    points = np.ascontiguousarray(points, dtype=np.float32)
    origin = np.ascontiguousarray(origin, dtype=np.float32)
    n = math.ceil(len(points) / max(1, len(points) // 500))
    sampled = points[:: max(1, len(points) // 500)]
    coords = np.empty((n, 2000, 3), dtype=np.int32)
    counts = np.empty(n, dtype=np.uintp)
    rc = lib.s2c_ray_coords(
        sampled.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), n,
        origin.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), voxel, 1.0 / voxel,
        coords.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        counts.ctypes.data_as(ctypes.POINTER(ctypes.c_size_t)),
    )
    if rc == -2:
        return _python(sampled, origin, voxel), "long_range_ray_limit"
    if rc != 0:
        raise RuntimeError(f"Rust returned {rc}")
    result: list[list[tuple[int, int, int]]] = []
    for i, count in enumerate(counts):
        ray = [
            (int(row[0]), int(row[1]), int(row[2]))
            for row in coords[i, : int(count)]
        ]
        result.append(ray)
    return result, None


def _case(
    name: str,
    points: np.ndarray,
    origin: np.ndarray,
    voxel: float,
    lib: ctypes.CDLL,
) -> dict[str, Any]:
    expected = _python(points, origin, voxel)
    actual, fallback_reason = _rust(lib, points, origin, voxel)
    if actual != expected:
        for i, (a, b) in enumerate(zip(actual, expected)):
            if a != b:
                mismatch = next((j for j, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), None)
                return {"name": name, "native_rust_executed": fallback_reason is None,
                        "result_source": "rust" if fallback_reason is None else "python_fallback",
                        "fallback_reason": fallback_reason,
                        "exact_output_parity": False, "first_mismatch_ray": i, "first_mismatch_step": mismatch,
                        "rust_coord": a[mismatch] if mismatch is not None else None,
                        "python_coord": b[mismatch] if mismatch is not None else None}
        return {"name": name, "native_rust_executed": fallback_reason is None,
                "result_source": "rust" if fallback_reason is None else "python_fallback",
                "fallback_reason": fallback_reason,
                "exact_output_parity": False, "ray_count_rust": len(actual), "ray_count_python": len(expected)}
    if fallback_reason is not None:
        return {
            "name": name,
            "native_rust_executed": False,
            "result_source": "python_fallback",
            "fallback_reason": fallback_reason,
            "exact_output_parity": True,
            "sampled_rays": len(expected),
            "unique_voxels": sum(map(len, expected)),
        }
    python_times = []
    rust_times = []
    for _ in range(5):
        start = time.perf_counter(); _python(points, origin, voxel); python_times.append(time.perf_counter() - start)
        start = time.perf_counter(); _rust(lib, points, origin, voxel); rust_times.append(time.perf_counter() - start)
    return {
        "name": name,
        "sampled_rays": len(expected),
        "unique_voxels": sum(map(len, expected)),
        "native_rust_executed": True,
        "result_source": "rust",
        "exact_output_parity": True,
        "python_median_s": statistics.median(python_times),
        "rust_ffi_and_decode_median_s": statistics.median(rust_times),
        "speedup": statistics.median(python_times) / statistics.median(rust_times),
    }


def _map_case(
    points: np.ndarray, origin: np.ndarray, candidate: str = "rust"
) -> dict[str, Any]:
    if candidate not in ("rust", "cuda"):
        raise ValueError(f"Unsupported map candidate: {candidate}")
    evidence_maps: dict[str, evidence_map.EvidenceMap] = {}
    timings: dict[str, list[float]] = {"python": [], candidate: []}
    native_candidate_runs = 0
    for backend in timings:
        for _ in range(3):
            evidence = evidence_map.EvidenceMap(
                voxel_size_mm=1.0, max_voxels=1_000_000
            )
            started = time.perf_counter()
            if backend == "python":
                with patch(
                    "scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_rust",
                    return_value=None,
                ), patch(
                    "scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_cuda",
                    return_value=None,
                ):
                    evidence._carve_sensor_rays(origin, points, "bench", "cal")
            else:
                native_function = cast(
                    Callable[
                        [np.ndarray, np.ndarray, float, float],
                        tuple[np.ndarray, np.ndarray] | None,
                    ],
                    getattr(evidence_map, f"sensor_ray_voxels_{candidate}"),
                )

                def count_native_result(
                    native_points: np.ndarray,
                    native_origin: np.ndarray,
                    voxel_size: float,
                    inv_voxel_size: float,
                ) -> tuple[np.ndarray, np.ndarray] | None:
                    nonlocal native_candidate_runs
                    result = native_function(
                        native_points, native_origin, voxel_size, inv_voxel_size
                    )
                    if result is not None:
                        native_candidate_runs += 1
                    return result

                other_backend = "cuda" if candidate == "rust" else "rust"
                with patch(
                    f"scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_{candidate}",
                    side_effect=count_native_result,
                ), patch(
                    f"scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_{other_backend}",
                    return_value=None,
                ):
                    evidence._carve_sensor_rays(origin, points, "bench", "cal")
            timings[backend].append(time.perf_counter() - started)
            evidence_maps[backend] = evidence
    python_map = evidence_maps["python"]
    candidate_map = evidence_maps[candidate]
    if python_map.voxels.keys() != candidate_map.voxels.keys():
        raise AssertionError("full EvidenceMap voxel keys differ")
    for coord, expected in python_map.voxels.items():
        actual = candidate_map.voxels[coord]
        if (expected.state, expected.conflict_count, expected.observation_ids, expected.carved_by_obs_ids) != (
            actual.state, actual.conflict_count, actual.observation_ids, actual.carved_by_obs_ids
        ):
            raise AssertionError(f"full EvidenceMap state differs at {coord}")
    if python_map.conflicts != candidate_map.conflicts:
        raise AssertionError("full EvidenceMap conflict records differ")
    python_median = statistics.median(timings["python"])
    candidate_median = statistics.median(timings[candidate])
    result: dict[str, Any] = {
        "candidate": candidate,
        "sampled_rays": len(points),
        "free_voxels": len(candidate_map.voxels),
        "exact_map_parity": True,
        "python_median_s": python_median,
        "candidate_median_s": candidate_median,
        "native_candidate_runs": native_candidate_runs,
        "result_source": (
            candidate
            if native_candidate_runs == len(timings[candidate])
            else "python_fallback"
            if native_candidate_runs == 0
            else "mixed_native_fallback"
        ),
    }
    if native_candidate_runs == len(timings[candidate]):
        result["speedup"] = python_median / candidate_median
    return result


def _cuda_case(
    points: np.ndarray, origin: np.ndarray, voxel: float
) -> dict[str, Any]:
    try:
        import torch
    except ImportError:
        return {"available": False, "reason": "PyTorch unavailable"}
    if not torch.cuda.is_available():
        return {"available": False, "reason": "CUDA unavailable"}

    def run() -> list[list[tuple[int, int, int]]]:
        step = voxel * 0.5
        units = np.zeros_like(points, dtype=np.float32)
        times = np.zeros((len(points), 2000), dtype=np.float32)
        counts = np.zeros(len(points), dtype=np.int32)
        for i, point in enumerate(points):
            direction = point - origin
            dist = float(np.linalg.norm(direction))
            if not math.isfinite(dist) or dist < voxel * 2.0:
                continue
            max_t = dist - voxel * 1.5
            if max_t <= 0.0:
                continue
            units[i] = direction / dist
            cur_t = max(voxel, max_t - step * 2000)
            n = 0
            while cur_t < max_t and n < 2000:
                times[i, n] = cur_t
                n += 1
                cur_t += step
            counts[i] = n
        max_count = int(counts.max(initial=0))
        unit_gpu = torch.as_tensor(units, device="cuda")
        time_gpu = torch.as_tensor(times[:, :max_count], device="cuda")
        origin_gpu = torch.as_tensor(origin, device="cuda")
        coords_gpu = torch.floor(
            (origin_gpu[None, None, :] + unit_gpu[:, None, :] * time_gpu[:, :, None])
            * cast(float, np.float32(1.0 / voxel))
        ).to(torch.int32)
        torch.cuda.synchronize()
        coords = coords_gpu.cpu().numpy()
        result: list[list[tuple[int, int, int]]] = []
        for i, count in enumerate(counts):
            visited = set()
            ray: list[tuple[int, int, int]] = []
            for raw in coords[i, : int(count)]:
                coord = (int(raw[0]), int(raw[1]), int(raw[2]))
                if coord not in visited:
                    visited.add(coord)
                    ray.append(coord)
            result.append(ray)
        return result

    expected = _python(points, origin, voxel)
    actual = run()
    if actual != expected:
        first = next(
            (i for i, pair in enumerate(zip(actual, expected)) if pair[0] != pair[1]),
            None,
        )
        return {"available": True, "exact_parity": False, "first_mismatch_ray": first}
    timings = []
    python_timings = []
    for _ in range(5):
        started = time.perf_counter()
        run()
        timings.append(time.perf_counter() - started)
        started = time.perf_counter()
        _python(points, origin, voxel)
        python_timings.append(time.perf_counter() - started)
    median = statistics.median(timings)
    python_median = statistics.median(python_timings)
    return {
        "available": True,
        "device": torch.cuda.get_device_name(0),
        "exact_parity": True,
        "cuda_median_s": median,
        "python_median_s": python_median,
        "speedup_vs_python_coordinate_path": python_median / median,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--map-only", choices=("typical-rust", "clipped-cuda"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="scan2cad-ray-rust-") as td:
        src = Path(td) / "ray.rs"
        dll = Path(td) / "ray.dll"
        src.write_text(RUST, encoding="utf-8")
        subprocess.run(["rustc", "--edition=2024", "--crate-type", "cdylib", "-O", str(src), "-o", str(dll)], check=True)
        lib = ctypes.CDLL(str(dll))
        lib.s2c_ray_coords.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_size_t, ctypes.POINTER(ctypes.c_float), ctypes.c_double, ctypes.c_double, ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_size_t)]
        lib.s2c_ray_coords.restype = ctypes.c_int
        origin = np.array([0.0, 0.0, -50.0], dtype=np.float32)
        rng = np.random.default_rng(2401)
        results: list[dict[str, Any]] = []
        typical_points: np.ndarray | None = None
        clipped_points: np.ndarray | None = None
        try:
            for name, max_distance, voxel in [("short", 40.0, 1.0), ("typical", 600.0, 1.0), ("clipped", 5000.0, 1.0)]:
                directions = rng.normal(size=(500, 3)).astype(np.float32)
                directions /= np.linalg.norm(directions, axis=1, keepdims=True)
                radii = rng.uniform(max(3.0, max_distance * 0.8), max_distance, size=(500, 1)).astype(np.float32)
                pts = origin + directions * radii
                if args.map_only is None:
                    results.append(_case(name, pts, origin, voxel, lib))
                if name == "typical":
                    typical_points = pts
                elif name == "clipped":
                    clipped_points = pts
        finally:
            if hasattr(ctypes, "windll"):
                ctypes.windll.kernel32.FreeLibrary.argtypes = (ctypes.c_void_p,)
                ctypes.windll.kernel32.FreeLibrary.restype = ctypes.c_int
                ctypes.windll.kernel32.FreeLibrary(lib._handle)
        assert typical_points is not None and clipped_points is not None
        if args.map_only == "typical-rust":
            full_map = _map_case(typical_points, origin, "rust")
            cuda: dict[str, Any] = {}
        elif args.map_only == "clipped-cuda":
            full_map = _map_case(clipped_points, origin, "cuda")
            cuda = {}
        else:
            full_map = _map_case(typical_points, origin, "rust")
            cuda = {
                "typical": _cuda_case(typical_points, origin, 1.0),
                "clipped": _cuda_case(clipped_points, origin, 1.0),
            }
        report = {
            "schema_version": 2,
            "scope": "Rust coordinate generation + ctypes output allocation/decode, plus full EvidenceMap mutation comparison",
            "results": results,
            "full_map_candidate": full_map,
            "cuda_typical": cuda,
        }
        rendered = json.dumps(report, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)


if __name__ == "__main__":
    main()
