"""Compare complete pose-graph optimization with scalar and batched residuals."""

from __future__ import annotations

import argparse
import inspect
import json
import math
import os
import platform
import statistics
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

import scan2cad_recovery.multiscan_registration as registration


def scalar_least_squares(
    fun: Callable[[np.ndarray], np.ndarray], x0: np.ndarray, **kwargs: Any
) -> Any:
    scope = inspect.getclosurevars(fun).nonlocals
    state_to_poses = scope["_state_to_poses"]
    sources, targets = scope["edge_sources"], scope["edge_targets"]
    matrices, weights = scope["edge_matrices"], scope["edge_weights"]

    def residuals(x: np.ndarray) -> np.ndarray:
        poses = state_to_poses(x)
        output: list[np.ndarray] = []
        for i, j, target, weight in zip(sources, targets, matrices, weights):
            source_pose, target_pose = poses[i], poses[j]
            source_rotation = source_pose[:3, :3]
            relative_rotation = source_rotation.T @ target_pose[:3, :3]
            relative_translation = source_rotation.T @ (
                target_pose[:3, 3] - source_pose[:3, 3]
            )
            rotation_error = Rotation.from_matrix(
                target[:3, :3].T @ relative_rotation
            ).as_rotvec()
            output.append(
                np.concatenate(
                    (rotation_error * 50.0, relative_translation - target[:3, 3])
                )
                * weight
            )
        return np.concatenate(output)

    return scipy_least_squares(residuals, x0, **kwargs)


scipy_least_squares: Any = getattr(registration, "least_squares")


def make_case(
    count: int, rotated: bool = False
) -> tuple[list[np.ndarray | list[list[float]]], list[dict[str, Any]]]:
    rng = np.random.default_rng(42 + count)
    poses: list[np.ndarray | list[list[float]]] = []
    edges: list[dict[str, Any]] = []
    truth: list[np.ndarray] = []
    for i in range(count):
        exact = np.eye(4)
        exact[:3, 3] = [i * 10.0, 0.0, 0.0]
        if rotated:
            exact[:3, :3] = Rotation.from_euler(
                "xyz", [i * 3, -i * 2, i * 12], degrees=True
            ).as_matrix()
        truth.append(exact)
        pose = np.eye(4)
        pose[:3, :3] = exact[:3, :3]
        pose[:3, 3] = exact[:3, 3] + rng.normal(scale=0.2, size=3)
        poses.append(pose)
    for i in range(count):
        j = (i + 1) % count
        relative = np.linalg.inv(truth[i]) @ truth[j]
        if rotated and i == count - 1:
            relative[0, 3] += 0.15
        edges.append({"from_idx": i, "to_idx": j, "relative_matrix": relative})
    return poses, edges


def run(
    poses: list[np.ndarray | list[list[float]]],
    edges: list[dict[str, Any]],
    scalar: bool,
) -> dict[str, Any]:
    setattr(registration, "least_squares", scalar_least_squares if scalar else scipy_least_squares)
    try:
        return registration.optimize_pose_graph(poses, edges, max_nfev=12)
    finally:
        setattr(registration, "least_squares", scipy_least_squares)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=15)
    args = parser.parse_args()
    if args.runs < 5:
        parser.error("At least five runs are required")
    results: list[dict[str, object]] = []
    for count, rotated in ((3, False), (6, False), (10, False), (3, True), (6, True)):
        poses, edges = make_case(count, rotated)
        scalar = run(poses, edges, True)
        batched = run(poses, edges, False)
        assert scalar.keys() == batched.keys()
        for key in scalar:
            if key == "optimized_poses":
                np.testing.assert_allclose(
                    scalar[key], batched[key], atol=1e-12, rtol=1e-12
                )
            elif isinstance(scalar[key], float):
                assert math.isclose(
                    scalar[key], batched[key], rel_tol=1e-10, abs_tol=1e-10
                )
            else:
                assert scalar[key] == batched[key], key
        timings: dict[str, list[float]] = {"scalar": [], "batched": []}
        for index in range(args.runs):
            for name in (
                ("scalar", "batched") if index % 2 == 0 else ("batched", "scalar")
            ):
                start = time.perf_counter()
                run(poses, edges, name == "scalar")
                timings[name].append(time.perf_counter() - start)
        median = {key: statistics.median(values) for key, values in timings.items()}
        results.append(
            {
                "views": count,
                "rotated_with_drift": rotated,
                "edges": len(edges),
                "parity": True,
                "scalar_median_s": median["scalar"],
                "batched_median_s": median["batched"],
                "scalar_p95_s": float(np.percentile(timings["scalar"], 95)),
                "batched_p95_s": float(np.percentile(timings["batched"], 95)),
                "speedup": median["scalar"] / median["batched"],
            }
        )
    report = {
        "scenario": "complete pose-graph optimization, alternating paired runs",
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "runs_per_backend": args.runs,
        "cases": results,
        "limitations": [
            "Synthetic loop graphs on one host; real scan distributions unverified."
        ],
    }
    output = (
        Path(__file__).resolve().parents[1]
        / "docs/superpowers/evidence/pose-graph-batched-2026-11-30.json"
    )
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
