"""Screen octree copy methods on one filesystem; this does not change production."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import statistics
import struct
import tempfile
import time
from pathlib import Path

from scan2cad_recovery.importers import load_scan
from scan2cad_recovery.pointcloud_octree import PointCloudOctreeBuilder


def hashes(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in directory.rglob("*")
        if path.is_file()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    root = Path(__file__).resolve().parents[1]
    raw = (root / "fixtures/real_scans/featuretype.stl").read_bytes()
    body = raw[84:]
    original_count = struct.unpack("<I", raw[80:84])[0]
    count = 100_000
    samples: list[list[float]] = [[], []]
    with tempfile.TemporaryDirectory(prefix="octree-copy-screen-") as temp:
        temp_dir = Path(temp)
        source = temp_dir / "scan.stl"
        source.write_bytes(
            raw[:80]
            + struct.pack("<I", count)
            + body * (count // original_count)
            + body[: 50 * (count % original_count)]
        )
        points = load_scan(source, "stl")
        octree = temp_dir / "octree"
        PointCloudOctreeBuilder(octree).build(points)
        expected = hashes(octree)
        for iteration in range(args.repeats):
            for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                target = temp_dir / f"copy-{iteration}-{index}"
                start = time.perf_counter()
                shutil.copytree(
                    octree, target, copy_function=(shutil.copy2, os.link)[index]
                )
                samples[index].append((time.perf_counter() - start) * 1000)
                if hashes(target) != expected:
                    raise AssertionError("Copied octree content differs")
    baseline, candidate = map(statistics.median, samples)
    report = {
        "platform": platform.platform(),
        "points": len(points),
        "files": len(expected),
        "repeats": args.repeats,
        "copy_ms": samples[0],
        "hardlink_ms": samples[1],
        "median_speedup": baseline / candidate,
        "content_hashes": expected,
        "limitations": "same volume only; ACL, error handling and crash semantics are unverified",
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
