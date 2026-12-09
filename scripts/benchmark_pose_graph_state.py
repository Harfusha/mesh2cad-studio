"""Compare scalar and batched state conversion in complete pose optimization."""

from __future__ import annotations

import json
import inspect
import math
import os
import platform
import statistics
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

import scan2cad_recovery.multiscan_registration as registration
if TYPE_CHECKING or __package__:
    from scripts.benchmark_pose_graph_residuals import make_case
else:
    from benchmark_pose_graph_residuals import make_case

least_squares: Any = getattr(registration, "least_squares")


def scalar_state_solver(fun: Any, x0: np.ndarray, **kwargs: Any) -> Any:
    cell = dict(zip(fun.__code__.co_freevars, fun.__closure__))["_state_to_poses"]
    batched = cell.cell_contents
    anchor = inspect.getclosurevars(batched).nonlocals["poses_np"][0]

    def scalar(x: np.ndarray) -> np.ndarray:
        poses = [anchor.copy()]
        for row in x.reshape(-1, 6):
            mat = np.eye(4)
            mat[:3, :3] = Rotation.from_rotvec(row[:3]).as_matrix()
            mat[:3, 3] = row[3:]
            poses.append(mat)
        return np.stack(poses)

    cell.cell_contents = scalar
    try:
        return least_squares(fun, x0, **kwargs)
    finally:
        cell.cell_contents = batched


def main() -> None:
    records: list[dict[str, object]] = []
    for views, rotated in ((3, False), (6, False), (10, False), (6, True)):
        poses, edges = make_case(views, rotated)
        times: dict[str, list[float]] = {"scalar": [], "batched": []}
        results: dict[str, dict[str, Any]] = {}
        for index in range(11):
            for name in (
                ("scalar", "batched") if index % 2 == 0 else ("batched", "scalar")
            ):
                setattr(registration, "least_squares", scalar_state_solver if name == "scalar" else least_squares)
                try:
                    start = time.perf_counter()
                    result = registration.optimize_pose_graph(poses, edges, max_nfev=12)
                    times[name].append(time.perf_counter() - start)
                finally:
                    setattr(registration, "least_squares", least_squares)
                if index == 0:
                    results[name] = result
        assert results["scalar"]["status"] == results["batched"]["status"]
        assert results["scalar"]["iterations"] == results["batched"]["iterations"]
        for key, value in results["scalar"].items():
            if isinstance(value, float):
                assert math.isclose(
                    value, results["batched"][key], rel_tol=1e-10, abs_tol=1e-10
                ), key
        np.testing.assert_allclose(
            results["scalar"]["optimized_poses"],
            results["batched"]["optimized_poses"],
            atol=1e-12,
            rtol=1e-12,
        )
        scalar, batched = (
            statistics.median(times[key]) for key in ("scalar", "batched")
        )
        records.append(
            {
                "views": views,
                "rotated": rotated,
                "scalar_median_s": scalar,
                "batched_median_s": batched,
                "scalar_p95_s": float(np.percentile(times["scalar"], 95)),
                "batched_p95_s": float(np.percentile(times["batched"], 95)),
                "speedup": scalar / batched,
                "parity": True,
            }
        )
    report = {
        "scenario": "full pose optimizer, scalar versus batched state conversion",
        "limitations": [
            "Synthetic graphs on one host; real scan distributions unverified."
        ],
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "runs_per_backend": 11,
        "cases": records,
    }
    path = (
        Path(__file__).resolve().parents[1]
        / "docs/superpowers/evidence/pose-graph-state-batched-2026-11-30.json"
    )
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
