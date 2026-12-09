"""Parity and runtime screen for lazy STEP source-face tree reuse."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess
import time
from collections.abc import Callable
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import scipy  # type: ignore[import-untyped]

from scan2cad_recovery.general_reconstruction import _step_surface_geometry_report


SOURCE = "scan2cad_recovery/general_reconstruction.py"


def _implementation_hashes(source: str) -> tuple[ast.FunctionDef, str, str]:
    module = ast.parse(source)
    function = next(
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_step_surface_geometry_report"
    )
    function_source = ast.get_source_segment(source, function)
    if function_source is None:
        raise RuntimeError("Could not recover STEP surface implementation source")
    source_hash = hashlib.sha256(function_source.encode("utf-8")).hexdigest()
    structure_hash = hashlib.sha256(
        ast.dump(function, include_attributes=False).encode("utf-8")
    ).hexdigest()
    return function, source_hash, structure_hash


def _head_implementation(
    baseline_ref: str,
) -> tuple[Callable[..., dict[str, Any]], str, str, str]:
    source = subprocess.check_output(
        ["git", "show", f"{baseline_ref}:{SOURCE}"],
        text=True,
        encoding="utf-8",
    )
    function, baseline_source_hash, baseline_structure_hash = _implementation_hashes(source)
    namespace: dict[str, Any] = {"np": np, "Any": Any, "math": math}
    exec(compile(ast.Module(body=[function], type_ignores=[]), SOURCE, "exec"), namespace)
    baseline_commit = subprocess.check_output(
        ["git", "rev-parse", f"{baseline_ref}^{{commit}}"],
        text=True,
        encoding="utf-8",
    ).strip()
    return (
        cast(Callable[..., dict[str, Any]], namespace[function.name]),
        baseline_commit,
        baseline_source_hash,
        baseline_structure_hash,
    )


class _Point:
    def __init__(self, values: npt.NDArray[np.float64]) -> None:
        self.values = values

    def toTuple(self) -> tuple[float, ...]:
        return tuple(float(value) for value in self.values)


class _Vertex:
    def __init__(self, values: npt.NDArray[np.float64]) -> None:
        self.values = values

    def Center(self) -> _Point:
        return _Point(self.values)


class _Face:
    def __init__(self, row: npt.NDArray[np.float64]) -> None:
        self.row = row

    def Vertices(self) -> list[_Vertex]:
        return [_Vertex(point) for point in self.row]


class _Shape:
    def __init__(self, rows: list[npt.NDArray[np.float64]]) -> None:
        self.rows = rows

    def Faces(self) -> list[_Face]:
        return [_Face(row) for row in self.rows]


def _fixture(
    face_count: int, center_collision: bool
) -> tuple[npt.NDArray[np.float64], list[list[int]], _Shape]:
    rows = []
    xy = np.asarray([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
    for index in range(face_count):
        center = np.zeros(3) if center_collision else np.asarray([index * 10.0, 0.0, 0.0])
        theta = index * math.pi / max(1, face_count)
        rotation = np.asarray(
            [[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]]
        )
        rows.append(center + np.column_stack((xy @ rotation, np.zeros(4))))
    vertices = np.concatenate(rows)
    groups = [list(range(index * 4, index * 4 + 4)) for index in range(face_count)]
    return vertices, groups, _Shape(rows)


def benchmark(repeats: int, baseline_ref: str) -> dict[str, Any]:
    baseline, baseline_commit, baseline_source_hash, baseline_structure_hash = (
        _head_implementation(baseline_ref)
    )
    candidate_path = Path(_step_surface_geometry_report.__code__.co_filename)
    candidate_source = candidate_path.read_text(encoding="utf-8")
    _, candidate_source_hash, candidate_structure_hash = _implementation_hashes(
        candidate_source
    )
    candidate_commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
    ).strip()
    if baseline_structure_hash == candidate_structure_hash:
        return {
            "status": "NO_COMPARISON_IDENTICAL_IMPLEMENTATIONS",
            "baseline_ref": baseline_ref,
            "baseline_commit": baseline_commit,
            "candidate_commit": candidate_commit,
            "baseline_source_sha256": baseline_source_hash,
            "candidate_source_sha256": candidate_source_hash,
            "baseline_ast_sha256": baseline_structure_hash,
            "candidate_ast_sha256": candidate_structure_hash,
            "repeats": repeats,
            "results": [],
        }
    results: list[dict[str, Any]] = []
    for face_count, center_collision in (
        (16, False),
        (64, False),
        (256, False),
        (32, True),
        (64, True),
        (128, True),
    ):
        vertices, groups, shape = _fixture(face_count, center_collision)
        expected = baseline(vertices, groups, shape, tolerance=1e-7)
        actual = _step_surface_geometry_report(vertices, groups, shape, tolerance=1e-7)
        if actual != expected:
            raise AssertionError(f"Parity mismatch at faces={face_count}")
        baseline_samples: list[float] = []
        candidate_samples: list[float] = []
        for repeat in range(repeats):
            variants = (
                ((baseline, baseline_samples), (_step_surface_geometry_report, candidate_samples))
                if repeat % 2 == 0
                else ((_step_surface_geometry_report, candidate_samples), (baseline, baseline_samples))
            )
            for function, samples in variants:
                start = time.perf_counter()
                report = function(vertices, groups, shape, tolerance=1e-7)
                samples.append(time.perf_counter() - start)
                if report != expected:
                    raise AssertionError(f"Parity changed during timing at faces={face_count}")
        baseline_median = statistics.median(baseline_samples)
        candidate_median = statistics.median(candidate_samples)
        results.append(
            {
                "face_count": face_count,
                "center_collision": center_collision,
                "exact_output_parity": True,
                "baseline_median_seconds": baseline_median,
                "candidate_median_seconds": candidate_median,
                "speedup": baseline_median / candidate_median,
                "baseline_samples_seconds": baseline_samples,
                "candidate_samples_seconds": candidate_samples,
            }
        )
    return {
        "status": "COMPARABLE",
        "baseline_ref": baseline_ref,
        "baseline_commit": baseline_commit,
        "candidate_commit": candidate_commit,
        "baseline_source_sha256": baseline_source_hash,
        "candidate_source_sha256": candidate_source_hash,
        "baseline_ast_sha256": baseline_structure_hash,
        "candidate_ast_sha256": candidate_structure_hash,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "method": "HEAD implementation vs current lazy cKDTree cache; synthetic fake OCP face adapter; OCP extraction cost excluded",
        "repeats": repeats,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--baseline-ref", required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "docs/superpowers/evidence/step-surface-tree-cache-benchmark-2026-11-30.json"
        ),
    )
    args = parser.parse_args()
    result = benchmark(args.repeats, args.baseline_ref)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
