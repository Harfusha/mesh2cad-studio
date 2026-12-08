"""Compare a degree-two boundary walk on actual meshes and random faces."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path
from typing import cast

import numpy as np
import trimesh

from scan2cad_recovery import planar_patches, rust_geometry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dll", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--parity-only", action="store_true")
    parser.add_argument("--stress-only", action="store_true")
    args = parser.parse_args()
    if args.parity_only and args.stress_only:
        parser.error("choose parity-only or stress-only")
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    if rust_geometry._get_rust_lib() is None:
        raise RuntimeError("Rust library unavailable")
    source = inspect.getsource(planar_patches._boundary_loops)
    source_start = source.index("    loops: list[list[int]] = []")
    source_end = source.index("    return loops", source_start)
    source = source[:source_start] + '''    remaining = {tuple(map(int, edge)) for edge in boundary}
    loops = []
    starts = iter(sorted(adjacency))
    while remaining:
        start = next(starts)
        while not any(tuple(sorted((start, neighbor))) in remaining for neighbor in adjacency[start]):
            start = next(starts)
        loop = [start]
        seen = {start}
        previous = None
        current = start
        while True:
            candidates = sorted(neighbor for neighbor in adjacency[current]
                                if tuple(sorted((current, neighbor))) in remaining
                                and neighbor != previous)
            if not candidates:
                return None
            following = candidates[0]
            remaining.remove(tuple(sorted((current, following))))
            if following == start:
                break
            if following in seen:
                return None
            loop.append(following)
            seen.add(following)
            previous, current = current, following
        if len(loop) < 3:
            return None
        loops.append(loop)
''' + source[source_end:]
    namespace = dict(vars(planar_patches))
    exec(compile(source, planar_patches.__file__, "exec"), namespace)
    baseline = namespace["_boundary_loops"]
    candidate = planar_patches._boundary_loops
    rng = np.random.default_rng(20261202)
    for _ in range(5000):
        faces = rng.integers(-5, 25, size=(int(rng.integers(1, 128)), 3), dtype=np.int64)
        if baseline(faces) != candidate(faces):
            raise AssertionError(f"Boundary mismatch: {faces.tolist()}")
    for _ in range(500):
        count = int(rng.integers(3, 100))
        vertices = rng.permutation(np.arange(count + 1))
        faces = np.array([[vertices[0], vertices[i], vertices[1 + i % count]]
                          for i in range(1, count + 1)], dtype=np.int64)
        rng.shuffle(faces)
        if baseline(faces) != candidate(faces):
            raise AssertionError("Valid fan boundary mismatch")
    for _ in range(500):
        parts = []
        base = 0
        for _ in range(int(rng.integers(1, 15))):
            count = int(rng.integers(3, 30))
            vertices = rng.permutation(np.arange(base, base + count + 1))
            parts.extend([[vertices[0], vertices[i], vertices[1 + i % count]]
                          for i in range(1, count + 1)])
            base += count + 1
        faces = np.array(parts, dtype=np.int64)
        rng.shuffle(faces)
        if baseline(faces) != candidate(faces):
            raise AssertionError("Multiple valid loop mismatch")
    results: dict[str, dict[str, object]] = {}
    for fixture in (() if args.parity_only or args.stress_only else ("fandisk", "bunny")):
        path = Path("fixtures/real_scans") / f"{fixture}.ply"
        mesh = cast(
            trimesh.Trimesh,
            trimesh.load(path, file_type="ply", force="mesh", process=True),
        )
        samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
        expected: bytes | None = None
        for iteration in range(7):
            for mode in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
                planar_patches._boundary_loops = baseline if mode == "baseline" else candidate
                started = time.perf_counter()
                patches = planar_patches.group_coplanar_triangle_patches(
                    mesh.vertices, mesh.faces, tolerance=1e-5
                )
                samples[mode].append((time.perf_counter() - started) * 1000)
                encoded = json.dumps(patches, sort_keys=True, separators=(",", ":")).encode()
                if expected is not None and encoded != expected:
                    raise AssertionError(f"Grouping mismatch: {fixture}")
                expected = encoded
        assert expected is not None
        results[fixture] = {
            "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "patches": len(patches),
            "result_sha256": hashlib.sha256(expected).hexdigest(),
            "samples_ms": samples,
            "median_ms": {key: statistics.median(values) for key, values in samples.items()},
        }
    if args.stress_only:
        count = 100_000
        ring = np.arange(1, count + 1, dtype=np.int64)
        fan = np.column_stack((np.zeros(count, dtype=np.int64), ring, np.roll(ring, -1)))
        triangles = np.arange(30_000, dtype=np.int64).reshape(-1, 3)
        for name, faces, loop_count in (("fan_100k", fan, 1), ("disconnected_10k", triangles, 10_000)):
            stress_samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
            stress_expected: bytes | None = None
            for iteration in range(5):
                for mode in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
                    started = time.perf_counter()
                    loops = (baseline if mode == "baseline" else candidate)(faces)
                    stress_samples[mode].append((time.perf_counter() - started) * 1000)
                    if loops is None or len(loops) != loop_count:
                        raise AssertionError(f"Unexpected loops: {name}")
                    encoded = json.dumps(loops, separators=(",", ":")).encode()
                    if stress_expected is not None and encoded != stress_expected:
                        raise AssertionError(f"Stress mismatch: {name}")
                    stress_expected = encoded
            assert stress_expected is not None
            results[name] = {"faces": len(faces), "loops": loop_count,
                             "result_sha256": hashlib.sha256(stress_expected).hexdigest(),
                             "samples_ms": stress_samples,
                             "median_ms": {key: statistics.median(values) for key, values in stress_samples.items()}}
    result: dict[str, object] = {"dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
              "source_sha256": hashlib.sha256(Path(planar_patches.__file__).read_bytes()).hexdigest(),
              "random_parity_cases": 5000, "valid_fan_cases": 500,
              "multiple_loop_cases": 500, "results": results}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value["median_ms"] for key, value in results.items()}, indent=2))


if __name__ == "__main__":
    main()
