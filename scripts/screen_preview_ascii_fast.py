"""Screen a trusted-fixture ASCII PLY mesh prototype; not an input parser."""

from __future__ import annotations

import inspect
import json
import statistics
import time
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery import preview_worker, rust_geometry


def main() -> None:
    dll = Path("crates/scan2cad-geometry-core/target/codex-voxel-capacity/release/scan2cad_geometry_core.dll").resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    if not rust_geometry._get_rust_lib():
        raise RuntimeError("Native geometry unavailable")
    code = inspect.getsource(preview_worker.preview)
    old_points = "pts = transform_points(load_scan(path, kind) * scale, registration)"
    new_points = "raw_points = load_scan(path, kind)\n    pts = transform_points(raw_points * scale, registration)"
    old_mesh = '''mesh = trimesh.load(
            path,
            file_type=kind,
            force="mesh" if kind in ("obj", "stl") else None,
            process=True,
        )'''
    if code.count(old_points) != 1 or code.count(old_mesh) != 1:
        raise RuntimeError("Unexpected preview source")

    def trusted_fixture_mesh(path: Path, points: np.ndarray) -> trimesh.Trimesh:
        lines = path.read_bytes().splitlines()
        start = lines.index(b"end_header") + 1 + len(points)
        records = np.fromstring(b" ".join(lines[start:]), dtype=np.int64, sep=" ").reshape(-1, 4)
        if not np.all(records[:, 0] == 3):
            raise RuntimeError("Prototype only accepts triangles")
        return trimesh.Trimesh(vertices=points, faces=records[:, 1:], process=True)

    namespace = dict(vars(preview_worker))
    namespace["trusted_fixture_mesh"] = trusted_fixture_mesh
    candidate_code = code.replace(old_points, new_points).replace(old_mesh, "mesh = trusted_fixture_mesh(path, raw_points)")
    exec(compile(candidate_code, preview_worker.__file__, "exec"), namespace)
    candidate = namespace["preview"]
    baseline = preview_worker.preview
    inputs = (Path("fixtures/real_scans/bunny.ply"), "ply", 1.0, 120, None, None, 150_000)
    expected = baseline(*inputs)
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    for iteration in range(5):
        variants = (("baseline", baseline), ("candidate", candidate))
        for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
            started = time.perf_counter()
            result = function(*inputs)
            samples[name].append((time.perf_counter() - started) * 1000)
            assert result == expected
    print(json.dumps({
        "fixture": str(inputs[0]), "trusted_input_only": True,
        "vertices": len(expected["display_vertices"]), "faces": len(expected["display_faces"]),
        "exact_parity": True, "samples_ms": samples,
        "median_ms": {name: statistics.median(values) for name, values in samples.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
