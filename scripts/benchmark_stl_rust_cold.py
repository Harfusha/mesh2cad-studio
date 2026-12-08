"""Compare first-call STL sampler latency in fresh Python processes."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import platform
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import importers


def child(path: Path, dll: Path, native: bool) -> None:
    sampler = importers._sample_binary_stl
    if not native:
        source = inspect.getsource(sampler)
        marker = "if triangle_count >= 100_000:"
        if source.count(marker) != 1:
            raise RuntimeError("Sampler changed; update baseline")
        namespace = dict(vars(importers))
        exec(
            compile(source.replace(marker, "if False:"), importers.__file__, "exec"),
            namespace,
        )
        sampler = namespace["_sample_binary_stl"]
    start = time.perf_counter()
    if native:
        from scan2cad_recovery import rust_geometry

        rust_geometry._find_rust_library = lambda: dll
    result = sampler(path, with_face_indices=True)
    if result is None:
        raise RuntimeError(f"STL sampler rejected benchmark input: {path}")
    points, faces = result
    elapsed = time.perf_counter() - start
    if native and not (
        rust_geometry._RUST_LIB
        and hasattr(rust_geometry._RUST_LIB, "s2c_rust_stl_areas")
    ):
        raise RuntimeError("Candidate library did not load")
    digest = hashlib.sha256(points.tobytes() + faces.tobytes()).hexdigest()
    print(json.dumps({"seconds": elapsed, "digest": digest}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--child", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    if args.child:
        child(args.child, args.dll.resolve(), args.native)
        return
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures/real_scans/featuretype.stl"
    )
    raw = fixture.read_bytes()
    body = raw[84:]
    count = struct.unpack("<I", raw[80:84])[0]
    if not count or len(body) != 50 * count:
        raise ValueError("Invalid fixture")
    results = {}
    with tempfile.TemporaryDirectory(prefix="stl-cold-") as temp:
        for n in (100_000, 500_000):
            path = Path(temp) / f"{n}.stl"
            path.write_bytes(
                raw[:80]
                + struct.pack("<I", n)
                + body * (n // count)
                + body[: 50 * (n % count)]
            )
            runs: list[list[float]] = [[], []]
            hashes: set[str] = set()
            for i in range(args.repeats):
                for j in (0, 1) if i % 2 == 0 else (1, 0):
                    command = [
                        sys.executable,
                        __file__,
                        "--dll",
                        str(args.dll.resolve()),
                        "--child",
                        str(path),
                    ]
                    if j:
                        command.append("--native")
                    result = json.loads(subprocess.check_output(command, text=True))
                    runs[j].append(result["seconds"] * 1000)
                    hashes.add(result["digest"])
            if len(hashes) != 1:
                raise AssertionError(f"Output mismatch: {n} faces")
            baseline, candidate = map(statistics.median, runs)
            results[str(n)] = {
                "numpy_ms": runs[0],
                "rust_ms": runs[1],
                "median_speedup": baseline / candidate,
                "sha256": hashes.pop(),
            }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "dll": str(args.dll.resolve()),
        "cases": results,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
