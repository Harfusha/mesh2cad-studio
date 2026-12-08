"""Screen a temporary Rust union-find kernel in the complete boundary signature."""

from __future__ import annotations

import _ctypes
import ctypes
import inspect
import json
import statistics
import subprocess
import tempfile
import time
from contextlib import ExitStack
from collections.abc import Callable
from pathlib import Path
from typing import TypeAlias

import numpy as np

from scan2cad_recovery import mesh_components

BoundarySignature: TypeAlias = Callable[[np.ndarray, np.ndarray], tuple[int, ...]]

RUST = r"""
use std::collections::HashMap;
fn root(parent: &mut [usize], mut i: usize) -> usize {
    while parent[i] != i { parent[i] = parent[parent[i]]; i = parent[i]; }
    i
}
#[no_mangle]
pub unsafe extern "C" fn boundary(edges: *const u64, owners: *const u64, n: usize, count: usize, output: *mut u64) {
    let edges = unsafe { std::slice::from_raw_parts(edges, n * 2) };
    let owners = unsafe { std::slice::from_raw_parts(owners, n) };
    let output = unsafe { std::slice::from_raw_parts_mut(output, count) };
    output.fill(0);
    let mut ids = HashMap::<(u64,u64),usize>::new();
    let mut parent = Vec::<usize>::new();
    for i in 0..n {
        let group = owners[i];
        let a = *ids.entry((group, edges[2*i])).or_insert_with(|| { let j=parent.len(); parent.push(j); j });
        let b = *ids.entry((group, edges[2*i+1])).or_insert_with(|| { let j=parent.len(); parent.push(j); j });
        let ra = root(&mut parent, a); let rb = root(&mut parent, b);
        if ra != rb { parent[rb] = ra; }
    }
    for ((group,_), index) in ids {
        if root(&mut parent, index) == index { output[group as usize] += 1; }
    }
}
"""


def main() -> None:
    original = mesh_components.component_boundary_signature
    code = inspect.getsource(original)
    marker = "    if len(labels) >= 4096 and len(unique_labels) > 64:\n"
    inject = """    if len(labels) >= 4096 and len(unique_labels) > 64:
        return rust_boundary(boundary_edges, boundary_owners, component_numbers)
"""
    if code.count(marker) != 1:
        raise RuntimeError("Unexpected boundary source")
    with tempfile.TemporaryDirectory(prefix="scan2cad-boundary-rust-") as temp, ExitStack() as handles:
        source, path = Path(temp) / "boundary.rs", Path(temp) / "boundary.dll"
        source.write_text(RUST, encoding="utf-8")
        subprocess.run(["rustc", "--crate-type", "cdylib", "-C", "opt-level=3", str(source), "-o", str(path)], check=True, capture_output=True)
        dll = ctypes.CDLL(str(path)); handles.callback(_ctypes.FreeLibrary, dll._handle)
        pointer = ctypes.POINTER(ctypes.c_uint64)
        dll.boundary.argtypes = [pointer, pointer, ctypes.c_size_t, ctypes.c_size_t, pointer]
        dll.boundary.restype = None

        def rust_boundary(
            edges: np.ndarray, owners: np.ndarray, components: np.ndarray
        ) -> tuple[int, ...]:
            edge_data = np.ascontiguousarray(edges, dtype=np.uint64)
            group_data = np.ascontiguousarray(np.searchsorted(components, owners), dtype=np.uint64)
            result = np.empty(len(components), dtype=np.uint64)
            dll.boundary(edge_data.ctypes.data_as(pointer), group_data.ctypes.data_as(pointer), len(edges), len(result), result.ctypes.data_as(pointer))
            return tuple(sorted(map(int, result)))

        namespace = dict(vars(mesh_components), rust_boundary=rust_boundary)
        exec(compile(code.replace(marker, inject + marker), mesh_components.__file__, "exec"), namespace)
        candidate = namespace["component_boundary_signature"]
        rng = np.random.default_rng(42)
        report: dict[str, object] = {}
        for count in (100, 1000, 5000, 20_000):
            base = np.arange(count, dtype=np.int64)[:, None] * 4
            faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
            labels = np.tile(np.arange(count, dtype=np.int64) * 7 + 3, 2)
            order = rng.permutation(len(faces))
            report[str(count)] = run_case(original, candidate, faces[order], labels[order])
        u64_count = 2500
        base_u64 = (
            np.arange(u64_count, dtype=np.uint64)[:, None] * 4 + np.uint64(2**63)
        )
        faces_u64 = np.column_stack(
            (
                np.zeros(u64_count, dtype=np.uint64),
                base_u64[:, 0] + 1,
                base_u64[:, 0] + 2,
            )
        )
        faces_u64 = np.vstack(
            (
                faces_u64,
                np.column_stack(
                    (
                        np.zeros(u64_count, dtype=np.uint64),
                        base_u64[:, 0] + 2,
                        base_u64[:, 0] + 3,
                    )
                ),
            )
        )
        labels_u64 = np.tile(
            np.arange(u64_count, dtype=np.uint64) + np.uint64(2**63), 2
        )
        report["shared_vertex_u64"] = run_case(
            original, candidate, faces_u64, labels_u64
        )
        print(json.dumps({"cases": report, "limitations": "Temporary trusted-input prototype; no production ABI or GPU."}, indent=2))


def run_case(
    original: BoundarySignature,
    candidate: BoundarySignature,
    faces: np.ndarray,
    labels: np.ndarray,
) -> dict[str, object]:
    expected = original(faces, labels)
    samples: dict[str, list[float]] = {"baseline": [], "rust": []}
    for iteration in range(5):
        order = (("baseline", original), ("rust", candidate))
        for mode, fn in (order if iteration % 2 == 0 else reversed(order)):
            started = time.perf_counter(); result = fn(faces, labels); samples[mode].append((time.perf_counter() - started) * 1000)
            if result != expected:
                raise RuntimeError("Boundary signature differs")
    return {"faces": len(faces), "components": len(expected), "samples_ms": samples,
            "median_ms": {key: statistics.median(values) for key, values in samples.items()}, "exact_parity": True}


if __name__ == "__main__":
    main()
