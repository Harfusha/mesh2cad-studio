"""Compare a closest-triangle witness using Decimal, Rust, and trimesh."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, localcontext
from pathlib import Path
from typing import TypedDict, cast

import numpy as np
from numpy.typing import NDArray
import trimesh

from scan2cad_recovery import rust_geometry


class ScreenCase(TypedDict):
    fixture_sha256: str
    worst_point_index: int
    worst_bounded: float
    worst_trimesh: float


class ScreenReport(TypedDict):
    dll_sha256: str
    cases: dict[str, ScreenCase]


def decimal_projection(
    point: NDArray[np.float64], triangle: NDArray[np.float64]
) -> tuple[str, str, str]:
    def subtract(left: list[Decimal], right: list[Decimal]) -> list[Decimal]:
        return [a - b for a, b in zip(left, right)]

    def dot(left: list[Decimal], right: list[Decimal]) -> Decimal:
        return sum((a * b for a, b in zip(left, right)), Decimal(0))

    with localcontext() as context:
        context.prec = 70
        p = [Decimal.from_float(float(v)) for v in point]
        a, b, c = [[Decimal.from_float(float(v)) for v in row] for row in triangle]
        u, v, w = subtract(b, a), subtract(c, a), subtract(p, a)
        normal = [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]
        denom = dot(u, u) * dot(v, v) - dot(u, v) ** 2
        beta = (dot(v, v) * dot(w, u) - dot(u, v) * dot(w, v)) / denom
        gamma = (dot(u, u) * dot(w, v) - dot(u, v) * dot(w, u)) / denom
        assert beta >= 0 and gamma >= 0 and beta + gamma <= 1
        return (
            str(beta),
            str(gamma),
            str(abs(dot(w, normal)) / dot(normal, normal).sqrt()),
        )


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "dist/codex-qef-workers-native-20261201/release/scan2cad_geometry_core.dll"
    )
    screen_path = (
        root
        / "docs/superpowers/evidence/validation-surface-distance-screen-2026-12-01.json"
    )
    screen = cast(ScreenReport, json.loads(screen_path.read_text(encoding="utf-8")))
    assert hashlib.sha256(dll.read_bytes()).hexdigest() == screen["dll_sha256"]
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    report_cases: dict[str, dict[str, object]] = {}
    for name, result in screen["cases"].items():
        fixture = root / "fixtures/real_scans" / name
        assert (
            hashlib.sha256(fixture.read_bytes()).hexdigest() == result["fixture_sha256"]
        )
        mesh = cast(
            trimesh.Trimesh,
            trimesh.load(fixture, file_type="ply", force="mesh", process=True),
        )
        points = np.asarray(mesh.vertices, dtype=np.float64)[:: max(1, len(mesh.vertices) // 500)][
            :500
        ].copy()
        points += np.random.default_rng(42).normal(0, 0.001, size=points.shape)
        point = points[result["worst_point_index"]]
        triangles = np.asarray(mesh.triangles, dtype=np.float64)
        repeated = np.broadcast_to(point, (len(triangles), 3)).copy()
        native = rust_geometry.point_triangle_distances_rust(repeated, triangles)
        assert native is not None
        pairwise = np.linalg.norm(
            trimesh.triangles.closest_point(  # type: ignore[no-untyped-call]  # trimesh geometric helper lacks type stubs.
                triangles, repeated
            )
            - repeated,
            axis=1,
        )
        idx = int(np.argmin(native))
        beta, gamma, decimal_distance = decimal_projection(point, triangles[idx])
        assert abs(float(decimal_distance) - float(native[idx])) < 1e-14
        assert np.isclose(native[idx], result["worst_bounded"], rtol=1e-10, atol=1e-14)
        candidate_ids = np.asarray(
            trimesh.proximity.nearby_faces(mesh, point[None, :])[0]
        )
        candidate_order = candidate_ids[np.argsort(pairwise[candidate_ids])[:2]]
        _, returned_distance, returned_face = trimesh.proximity.closest_point(
            mesh, point[None, :]  # type: ignore[no-untyped-call]  # trimesh proximity helper lacks type stubs.
        )
        a, b, c = triangles[idx]
        ab, ac, ap, bp = b - a, c - a, point - a, point - b
        d1, d2, d3, d4 = ab @ ap, ac @ ap, ab @ bp, ac @ bp
        vc = d1 * d4 - d3 * d2
        report_cases[name] = {
            "point_index": result["worst_point_index"],
            "triangle_index": idx,
            "point": point.tolist(),
            "triangle": triangles[idx].tolist(),
            "barycentric_beta": beta,
            "barycentric_gamma": gamma,
            "decimal_triangle_distance": decimal_distance,
            "rust_triangle_distance": float(native[idx]),
            "trimesh_same_triangle_distance": float(pairwise[idx]),
            "trimesh_all_triangles_min": float(pairwise.min()),
            "trimesh_proximity_distance": result["worst_trimesh"],
            "closest_candidate_faces": candidate_order.tolist(),
            "closest_candidate_distances": pairwise[candidate_order].tolist(),
            "trimesh_returned_face": int(returned_face[0]),
            "trimesh_returned_distance": float(returned_distance[0]),
            "candidate_squared_distance_gap": float(
                abs(
                    pairwise[candidate_order[0]] ** 2
                    - pairwise[candidate_order[1]] ** 2
                )
            ),
            "trimesh_merge_tolerance": float(trimesh.constants.tol.merge),
            "ab_region_determinant": float(vc),
            "trimesh_zero_tolerance": float(trimesh.constants.tol.zero),
        }
    report = {
        "screen_sha256": hashlib.sha256(screen_path.read_bytes()).hexdigest(),
        "dll_sha256": screen["dll_sha256"],
        "cases": report_cases,
        "limits": "Decimal checks the selected triangle, not global mesh distance; per-triangle trimesh brute force is subject to its own tolerance; fixture-derived points only.",
    }
    (
        root / "docs/superpowers/evidence/validation-distance-witness-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
