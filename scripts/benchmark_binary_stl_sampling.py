"""Compare current binary STL sampling with the pre-optimization implementation."""

from __future__ import annotations

import argparse
import inspect
import json
import platform
import statistics
import struct
import tempfile
import time
from pathlib import Path
from typing import Literal, Protocol, cast

import numpy as np

from scan2cad_recovery import importers


class BinaryStlSampler(Protocol):
    def __call__(
        self, path: Path, *, with_face_indices: Literal[True]
    ) -> tuple[np.ndarray, np.ndarray] | None: ...


def baseline_sampler() -> BinaryStlSampler:
    source = inspect.getsource(importers._sample_binary_stl)
    replacements = {
        "if triangle_count >= 100_000:": "if False:",
        'mesh["vertices"][chosen]': 'mesh[chosen]["vertices"]',
        "dots = np.sum(normals * cross, axis=1)\n            if np.any((dots < -1e-6) & nonzero_mask):": (
            "dots = np.sum(normals[nonzero_mask] * cross[nonzero_mask], axis=1)\n"
            "            if np.any(dots < -1e-6):"
        ),
    }
    for current, original in replacements.items():
        if source.count(current) != 1:
            raise RuntimeError("Sampler changed; update benchmark baseline explicitly")
        source = source.replace(current, original)
    namespace = dict(vars(importers))
    exec(compile(source, importers.__file__, "exec"), namespace)
    return cast(BinaryStlSampler, namespace["_sample_binary_stl"])


def measure(
    path: Path, repeats: int, baseline: BinaryStlSampler
) -> dict[str, float | bool]:
    current = importers._sample_binary_stl
    expected = baseline(path, with_face_indices=True)
    actual = current(path, with_face_indices=True)
    if expected is None or actual is None:
        raise AssertionError(f"Binary STL sampling failed: {path.name}")
    if not all(np.array_equal(a, b) for a, b in zip(expected, actual)):
        raise AssertionError(f"Sampling parity failed: {path.name}")
    timings: list[list[float]] = [[], []]
    for iteration in range(repeats):
        for index in (0, 1) if iteration % 2 == 0 else (1, 0):
            start = time.perf_counter()
            result = (baseline, current)[index](path, with_face_indices=True)
            elapsed = time.perf_counter() - start
            if result is None:
                raise AssertionError(f"Binary STL sampling failed: {path.name}")
            if not all(np.array_equal(a, b) for a, b in zip(expected, result)):
                raise AssertionError(f"Sampling parity failed: {path.name}")
            timings[index].append(elapsed)
    before = statistics.median(timings[0])
    after = statistics.median(timings[1])
    return {
        "baseline_ms": before * 1000,
        "current_ms": after * 1000,
        "speedup": before / after,
        "exact_parity": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=13)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    root = Path(__file__).resolve().parents[1]
    fixtures = root / "fixtures" / "real_scans"
    baseline = baseline_sampler()
    cases: dict[str, dict[str, float | bool]] = {}
    for name in (
        "20mm-xyz-cube.stl",
        "featuretype.stl",
        "octagonal_pocket.stl",
        "teapot.stl",
    ):
        cases[name] = measure(fixtures / name, args.repeats, baseline)
    raw = (fixtures / "featuretype.stl").read_bytes()
    count = struct.unpack("<I", raw[80:84])[0]
    if len(raw) != 84 + 50 * count or count == 0:
        raise ValueError("Invalid source fixture")
    body = raw[84:]
    with tempfile.TemporaryDirectory(prefix="scan2cad-stl-benchmark-") as temp:
        for n in (100_000, 500_000):
            path = Path(temp) / f"repeated-{n}.stl"
            path.write_bytes(
                raw[:80]
                + struct.pack("<I", n)
                + body * (n // count)
                + body[: 50 * (n % count)]
            )
            cases[path.name] = measure(path, args.repeats, baseline)
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
