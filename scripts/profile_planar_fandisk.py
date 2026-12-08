"""Profile a warmed planar grouping run using a specified Rust library."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import pstats
import time
from pathlib import Path
from typing import Any, cast

import trimesh

from scan2cad_recovery import planar_patches, rust_geometry


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dll", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    fixture = Path("fixtures/real_scans/fandisk.ply")
    mesh = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    planar_patches.group_coplanar_triangle_patches(mesh.vertices, mesh.faces, tolerance=1e-5)
    if not rust_geometry.rust_library_loaded():
        raise RuntimeError("Rust library was not loaded")
    profile = cProfile.Profile()
    start = time.perf_counter()
    profile.enable()
    patches = planar_patches.group_coplanar_triangle_patches(
        mesh.vertices, mesh.faces, tolerance=1e-5
    )
    profile.disable()
    elapsed = time.perf_counter() - start
    stats = cast(
        dict[tuple[str, int, str], tuple[int, int, float, float, dict[Any, Any]]],
        getattr(pstats.Stats(profile), "stats"),
    )
    rows = sorted(stats.items(), key=lambda row: row[1][3], reverse=True)
    result: dict[str, Any] = {
        "fixture": str(fixture),
        "fixture_sha256": sha256(fixture),
        "source_sha256": sha256(Path(planar_patches.__file__)),
        "library_sha256": sha256(dll),
        "tolerance": 1e-5,
        "faces": len(mesh.faces),
        "patches": len(patches),
        "profiled_wall_ms": elapsed * 1000,
        "note": "One warm cProfile call; times are not uninstrumented benchmark results.",
        "top_cumulative": [
            {"file": key[0], "line": key[1], "function": key[2], "calls": value[1],
             "total_seconds": value[2], "cumulative_seconds": value[3]}
            for key, value in rows[:20]
        ],
    }
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("faces", "patches", "profiled_wall_ms")}))
    for row in result["top_cumulative"][:10]:
        print(f"{row['function']}: {row['calls']} calls, {row['cumulative_seconds']:.3f}s cumulative")


if __name__ == "__main__":
    main()
