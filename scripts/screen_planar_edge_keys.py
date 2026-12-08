"""Compare boundary edge-key construction on actual meshes and random faces."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from scan2cad_recovery import planar_patches, rust_geometry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dll", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    if rust_geometry._get_rust_lib() is None:
        raise RuntimeError("Rust library unavailable")
    source = inspect.getsource(planar_patches._boundary_loops)
    for left, right in (("start", "neighbor"), ("current", "neighbor"), ("current", "following")):
        old = f"tuple(sorted(({left}, {right})))"
        new = f"(({left}, {right}) if {left} < {right} else ({right}, {left}))"
        if source.count(old) != 1:
            raise RuntimeError(f"Unexpected source: {old}")
        source = source.replace(old, new)
    namespace = dict(vars(planar_patches))
    exec(compile(source, planar_patches.__file__, "exec"), namespace)
    baseline = planar_patches._boundary_loops
    candidate = namespace["_boundary_loops"]
    rng = np.random.default_rng(20261202)
    for _ in range(5000):
        faces = rng.integers(-5, 25, size=(int(rng.integers(1, 128)), 3), dtype=np.int64)
        if baseline(faces) != candidate(faces):
            raise AssertionError(f"Boundary mismatch: {faces.tolist()}")
    results: dict[str, dict[str, Any]] = {}
    for fixture in ("fandisk", "bunny"):
        path = Path("fixtures/real_scans") / f"{fixture}.ply"
        mesh = trimesh.load(path, file_type="ply", force="mesh", process=True)
        if not isinstance(mesh, trimesh.Trimesh):
            raise TypeError(f"Expected a triangle mesh: {fixture}")
        samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
        expected: bytes | None = None
        for iteration in range(7):
            for mode in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
                planar_patches._boundary_loops = baseline if mode == "baseline" else candidate
                start = time.perf_counter()
                patches = planar_patches.group_coplanar_triangle_patches(
                    mesh.vertices, mesh.faces, tolerance=1e-5
                )
                samples[mode].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(patches, sort_keys=True, separators=(",", ":")).encode()
                if expected is not None and encoded != expected:
                    raise AssertionError(f"Grouping mismatch: {fixture}")
                expected = encoded
        if expected is None:
            raise RuntimeError(f"No grouping result produced: {fixture}")
        results[fixture] = {
            "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "patches": len(patches),
            "result_sha256": hashlib.sha256(expected).hexdigest(),
            "samples_ms": samples,
            "median_ms": {key: statistics.median(values) for key, values in samples.items()},
        }
    result = {"dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
              "source_sha256": hashlib.sha256(Path(planar_patches.__file__).read_bytes()).hexdigest(),
              "random_parity_cases": 5000, "results": results}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value["median_ms"] for key, value in results.items()}, indent=2))


if __name__ == "__main__":
    main()
