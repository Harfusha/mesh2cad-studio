"""Screen a temporary Rust Euler kernel inside the complete component signature."""

from __future__ import annotations

import _ctypes
import ctypes
import json
import statistics
import subprocess
import tempfile
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

import numpy as np

from scan2cad_recovery import mesh_components

EulerKernel = Callable[[np.ndarray, np.ndarray, np.ndarray], tuple[int, ...]]

RUST = r"""
use std::collections::HashSet;
#[no_mangle]
pub unsafe extern "C" fn euler(faces: *const u64, owners: *const u64, n: usize, count: usize, output: *mut i64) {
    let faces = unsafe { std::slice::from_raw_parts(faces, n * 3) };
    let owners = unsafe { std::slice::from_raw_parts(owners, n) };
    let output = unsafe { std::slice::from_raw_parts_mut(output, count) };
    output.fill(0);
    let mut vertices = HashSet::<(u64,u64)>::new();
    for i in 0..n {
        let owner = owners[i]; output[owner as usize] += 1;
        for axis in 0..3 {
            if vertices.insert((owner, faces[i*3+axis])) { output[owner as usize] += 1; }
        }
    }
    drop(vertices);
    let mut edges = HashSet::<(u64,u64,u64)>::new();
    for i in 0..n {
        let owner = owners[i];
        for (a,b) in [(0,1),(1,2),(2,0)] {
            let first=faces[i*3+a]; let second=faces[i*3+b];
            let edge=(owner, first.min(second), first.max(second));
            if edges.insert(edge) { output[owner as usize] -= 1; }
        }
    }
}
"""


def main() -> None:
    rng = np.random.default_rng(42)
    fixtures: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for count in (100, 1000, 5000, 20_000):
        base = np.arange(count, dtype=np.int64)[:, None] * 4
        faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
        labels = np.tile(np.arange(count, dtype=np.int64) * 7 + 3, 2)
        permutation = rng.permutation(len(faces))
        fixtures[str(count)] = (faces[permutation], labels[permutation])
    count = 2500
    large_base = np.arange(count, dtype=np.uint64) * 4 + np.uint64(2**63)
    zeros = np.zeros(count, dtype=np.uint64)
    large_faces = np.vstack((np.column_stack((zeros, large_base + 1, large_base + 2)),
                             np.column_stack((zeros, large_base + 2, large_base + 3))))
    large_labels = np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2)
    large_faces[::13, 1] = large_faces[::13, 0]
    fixtures["shared_degenerate_u64"] = (large_faces, large_labels)
    report: dict[str, dict[str, object]] = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-euler-rust-") as temp, ExitStack() as handles:
        source, path = Path(temp) / "euler.rs", Path(temp) / "euler.dll"
        source.write_text(RUST, encoding="utf-8")
        subprocess.run(["rustc", "--crate-type", "cdylib", "-C", "opt-level=3", str(source), "-o", str(path)], check=True, capture_output=True)
        dll = ctypes.CDLL(str(path)); handles.callback(_ctypes.FreeLibrary, dll._handle)
        dll.euler.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p]
        dll.euler.restype = None
        original = mesh_components._component_euler_batched
        handles.callback(setattr, mesh_components, "_component_euler_batched", original)
        def candidate(
            faces: np.ndarray, owners: np.ndarray, face_counts: np.ndarray
        ) -> tuple[int, ...]:
            f = np.ascontiguousarray(faces, dtype=np.uint64)
            c = np.ascontiguousarray(owners, dtype=np.uint64)
            output = np.empty(len(face_counts), dtype=np.int64)
            dll.euler(f.ctypes.data, c.ctypes.data, len(faces), len(output), output.ctypes.data)
            return tuple(sorted(map(int, output)))
        for name, (faces, labels) in fixtures.items():
            samples: dict[str, list[float]] = {"baseline": [], "rust": []}
            reference: tuple[int, ...] | None = None
            for iteration in range(5):
                order = ("baseline", "rust") if iteration % 2 == 0 else ("rust", "baseline")
                for mode in order:
                    setattr(
                        mesh_components,
                        "_component_euler_batched",
                        original if mode == "baseline" else candidate,
                    )
                    started = time.perf_counter(); result = mesh_components.component_euler_signature(faces, labels)
                    samples[mode].append((time.perf_counter() - started) * 1000)
                    if reference is None:
                        reference = result
                    if result != reference:
                        raise RuntimeError(f"Euler signature differs: {name}")
            assert reference is not None
            report[name] = {"faces": len(faces), "components": len(reference), "samples_ms": samples,
                            "median_ms": {key: statistics.median(values) for key, values in samples.items()}, "exact_parity": True}
    print(json.dumps({"cases": report, "limitations": "Temporary trusted-input prototype; no production ABI or GPU."}, indent=2))


if __name__ == "__main__":
    main()
