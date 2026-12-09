"""Screen bounded closest-surface search against exact trimesh validation."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import trimesh

from scan2cad_recovery import rust_geometry, scan_cleaning


def _trimesh_distances(
    mesh: trimesh.Trimesh, points: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    return cast(
        npt.NDArray[np.float64],
        trimesh.proximity.closest_point(mesh, points)[1],  # type: ignore[no-untyped-call]
    )


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "dist/codex-qef-workers-native-20261201/release/scan2cad_geometry_core.dll"
    )
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    names = ("fandisk.ply", "bunny.ply")
    counts = {"native_calls": 0, "native_fallbacks": 0}
    original = rust_geometry.point_triangle_distances_rust

    def observe(*args: Any, **kwargs: Any) -> np.ndarray | None:
        value = original(*args, **kwargs)
        counts["native_fallbacks" if value is None else "native_calls"] += 1
        return value

    rust_geometry.point_triangle_distances_rust = observe
    output = {}
    try:
        for name in names:
            path = root / "fixtures/real_scans" / name
            original_mesh = trimesh.load(
                path, file_type="ply", force="mesh", process=True
            )
            if not isinstance(original_mesh, trimesh.Trimesh):
                raise TypeError("Expected the fixture to load as one triangle mesh")
            points = np.asarray(original_mesh.vertices)[
                :: max(1, len(original_mesh.vertices) // 500)
            ][:500].copy()
            points += np.random.default_rng(42).normal(0, 0.001, size=points.shape)
            faces = np.vstack([original_mesh.faces, original_mesh.faces[0]])
            timings: dict[str, list[float]] = {"trimesh": [], "bounded": []}
            baseline: npt.NDArray[np.float64] | None = None
            fallback_counts: list[int] = []
            max_error = 0.0
            candidate: npt.NDArray[np.float64] | None = None
            candidate_complete: npt.NDArray[np.bool_] | None = None
            for i in range(4):
                for mode in (
                    ("trimesh", "bounded") if i % 2 == 0 else ("bounded", "trimesh")
                ):
                    mesh = trimesh.Trimesh(
                        vertices=original_mesh.vertices, faces=faces, process=False
                    )
                    start = time.perf_counter()
                    if mode == "trimesh":
                        distances = _trimesh_distances(mesh, points)
                    else:
                        distances, complete = scan_cleaning._closest_surface_distances(
                            points, mesh.triangles
                        )
                        missing = np.flatnonzero(~complete)
                        fallback_counts.append(len(missing))
                        if len(missing):
                            distances[missing] = _trimesh_distances(mesh, points[missing])
                        if candidate is None:
                            candidate, candidate_complete = (
                                distances.copy(),
                                complete.copy(),
                            )
                        else:
                            np.testing.assert_array_equal(distances, candidate)
                    elapsed = (time.perf_counter() - start) * 1000
                    if baseline is None:
                        baseline = distances.copy()
                    else:
                        max_error = max(
                            max_error, float(np.max(np.abs(distances - baseline)))
                        )
                        if mode == "trimesh":
                            np.testing.assert_array_equal(distances, baseline)
                    if i:
                        timings[mode].append(elapsed)
            if baseline is None or candidate is None or candidate_complete is None:
                raise AssertionError("Surface distance screen did not produce both results")
            delta = np.abs(candidate - baseline)
            worst = int(np.argmax(delta))
            triangles = np.asarray(original_mesh.triangles)
            closest = cast(
                npt.NDArray[np.float64],
                trimesh.triangles.closest_point(  # type: ignore[no-untyped-call]
                    triangles,
                    np.repeat(points[worst][None, :], len(triangles), axis=0),
                ),
            )
            brute = float(np.linalg.norm(closest - points[worst], axis=1).min())
            output[name] = {
                "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "faces": len(faces),
                "points": len(points),
                "fallback_points": fallback_counts,
                "max_abs_difference": max_error,
                "mismatch_count": int(
                    np.count_nonzero(
                        ~np.isclose(candidate, baseline, rtol=1e-8, atol=1e-12)
                    )
                ),
                "worst_point_index": worst,
                "worst_trimesh": float(baseline[worst]),
                "worst_bounded": float(candidate[worst]),
                "worst_bounded_complete": bool(candidate_complete[worst]),
                "worst_bruteforce": brute,
                "median_ms": {k: statistics.median(v) for k, v in timings.items()},
                "samples_ms": timings,
            }
    finally:
        rust_geometry.point_triangle_distances_rust = original
    assert counts["native_calls"] > 0 and counts["native_fallbacks"] == 0
    report: dict[str, Any] = {
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "scan_cleaning_sha256": hashlib.sha256(
            Path(scan_cleaning.__file__).read_bytes()
        ).hexdigest(),
        "native_dispatch": counts,
        "cases": output,
        "limits": "Screen only; bounded candidate falls back to trimesh for unproved points; fixture-derived jittered points, one host; helper timing only, not full validation or physical accuracy.",
    }
    (
        root
        / "docs/superpowers/evidence/validation-surface-distance-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
