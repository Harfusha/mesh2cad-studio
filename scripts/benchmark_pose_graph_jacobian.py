"""Compare dense and grouped finite differences in the complete optimizer."""

from __future__ import annotations

import json
import math
import statistics
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

import numpy as np

import scan2cad_recovery.multiscan_registration as registration
if TYPE_CHECKING or __package__:
    from scripts.benchmark_pose_graph_residuals import make_case
else:
    from benchmark_pose_graph_residuals import make_case

original: Any = getattr(registration, "least_squares")


def dense(
    fun: Callable[[np.ndarray], np.ndarray], x0: np.ndarray, **kwargs: Any
) -> Any:
    kwargs["jac"] = "2-point"
    return original(fun, x0, **kwargs)


def main() -> None:
    records: list[dict[str, Any]] = []
    for views, rotated, topology in (
        (3, False, "ring"),
        (6, False, "ring"),
        (10, False, "ring"),
        (6, True, "ring"),
        (10, True, "ring"),
        (20, True, "ring"),
        (6, False, "nearly_complete"),
        (10, False, "nearly_complete"),
        (16, False, "nearly_complete"),
    ):
        poses, edges = make_case(views, rotated)
        if topology == "nearly_complete":
            edges = []
            for source in range(views):
                for target in range(source + 1, views):
                    if (source, target) == (1, 2):
                        continue
                    relative = np.eye(4)
                    relative[0, 3] = (target - source) * 10.0
                    edges.append(
                        {
                            "from_idx": source,
                            "to_idx": target,
                            "relative_matrix": relative,
                        }
                    )
        edge_pairs = np.asarray([(edge["from_idx"], edge["to_idx"]) for edge in edges])
        _, color_count = registration._grouped_pose_graph_jacobian(
            lambda _: np.empty(0, dtype=np.float64), views, edge_pairs
        )
        selected = (
            "grouped"
            if registration._should_use_grouped_pose_graph_jacobian(
                views, color_count
            )
            else "dense"
        )
        times: dict[str, list[float]] = {"dense": [], "grouped": []}
        results: dict[str, dict[str, Any]] = {}
        for index in range(9):
            for name in (
                ("dense", "grouped") if index % 2 == 0 else ("grouped", "dense")
            ):
                setattr(
                    registration,
                    "least_squares",
                    dense if name == "dense" else original,
                )
                try:
                    start = time.perf_counter()
                    result = registration.optimize_pose_graph(
                        poses, edges, max_nfev=100
                    )
                    times[name].append(time.perf_counter() - start)
                finally:
                    setattr(registration, "least_squares", original)
                if index == 0:
                    results[name] = result
        a, b = results["dense"], results["grouped"]
        assert a["status"] == b["status"] and a["iterations"] == b["iterations"]
        np.testing.assert_allclose(
            a["optimized_poses"], b["optimized_poses"], atol=1e-12, rtol=1e-12
        )
        for key, value in a.items():
            if isinstance(value, float):
                assert math.isclose(value, b[key], rel_tol=1e-10, abs_tol=1e-10), key
        medians = {key: statistics.median(values) for key, values in times.items()}
        records.append(
            {
                "views": views,
                "rotated": rotated,
                "topology": topology,
                "auto_backend": selected,
                "dense_median_s": medians["dense"],
                "auto_median_s": medians["grouped"],
                "speedup": medians["dense"] / medians["grouped"],
                "dense_p95_s": float(np.percentile(times["dense"], 95)),
                "auto_p95_s": float(np.percentile(times["grouped"], 95)),
                "parity": True,
            }
        )
    report = {
        "scenario": "full pose optimizer with dense or grouped finite differences",
        "runs_per_backend": 9,
        "limitations": [
            "Synthetic graphs on one host; real scan distributions unverified."
        ],
        "cases": records,
    }
    path = (
        Path(__file__).resolve().parents[1]
        / "docs/superpowers/evidence/pose-graph-jacobian-2026-11-30.json"
    )
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
