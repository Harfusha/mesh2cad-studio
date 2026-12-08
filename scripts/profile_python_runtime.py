"""Aggregate Python production-function timings while running pytest scenarios."""

from __future__ import annotations

import argparse
import cProfile
import json
import platform
import pstats
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "scan2cad_recovery"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", action="append", type=Path)
    parser.add_argument(
        "--markers",
        default="unit or integration",
        help="pytest marker expression to profile (default: unit or integration)",
    )
    parser.add_argument("--rust-dll", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "python-runtime-profile-full-unit-integration-2026-11-29.json",
    )
    args = parser.parse_args()
    if args.rust_dll:
        import scan2cad_recovery.rust_geometry as rust_geometry

        original_find = rust_geometry._find_rust_library
        original_get = rust_geometry._get_rust_lib
        candidate_library = args.rust_dll.resolve(strict=True)

        def get_candidate_rust_library() -> Any:
            if rust_geometry._find_rust_library is not original_find:
                return original_get()
            rust_geometry._find_rust_library = lambda: candidate_library
            try:
                return original_get()
            finally:
                rust_geometry._find_rust_library = original_find

        rust_geometry._RUST_LIB = None
        rust_geometry._get_rust_lib = get_candidate_rust_library

    import pytest

    targets = args.target or [Path("tests")]
    pytest_args = ["-m", args.markers, "--no-testmon", "--tb=short", "-q"]
    pytest_args.extend(str(target) for target in targets)
    profiler = cProfile.Profile()
    result = profiler.runcall(pytest.main, pytest_args)
    stats = pstats.Stats(profiler)
    # pstats.Stats exposes these runtime fields, but its type stubs omit them.
    stats_data = cast(Any, stats)
    functions = []
    for (filename, line, name), values in stats_data.stats.items():
        try:
            relative = Path(filename).resolve().relative_to(SOURCE_ROOT)
        except (OSError, ValueError):
            continue
        functions.append(
            {
                "file": relative.as_posix(),
                "line": line,
                "function": name,
                "primitive_calls": values[0],
                "calls": values[1],
                "self_seconds": values[2],
                "cumulative_seconds": values[3],
            }
        )
    report = {
        "schema_version": 1,
        "scope": "pytest main process; spawned subprocesses are not profiled",
        "pytest_args": pytest_args,
        "pytest_exit_code": int(result),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "profiled_production_function_count": len(functions),
        "total_profile_seconds": stats_data.total_tt,
        "functions": sorted(
            functions, key=lambda row: row["cumulative_seconds"], reverse=True
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "exit_code": report["pytest_exit_code"],
                "profiled_functions": report["profiled_production_function_count"],
                "profile_seconds": report["total_profile_seconds"],
                "output": str(args.output),
            },
            indent=2,
        )
    )
    return int(result)


if __name__ == "__main__":
    raise SystemExit(main())
