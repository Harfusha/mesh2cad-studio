"""Compare octree storage slicing with the previous boolean gather."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import platform
import statistics
import tempfile
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

import scan2cad_recovery.pointcloud_octree as octree


OctreeBuild = Callable[
    [octree.PointCloudOctreeBuilder, np.ndarray, np.ndarray | None], dict[str, Any]
]


def baseline_build() -> OctreeBuild:
    source = textwrap.dedent(inspect.getsource(octree.PointCloudOctreeBuilder.build))
    for current, original in (
        (
            "stored_pts = node_pts[::step]",
            "keep_mask = np.zeros(n_node, dtype=bool)\n"
            "            keep_mask[::step] = True\n"
            "            stored_pts = node_pts[keep_mask]",
        ),
        (
            "node_cols[::step] if node_cols is not None else None",
            "node_cols[keep_mask] if node_cols is not None else None",
        ),
    ):
        if source.count(current) != 1:
            raise RuntimeError("Octree builder changed; update benchmark baseline")
        source = source.replace(current, original)
    namespace: dict[str, Any] = dict(vars(octree))
    exec(compile(source, octree.__file__, "exec"), namespace)
    return cast(OctreeBuild, namespace["build"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=13)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    rng = np.random.default_rng(20261202)
    baseline = baseline_build()
    current = octree.PointCloudOctreeBuilder.build
    cases: dict[str, dict[str, object]] = {}
    with tempfile.TemporaryDirectory(prefix="octree-slice-benchmark-") as temp:
        for count, colored in (
            (60_000, False),
            (60_000, True),
            (200_000, False),
            (200_000, True),
        ):
            points = rng.normal(size=(count, 3)).astype(np.float32)
            colors = (
                rng.integers(0, 256, (count, 3), dtype=np.uint8) if colored else None
            )
            samples: list[list[float]] = [[], []]
            reference: tuple[dict[str, Any], dict[str, str]] | None = None
            for iteration in range(args.repeats):
                for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                    path = Path(temp) / f"{count}-{colored}-{iteration}-{index}"
                    builder = octree.PointCloudOctreeBuilder(path)
                    start = time.perf_counter()
                    metadata = (baseline, current)[index](builder, points, colors)
                    samples[index].append((time.perf_counter() - start) * 1000)
                    hashes: dict[str, str] = {
                        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in path.iterdir()
                    }
                    result: tuple[dict[str, Any], dict[str, str]] = (metadata, hashes)
                    if reference is None:
                        reference = result
                    if reference != result:
                        raise AssertionError("Octree content or metadata changed")
            assert reference is not None
            before, after = map(statistics.median, samples)
            cases[f"{count}-{'color' if colored else 'plain'}"] = {
                "baseline_ms": samples[0],
                "current_ms": samples[1],
                "median_speedup": before / after,
                "files": len(reference[1]),
                "exact_parity": True,
            }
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
