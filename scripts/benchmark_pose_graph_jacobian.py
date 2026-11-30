"""Compare dense and grouped finite differences in the complete optimizer."""

from __future__ import annotations

import json
import math
import statistics
import time
from pathlib import Path

import numpy as np

import scan2cad_recovery.multiscan_registration as registration
from benchmark_pose_graph_residuals import make_case

original = registration.least_squares


def dense(fun, x0, **kwargs):
    kwargs["jac"] = "2-point"
    return original(fun, x0, **kwargs)


def main():
    records = []
    for views, rotated in (
        (3, False),
        (6, False),
        (10, False),
        (6, True),
        (10, True),
        (20, True),
    ):
        poses, edges = make_case(views, rotated)
        times = {"dense": [], "grouped": []}
        results = {}
        for index in range(9):
            for name in (
                ("dense", "grouped") if index % 2 == 0 else ("grouped", "dense")
            ):
                registration.least_squares = dense if name == "dense" else original
                try:
                    start = time.perf_counter()
                    result = registration.optimize_pose_graph(
                        poses, edges, max_nfev=100
                    )
                    times[name].append(time.perf_counter() - start)
                finally:
                    registration.least_squares = original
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
                "dense_median_s": medians["dense"],
                "grouped_median_s": medians["grouped"],
                "speedup": medians["dense"] / medians["grouped"],
                "dense_p95_s": float(np.percentile(times["dense"], 95)),
                "grouped_p95_s": float(np.percentile(times["grouped"], 95)),
                "parity": True,
            }
        )
    report = {
        "scenario": "full pose optimizer with dense or grouped finite differences",
        "runs_per_backend": 9,
        "limitations": [
            "Synthetic ring graphs on one host; real scan distributions unverified."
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
