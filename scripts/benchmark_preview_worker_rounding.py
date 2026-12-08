"""Compare complete preview workers with and without redundant vertex conversion."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path

from scan2cad_recovery import preview_worker, rust_geometry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dll", type=Path, required=True)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    library = rust_geometry._get_rust_lib()
    if not library or not hasattr(library, "s2c_rust_validate_ascii_ply_vertices"):
        raise RuntimeError("Native PLY validation unavailable")
    code = inspect.getsource(preview_worker.preview)
    current = '"display_vertices": mesh_result["display_vertices"],'
    previous = '"display_vertices": np.asarray(mesh_result["display_vertices"]).round(5).tolist(),'
    flag = "                    _round_vertices=True,\n"
    if code.count(current) != 1 or code.count(flag) != 1:
        raise RuntimeError("Unexpected preview worker source")
    namespace = dict(vars(preview_worker))
    exec(compile(code.replace(current, previous).replace(flag, ""), preview_worker.__file__, "exec"), namespace)
    baseline = namespace["preview"]
    candidate = preview_worker.preview
    fixture = Path("fixtures/real_scans/bunny.ply")
    inputs = (fixture, "ply", 1.0, 120, None, None, 150_000)
    expected = baseline(*inputs)
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    for iteration in range(5):
        variants = (("baseline", baseline), ("candidate", candidate))
        for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
            start = time.perf_counter()
            result = function(*inputs)
            samples[name].append((time.perf_counter() - start) * 1000)
            assert result == expected
    print(json.dumps({
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "vertices": len(expected["display_vertices"]),
        "faces": len(expected["display_faces"]),
        "exact_parity": True,
        "samples_ms": samples,
        "median_ms": {name: statistics.median(values) for name, values in samples.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
