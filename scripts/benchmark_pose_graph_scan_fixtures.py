"""Compare pose optimizers on synthetic views derived from scan fixture geometry."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

import scan2cad_recovery.multiscan_registration as registration

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL: Any = getattr(registration, "least_squares")


def dense(fun: Any, x0: np.ndarray, **kwargs: Any) -> Any:
    kwargs["jac"] = "2-point"
    return ORIGINAL(fun, x0, **kwargs)


def build_case(
    path: Path,
) -> tuple[list[np.ndarray | list[list[float]]], list[dict[str, Any]], int, float]:
    mesh = trimesh.load(path, process=False)
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError("Pose graph fixture did not load as a triangle mesh")
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    assert vertices.shape[0] > 100 and np.isfinite(vertices).all()
    center = vertices.mean(axis=0)
    extent = np.ptp(vertices, axis=0)
    diagonal = float(np.linalg.norm(extent))
    assert diagonal > 0
    rng = np.random.default_rng(20261201)
    truth: list[np.ndarray] = []
    initial: list[np.ndarray | list[list[float]]] = []
    edges: list[dict[str, Any]] = []
    for index in range(8):
        angle = index * 2 * math.pi / 8
        pose = np.eye(4)
        pose[:3, :3] = Rotation.from_euler(
            "zyx", [angle, 0.1 * math.sin(angle), 0.05 * math.cos(angle)]
        ).as_matrix()
        pose[:3, 3] = center + diagonal * np.array(
            [0.3 * math.cos(angle), 0.3 * math.sin(angle), 0.05 * math.sin(2 * angle)]
        )
        truth.append(pose)
        noisy = pose.copy()
        noisy[:3, :3] = (
            Rotation.from_rotvec(rng.normal(scale=0.005, size=3)).as_matrix()
            @ pose[:3, :3]
        )
        noisy[:3, 3] += rng.normal(scale=diagonal * 0.002, size=3)
        initial.append(noisy)
    for index in range(8):
        for offset in (1, 2):
            target = (index + offset) % 8
            relative = np.linalg.inv(truth[index]) @ truth[target]
            relative[:3, 3] += rng.normal(scale=diagonal * 0.0002, size=3)
            edges.append(
                {
                    "from_idx": index,
                    "to_idx": target,
                    "relative_matrix": relative,
                    "weight": 0.5 if offset == 2 else 1.0,
                }
            )
    return initial, edges, len(vertices), diagonal


def main() -> None:
    records: list[dict[str, object]] = []
    for name in ("bunny.ply", "fandisk.ply", "screwdriver.ply"):
        path = ROOT / "fixtures/real_scans" / name
        poses, edges, vertex_count, diagonal = build_case(path)
        timings: dict[str, list[float]] = {"dense": [], "auto": []}
        results: dict[str, dict[str, Any]] = {}
        for run in range(7):
            for mode in ("dense", "auto") if run % 2 == 0 else ("auto", "dense"):
                setattr(registration, "least_squares", dense if mode == "dense" else ORIGINAL)
                try:
                    start = time.perf_counter()
                    result = registration.optimize_pose_graph(
                        poses, edges, max_nfev=100
                    )
                    timings[mode].append(time.perf_counter() - start)
                finally:
                    setattr(registration, "least_squares", ORIGINAL)
                if run == 0:
                    results[mode] = result
        a, b = results["dense"], results["auto"]
        assert a["status"] == b["status"] and a["iterations"] == b["iterations"]
        np.testing.assert_allclose(
            a["optimized_poses"], b["optimized_poses"], atol=1e-10, rtol=1e-10
        )
        for key, value in a.items():
            if isinstance(value, float):
                assert math.isclose(value, b[key], rel_tol=1e-9, abs_tol=1e-10), key
        d, g = (statistics.median(timings[mode]) for mode in ("dense", "auto"))
        records.append(
            {
                "fixture": name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "vertices": vertex_count,
                "source_diagonal": diagonal,
                "edges": len(edges),
                "dense_median_s": d,
                "auto_median_s": g,
                "speedup": d / g,
                "status": a["status"],
                "parity": True,
            }
        )
    report = {
        "scenario": "pose graph with simulated camera poses derived from scan geometry",
        "runs_per_backend": 7,
        "limitations": [
            "Views and constraints are generated from fixture bounds; these are not independently captured scans or measured registration poses.",
            "Single host; source units are not normalized.",
        ],
        "cases": records,
    }
    path = ROOT / "docs/superpowers/evidence/pose-graph-scan-fixtures-2026-11-30.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
