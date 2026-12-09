import argparse
import ctypes
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol, cast

import numpy as np
import numpy.typing as npt
import scipy  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
from scan2cad_recovery.general_reconstruction import (
    _step_surface_geometry_report as baseline,
)

parser = argparse.ArgumentParser()
parser.add_argument("library", type=Path)
parser.add_argument(
    "--output",
    type=Path,
    default=Path("docs/superpowers/evidence/step-surface-rust-screen-2026-11-30.json"),
)
args = parser.parse_args()
lib = ctypes.CDLL(str(args.library))
D = ctypes.POINTER(ctypes.c_double)
I = ctypes.POINTER(ctypes.c_int)
lib.s2c_step_face_pair_deviations.argtypes = [
    D,
    ctypes.c_int,
    I,
    ctypes.c_int,
    D,
    ctypes.c_int,
    I,
    ctypes.c_int,
    I,
    I,
    ctypes.c_int,
    D,
]
lib.s2c_step_face_pair_deviations.restype = ctypes.c_int


class StepPoint(Protocol):
    def toTuple(self) -> tuple[float, ...]: ...


class StepVertex(Protocol):
    def Center(self) -> StepPoint: ...


class StepFace(Protocol):
    def Vertices(self) -> Sequence[StepVertex]: ...


class StepShape(Protocol):
    def Faces(self) -> Sequence[StepFace]: ...


def rust_candidate(
    vertices: npt.NDArray[Any],
    groups: list[list[int]],
    shape: StepShape,
    tolerance: float,
    fallback_reasons: list[str] | None = None,
) -> dict[str, bool | int | float | None]:
    def record_fallback(reason: str) -> None:
        if fallback_reasons is not None:
            fallback_reasons.append(reason)

    source = [
        np.unique(np.asarray(vertices)[np.asarray(g, dtype=np.int64)], axis=0)
        for g in groups
    ]
    imported = []
    for face in shape.Faces():
        row = np.asarray(
            [v.Center().toTuple() for v in face.Vertices()], dtype=np.float64
        )
        if row.ndim != 2 or row.shape[1:] != (3,):
            record_fallback("preflight_invalid_face")
            return {
                "matches": False,
                "unmatched_face_count": 1,
                "max_vertex_deviation_mm": None,
            }
        imported.append(np.unique(row, axis=0))
    if len(imported) != len(source):
        record_fallback("preflight_face_count_mismatch")
        return {
            "matches": False,
            "unmatched_face_count": abs(len(imported) - len(source)),
            "max_vertex_deviation_mm": None,
        }
    if not source:
        record_fallback("preflight_empty_source")
        return {
            "matches": True,
            "unmatched_face_count": 0,
            "max_vertex_deviation_mm": 0.0,
        }
    centers = np.asarray([r.mean(axis=0) for r in source])
    tree = cKDTree(centers)
    candidates: list[list[int]] = []
    for row in imported:
        cand: list[int] = list(tree.query_ball_point(row.mean(axis=0), r=tolerance * 4))
        if not cand:
            _, nearest = tree.query(row.mean(axis=0), k=min(8, len(source)))
            cand = cast(list[int], np.atleast_1d(nearest).astype(np.int64).tolist())
        candidates.append([index for index in cand if len(source[index]) == len(row)])
    pairs = [(imp, src) for imp, items in enumerate(candidates) for src in items]
    if not pairs:
        record_fallback("preflight_no_face_pairs")
        return {
            "matches": False,
            "unmatched_face_count": len(imported),
            "max_vertex_deviation_mm": 0.0,
        }
    src_offsets = np.r_[0, np.cumsum([len(r) for r in source])].astype(np.int32)
    imp_offsets = np.r_[0, np.cumsum([len(r) for r in imported])].astype(np.int32)
    src_pts = np.ascontiguousarray(np.concatenate(source).reshape(-1), dtype=np.float64)
    imp_pts = np.ascontiguousarray(
        np.concatenate(imported).reshape(-1), dtype=np.float64
    )
    pair_imp = np.ascontiguousarray([x[0] for x in pairs], dtype=np.int32)
    pair_src = np.ascontiguousarray([x[1] for x in pairs], dtype=np.int32)
    scores = np.empty(len(pairs), dtype=np.float64)
    rc = lib.s2c_step_face_pair_deviations(
        src_pts.ctypes.data_as(D),
        src_pts.size,
        src_offsets.ctypes.data_as(I),
        len(source),
        imp_pts.ctypes.data_as(D),
        imp_pts.size,
        imp_offsets.ctypes.data_as(I),
        len(imported),
        pair_imp.ctypes.data_as(I),
        pair_src.ctypes.data_as(I),
        len(pairs),
        scores.ctypes.data_as(D),
    )
    if rc != 0:
        record_fallback(f"rust_status_{rc}")
        return baseline(vertices, groups, shape, tolerance=tolerance)
    by_import: list[list[tuple[int, float]]] = [[] for _ in imported]
    for pair, score in zip(pairs, scores):
        by_import[pair[0]].append((pair[1], float(score)))
    matched = np.zeros(len(source), dtype=bool)
    unmatched = 0
    max_dev = 0.0
    for row, items in zip(imported, by_import):
        remaining = [(idx, dev) for idx, dev in items if not matched[idx]]
        if not remaining:
            unmatched += 1
            continue
        ordered = sorted(enumerate(remaining), key=lambda pair: (pair[1][1], pair[0]))
        best, best_score = ordered[0][1]
        if (len(ordered) > 1 and abs(ordered[1][1][1] - best_score) <= 1e-12) or abs(
            best_score - tolerance
        ) <= 1e-12:
            record_fallback("ambiguous_rust_score")
            return baseline(vertices, groups, shape, tolerance=tolerance)
        exact = float(np.max(cKDTree(source[best]).query(row, k=1)[0]))
        if abs(exact - best_score) > 1e-12:
            record_fallback("rust_score_verification_mismatch")
            return baseline(vertices, groups, shape, tolerance=tolerance)
        if exact > tolerance:
            unmatched += 1
            max_dev = max(max_dev, exact)
            continue
        matched[best] = True
        max_dev = max(max_dev, exact)
    missing_count = cast(int, np.count_nonzero(~matched))
    return {
        "matches": unmatched == 0 and bool(np.all(matched)),
        "unmatched_face_count": max(unmatched, missing_count),
        "max_vertex_deviation_mm": float(max_dev),
    }


class P:
    def __init__(self, p: npt.NDArray[np.float64]) -> None:
        self.p = p

    def toTuple(self) -> tuple[float, ...]:
        return tuple(float(value) for value in self.p)


class V:
    def __init__(self, p: npt.NDArray[np.float64]) -> None:
        self.p = p

    def Center(self) -> P:
        return P(self.p)


class F:
    def __init__(self, row: npt.NDArray[np.float64]) -> None:
        self.row = row

    def Vertices(self) -> list[V]:
        return [V(p) for p in self.row]


class S:
    def __init__(self, rows: list[npt.NDArray[np.float64]]) -> None:
        self.rows = rows

    def Faces(self) -> list[F]:
        return [F(r) for r in self.rows]


def fixture(
    n: int, collision: bool
) -> tuple[npt.NDArray[np.float64], list[list[int]], S]:
    xy = np.asarray([[-1.0, -0.5], [1.0, -0.5], [1.2, 0.7], [-0.8, 1.1]])
    rows = []
    for i in range(n):
        a = 2 * math.pi * i / n
        scale = 1 + 0.001 * i
        rot = np.asarray([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        center = np.zeros(3) if collision else np.asarray([i * 10.0, 0.0, 0.0])
        rows.append(center + np.column_stack((scale * (xy @ rot), np.zeros(4))))
    rows[0] = rows[0] + [0, 0, 0.1]
    vertices = np.concatenate(rows)
    groups = [list(range(i * 4, (i + 1) * 4)) for i in range(n)]
    return vertices, groups, S(rows)


out: list[dict[str, Any]] = []
for n, coll in [
    (16, False),
    (64, False),
    (256, False),
    (32, True),
    (64, True),
    (128, True),
]:
    v, g, s = fixture(n, coll)
    case_fallback_reasons: list[str] = []

    def candidate(
        vertices: npt.NDArray[Any],
        groups: list[list[int]],
        shape: StepShape,
        *,
        tolerance: float,
    ) -> dict[str, bool | int | float | None]:
        return rust_candidate(vertices, groups, shape, tolerance, case_fallback_reasons)

    expected = baseline(v, g, s, tolerance=1e-7)
    actual = candidate(v, g, s, tolerance=1e-7)
    assert actual == expected, (n, coll, expected, actual)
    a: list[float] = []
    b: list[float] = []
    for r in range(5):
        variants = (
            ((baseline, a), (candidate, b))
            if r % 2 == 0
            else ((candidate, b), (baseline, a))
        )
        for fn, samples in variants:
            t = time.perf_counter()
            o = fn(v, g, s, tolerance=1e-7)
            samples.append(time.perf_counter() - t)
            assert o == expected
    result: dict[str, Any] = {
        "faces": n,
        "center_collision": coll,
        "exact_output_parity": True,
        "rust_result_used": not case_fallback_reasons,
        "result_source": "rust" if not case_fallback_reasons else "python_fallback",
        "fallback_reasons": sorted(set(case_fallback_reasons)),
        "python_median_s": statistics.median(a),
        "candidate_median_s": statistics.median(b),
    }
    if not case_fallback_reasons:
        result["speedup"] = statistics.median(a) / statistics.median(b)
    out.append(result)
result = {
    "schema_version": 2,
    "baseline_revision": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
    ).strip(),
    "platform": platform.platform(),
    "python": sys.version,
    "numpy": np.__version__,
    "scipy": scipy.__version__,
    "method": "temporary Rust C ABI directed vertex-set deviation; Python fallback is reported per case and excluded from Rust speedup; center cKDTree lookup and greedy report remain Python",
    "repeats": 5,
    "results": out,
}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, indent=2))
