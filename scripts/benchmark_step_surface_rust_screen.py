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
import numpy as np
import scipy
from scipy.spatial import cKDTree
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


def rust_candidate(vertices, groups, shape, tolerance):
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
            return {
                "matches": False,
                "unmatched_face_count": 1,
                "max_vertex_deviation_mm": None,
            }
        imported.append(np.unique(row, axis=0))
    if len(imported) != len(source):
        return {
            "matches": False,
            "unmatched_face_count": abs(len(imported) - len(source)),
            "max_vertex_deviation_mm": None,
        }
    if not source:
        return {
            "matches": True,
            "unmatched_face_count": 0,
            "max_vertex_deviation_mm": 0.0,
        }
    centers = np.asarray([r.mean(axis=0) for r in source])
    tree = cKDTree(centers)
    candidates = []
    for row in imported:
        cand = tree.query_ball_point(row.mean(axis=0), r=tolerance * 4)
        if not cand:
            _, nearest = tree.query(row.mean(axis=0), k=min(8, len(source)))
            cand = np.atleast_1d(nearest).astype(int).tolist()
        candidates.append([int(i) for i in cand if len(source[int(i)]) == len(row)])
    pairs = [(imp, src) for imp, items in enumerate(candidates) for src in items]
    if not pairs:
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
        return baseline(vertices, groups, shape, tolerance=tolerance)
    by_import = [[] for _ in imported]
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
            return baseline(vertices, groups, shape, tolerance=tolerance)
        exact = float(np.max(cKDTree(source[best]).query(row, k=1)[0]))
        if abs(exact - best_score) > 1e-12:
            return baseline(vertices, groups, shape, tolerance=tolerance)
        if exact > tolerance:
            unmatched += 1
            max_dev = max(max_dev, exact)
            continue
        matched[best] = True
        max_dev = max(max_dev, exact)
    return {
        "matches": unmatched == 0 and bool(np.all(matched)),
        "unmatched_face_count": int(max(unmatched, np.count_nonzero(~matched))),
        "max_vertex_deviation_mm": float(max_dev),
    }


class P:
    def __init__(self, p):
        self.p = p

    def toTuple(self):
        return tuple(self.p)


class V:
    def __init__(self, p):
        self.p = p

    def Center(self):
        return P(self.p)


class F:
    def __init__(self, row):
        self.row = row

    def Vertices(self):
        return [V(p) for p in self.row]


class S:
    def __init__(self, rows):
        self.rows = rows

    def Faces(self):
        return [F(r) for r in self.rows]


def fixture(n, collision):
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


out = []
for n, coll in [
    (16, False),
    (64, False),
    (256, False),
    (32, True),
    (64, True),
    (128, True),
]:
    v, g, s = fixture(n, coll)
    expected = baseline(v, g, s, tolerance=1e-7)
    actual = rust_candidate(v, g, s, 1e-7)
    assert actual == expected, (n, coll, expected, actual)
    a = []
    b = []
    for r in range(5):
        variants = (
            ((baseline, a), (rust_candidate, b))
            if r % 2 == 0
            else ((rust_candidate, b), (baseline, a))
        )
        for fn, samples in variants:
            t = time.perf_counter()
            o = fn(v, g, s, tolerance=1e-7)
            samples.append(time.perf_counter() - t)
            assert o == expected
    out.append(
        {
            "faces": n,
            "center_collision": coll,
            "exact_output_parity": True,
            "python_median_s": statistics.median(a),
            "rust_wrapper_median_s": statistics.median(b),
            "speedup": statistics.median(a) / statistics.median(b),
        }
    )
result = {
    "baseline_revision": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
    ).strip(),
    "platform": platform.platform(),
    "python": sys.version,
    "numpy": np.__version__,
    "scipy": scipy.__version__,
    "method": "temporary Rust C ABI directed vertex-set deviation; center cKDTree lookup and greedy report remain Python; times include extraction, packing, FFI, exact winner recomputation, and report",
    "repeats": 5,
    "results": out,
}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, indent=2))
