"""Screen sparse finite differences on complete synthetic SfM reconstructions."""

from __future__ import annotations

import inspect
import json
import runpy
import statistics
import time
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
import scipy.optimize  # type: ignore[import-untyped]  # SciPy's optimizer stubs are unavailable.
from scipy.optimize._numdiff import approx_derivative  # type: ignore[import-untyped]  # SciPy's optimizer stubs are unavailable.
import scipy.sparse  # type: ignore[import-untyped]

from scan2cad_recovery.adaptive.photogrammetry import PhotogrammetryEngine, PhotogrammetryResult


def main() -> None:
    images, matrix = runpy.run_path("tests/test_w2_reconstruction_algorithms.py")["_render_textured_plane_views"]()
    original = scipy.optimize.least_squares
    timings: dict[str, list[float]] = {"dense": [], "sparse": [], "grouped_dense": [], "grouped_hand": [], "production": []}
    outputs: dict[str, PhotogrammetryResult] = {}
    work: dict[str, list[dict[str, Any]]] = {name: [] for name in timings}
    jacobian_checks: list[dict[str, int]] = []

    def run(mode: str) -> tuple[float, PhotogrammetryResult]:
        cv2.setRNGSeed(20261203)
        engine = PhotogrammetryEngine()
        engine._ensure_detectors()
        if engine._sift is None:
            raise RuntimeError("SIFT detector unavailable")
        assert engine._sift.getNFeatures() == 2000

        def observed(
            fun: Callable[[np.ndarray], np.ndarray],
            x0: np.ndarray,
            *args: Any,
            **kwargs: Any,
        ) -> Any:
            closure = inspect.getclosurevars(fun).nonlocals
            obs_v, obs_l = closure["obs_v"], closure["obs_l"]
            n_free, slots = closure["n_free"], closure["v_to_slot"]
            production_jac = kwargs.pop("jac", None)
            calls = 0

            def residual(value: np.ndarray) -> np.ndarray:
                nonlocal calls
                calls += 1
                return fun(value)

            if mode == "production":
                if production_jac is None:
                    raise RuntimeError("Production Jacobian missing")
                kwargs["jac"] = production_jac
            elif mode != "dense":
                rows, columns = [], []
                for i, (view, landmark) in enumerate(zip(obs_v, obs_l, strict=True)):
                    point_cols = list(range(n_free * 6 + int(landmark) * 3, n_free * 6 + int(landmark) * 3 + 3))
                    camera_cols = list(range(slots[int(view)] * 6, slots[int(view)] * 6 + 6)) if int(view) in slots else []
                    cols = camera_cols + point_cols
                    for row in (2 * i, 2 * i + 1):
                        rows.extend([row] * len(cols))
                        columns.extend(cols)
                pattern = scipy.sparse.coo_matrix(
                    (np.ones(len(rows)), (rows, columns)), shape=(2 * len(obs_v), len(x0))
                ).tocsr()
                if mode == "sparse":
                    kwargs["jac_sparsity"] = pattern
                elif mode == "grouped_dense":
                    kwargs["jac"] = lambda x: approx_derivative(
                        residual, x, method="2-point", sparsity=pattern
                    ).toarray()
                else:
                    camera_slots = np.array([slots.get(int(view), -1) for view in obs_v], dtype=np.int64)
                    point_columns = n_free * 6 + obs_l.astype(np.int64) * 3
                    observation_rows = np.arange(len(obs_v), dtype=np.int64)

                    def jacobian(x: np.ndarray) -> np.ndarray:
                        base = residual(x)
                        step = np.sqrt(np.finfo(np.float64).eps) * np.where(x >= 0, 1.0, -1.0) * np.maximum(1.0, np.abs(x))
                        jac = np.zeros((len(base), len(x)), dtype=np.float64)
                        for k in range(9):
                            if k < 6:
                                indices = np.arange(n_free, dtype=np.int64) * 6 + k
                                selected = camera_slots >= 0
                                selected_rows = observation_rows[selected]
                                selected_columns = camera_slots[selected] * 6 + k
                            else:
                                indices = n_free * 6 + np.arange((len(x) - n_free * 6) // 3) * 3 + (k - 6)
                                selected_rows = observation_rows
                                selected_columns = point_columns + (k - 6)
                            if not len(indices):
                                continue
                            shifted = x.copy()
                            shifted[indices] += step[indices]
                            actual_step = shifted[indices] - x[indices]
                            difference = residual(shifted) - base
                            denominator = actual_step[camera_slots[selected]] if k < 6 else actual_step[obs_l]
                            for component in (0, 1):
                                rr = 2 * selected_rows + component
                                jac[rr, selected_columns] = difference[rr] / denominator
                        return jac

                    for x in (x0, -x0, np.zeros_like(x0)):
                        expected_jac = approx_derivative(residual, x, method="2-point")
                        actual_jac = jacobian(x)
                        if not np.array_equal(expected_jac, actual_jac):
                            raise AssertionError("Grouped finite difference changed the dense Jacobian")
                        jacobian_checks.append({"variables": len(x), "rows": len(expected_jac)})
                    kwargs["jac"] = jacobian
            result = original(residual, x0, *args, **kwargs)
            work[mode].append({"calls": calls, "nfev": result.nfev, "njev": result.njev,
                               "cost": float(result.cost), "status": result.status})
            return result

        setattr(scipy.optimize, "least_squares", observed)
        try:
            start = time.perf_counter()
            result = engine.reconstruct_unposed_multiview(images, matrix, min_inliers=10)
            elapsed = (time.perf_counter() - start) * 1000
        finally:
            setattr(scipy.optimize, "least_squares", original)
        if not result.diagnostics.get("bundle_adjusted"):
            raise RuntimeError(f"bundle adjustment not reached: {result.diagnostics}")
        return elapsed, result

    for iteration in range(3):
        order = ("dense", "sparse", "grouped_dense", "grouped_hand", "production")
        for mode in (order if iteration % 2 == 0 else order[::-1]):
            elapsed, result = run(mode)
            timings[mode].append(elapsed)
            outputs[mode] = result
    dense, sparse = outputs["dense"], outputs["sparse"]
    if dense.points_3d.shape != sparse.points_3d.shape:
        raise RuntimeError("Landmark counts differ")
    delta = dense.points_3d.astype(np.float64) - sparse.points_3d.astype(np.float64)
    camera_delta = [float(np.max(np.abs(a.t_vec - b.t_vec))) for a, b in zip(dense.camera_poses, sparse.camera_poses, strict=True)]
    grouped = outputs["grouped_dense"]
    grouped_delta = dense.points_3d.astype(np.float64) - grouped.points_3d.astype(np.float64)
    hand = outputs["grouped_hand"]
    hand_delta = dense.points_3d.astype(np.float64) - hand.points_3d.astype(np.float64)
    production = outputs["production"]
    production_delta = dense.points_3d.astype(np.float64) - production.points_3d.astype(np.float64)
    if not np.array_equal(dense.points_3d, production.points_3d) or dense.diagnostics != production.diagnostics:
        raise AssertionError("Production reconstruction changed")
    payload = {"feature_limit_per_image": 2000, "repeats": 3, "samples_ms": timings,
               "median_ms": {name: statistics.median(values) for name, values in timings.items()},
               "diagnostics": {name: result.diagnostics for name, result in outputs.items()},
               "work": work, "landmark_max_abs_difference": float(np.max(np.abs(delta))),
               "landmark_rms_difference": float(np.sqrt(np.mean(delta ** 2))),
               "landmark_coordinate_rms": float(np.sqrt(np.mean(dense.points_3d.astype(np.float64) ** 2))),
               "camera_translation_max_abs_differences": camera_delta,
               "exact_point_parity": bool(np.array_equal(dense.points_3d, sparse.points_3d)),
               "grouped_dense_max_abs_difference": float(np.max(np.abs(grouped_delta))),
               "grouped_dense_exact_point_parity": bool(np.array_equal(dense.points_3d, grouped.points_3d)),
               "grouped_hand_max_abs_difference": float(np.max(np.abs(hand_delta))),
               "grouped_hand_exact_point_parity": bool(np.array_equal(dense.points_3d, hand.points_3d)),
               "grouped_hand_exact_camera_parity": all(
                   np.array_equal(a.r_mat, b.r_mat) and np.array_equal(a.t_vec, b.t_vec)
                   for a, b in zip(dense.camera_poses, hand.camera_poses, strict=True)
               ),
               "grouped_hand_exact_confidence_parity": (
                   dense.confidence is None and hand.confidence is None
                   or dense.confidence is not None and hand.confidence is not None
                   and bool(np.array_equal(dense.confidence, hand.confidence))
               ),
               "production_max_abs_difference": float(np.max(np.abs(production_delta))),
               "production_exact_camera_parity": all(
                   np.array_equal(a.r_mat, b.r_mat) and np.array_equal(a.t_vec, b.t_vec)
                   for a, b in zip(dense.camera_poses, production.camera_poses, strict=True)
               ),
               "production_exact_confidence_parity": (
                   dense.confidence is None and production.confidence is None
                   or dense.confidence is not None and production.confidence is not None
                   and bool(np.array_equal(dense.confidence, production.confidence))
               ),
               "jacobian_checks": jacobian_checks,
               "note": "Synthetic default-detector screen; sparse solver changes optimization trajectory."}
    Path("docs/superpowers/evidence/sfm-grouped-production-default-2026-12-01.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("median_ms", "landmark_max_abs_difference", "exact_point_parity", "grouped_dense_exact_point_parity", "grouped_hand_max_abs_difference", "grouped_hand_exact_point_parity", "diagnostics")}))


if __name__ == "__main__":
    main()
