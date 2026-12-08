"""Screen a temporary Rust edge-count kernel against validation's NumPy path."""

from __future__ import annotations

import _ctypes
import ctypes
import hashlib
import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
import trimesh


RUST = r"""
use std::collections::HashMap;
#[no_mangle]
pub unsafe extern "C" fn edge_counts(faces: *const i64, count: usize, vertex_count: usize, output: *mut usize) -> i32 {
    if faces.is_null() || output.is_null() || count.checked_mul(3).is_none() { return -1; }
    let a = std::slice::from_raw_parts(faces, count * 3);
    let mut counts = HashMap::<(i64,i64), u32>::new();
    for tri in a.chunks_exact(3) {
        if tri.iter().any(|&v| v < 0 || v as u64 >= vertex_count as u64) { return -1; }
        for (x,y) in [(tri[0],tri[1]),(tri[1],tri[2]),(tri[2],tri[0])] {
            let key = if x <= y { (x,y) } else { (y,x) };
            let n = counts.entry(key).or_insert(0);
            *n = n.saturating_add(1);
        }
    }
    *output = counts.values().filter(|&&n| n == 1).count();
    *output.add(1) = counts.values().filter(|&&n| n > 2).count();
    0
}
"""


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    fixtures = root / "fixtures/real_scans"
    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-edge-screen-") as temp:
        tmp = Path(temp)
        source = tmp / "edge.rs"
        dll = tmp / "edge.dll"
        source.write_text(RUST, encoding="utf-8")
        subprocess.run(
            ["rustc", "--crate-type=cdylib", "-O", str(source), "-o", str(dll)],
            check=True,
            capture_output=True,
            text=True,
        )
        lib = ctypes.CDLL(str(dll))
        try:
            fun = lib.edge_counts
            fun.argtypes = [
                ctypes.POINTER(ctypes.c_int64),
                ctypes.c_size_t,
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_size_t),
            ]
            fun.restype = ctypes.c_int
            fandisk = trimesh.load(
                fixtures / "fandisk.ply", file_type="ply", force="mesh", process=True
            )
            bunny = trimesh.load(
                fixtures / "bunny.ply", file_type="ply", force="mesh", process=True
            )
            if not isinstance(fandisk, trimesh.Trimesh) or not isinstance(
                bunny, trimesh.Trimesh
            ):
                raise TypeError("Edge-incidence fixtures must load as triangle meshes")
            dense = bunny.subdivide()
            rng = np.random.default_rng(42)
            random_vertices = rng.random((300, 3))
            random_faces = rng.integers(0, 300, size=(1000, 3), dtype=np.int64)
            cases: list[tuple[str, NDArray[Any], NDArray[Any]]] = [
                (
                    "fandisk",
                    fandisk.vertices,
                    np.vstack([fandisk.faces, fandisk.faces[0]]),
                ),
                ("bunny", bunny.vertices, np.vstack([bunny.faces, bunny.faces[0]])),
                (
                    "bunny_subdivided",
                    dense.vertices,
                    np.vstack([dense.faces, dense.faces[0]]),
                ),
                ("seeded_degenerate", random_vertices, random_faces),
            ]
            for label, vertices, faces in cases:
                faces = np.ascontiguousarray(faces, dtype=np.int64)
                samples: dict[str, list[float]] = {"numpy": [], "rust": []}
                expected: tuple[int, int] | None = None
                for run in range(6):
                    for mode in (
                        ("numpy", "rust") if run % 2 == 0 else ("rust", "numpy")
                    ):
                        mesh = trimesh.Trimesh(
                            vertices=vertices, faces=faces, process=False
                        )
                        assert not mesh.is_watertight
                        start = time.perf_counter()
                        if mode == "numpy":
                            counts = np.bincount(mesh.edges_unique_inverse)
                            observed = (
                                int(np.count_nonzero(counts == 1)),
                                int(np.count_nonzero(counts > 2)),
                            )
                        else:
                            output = (ctypes.c_size_t * 2)()
                            rc = fun(
                                faces.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
                                len(faces),
                                len(vertices),
                                output,
                            )
                            assert rc == 0
                            observed = tuple(output)
                        elapsed = (time.perf_counter() - start) * 1000
                        if expected is None:
                            expected = observed
                        assert observed == expected, (label, mode, observed, expected)
                        if run:
                            samples[mode].append(elapsed)
                if expected is None:
                    raise RuntimeError(f"No edge-incidence result produced: {label}")
                results[label] = {
                    "vertices": len(vertices),
                    "faces": len(faces),
                    "boundary_edges": expected[0],
                    "nonmanifold_edges": expected[1],
                    "median_ms": {k: statistics.median(v) for k, v in samples.items()},
                    "samples_ms": samples,
                }
        finally:
            _ctypes.FreeLibrary(lib._handle)

    report = {
        "source_sha256": hashlib.sha256(RUST.encode()).hexdigest(),
        "logical_cpu_count": os.cpu_count(),
        "fixture_sha256": {
            name: hashlib.sha256((fixtures / name).read_bytes()).hexdigest()
            for name in ("fandisk.ply", "bunny.ply")
        },
        "cases": results,
        "limits": "Temporary Rust prototype, diagnostic edge counting only, after Trimesh watertightness check; single host; not application or GPU benchmarks; peak memory not measured.",
    }
    (
        root / "docs/superpowers/evidence/edge-incidence-rust-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
