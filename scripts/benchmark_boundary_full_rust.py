"""Screen full triangle-to-boundary computation against the existing native path."""

from __future__ import annotations

import _ctypes
import argparse
import ctypes
import inspect
import json
import statistics
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np

from scan2cad_recovery import mesh_components, rust_geometry

RUST = r"""
use std::collections::HashMap;
fn root(parent: &mut [usize], mut i: usize) -> usize {
    while parent[i] != i { parent[i] = parent[parent[i]]; i = parent[i]; }
    i
}
#[no_mangle]
pub unsafe extern "C" fn full(faces: *const u64, owners: *const u64, n: usize, count: usize, output: *mut u64) -> i32 {
    let faces = unsafe { std::slice::from_raw_parts(faces, n * 3) };
    let owners = unsafe { std::slice::from_raw_parts(owners, n) };
    let mut edges = HashMap::<(u64,u64),(u64,usize)>::new();
    for i in 0..n {
        for (a,b) in [(0,1),(1,2),(2,0)] {
            let x = faces[i*3+a]; let y = faces[i*3+b];
            let entry = edges.entry((x.min(y), x.max(y))).or_insert((owners[i],0));
            if entry.0 != owners[i] { return 1; }
            entry.1 += 1;
        }
    }
    let mut ids = HashMap::<(u64,u64),usize>::new(); let mut parent = Vec::<usize>::new();
    for ((a,b),(owner,occurrences)) in edges {
        if occurrences != 1 { continue; }
        let x=*ids.entry((owner,a)).or_insert_with(|| {let k=parent.len();parent.push(k);k});
        let y=*ids.entry((owner,b)).or_insert_with(|| {let k=parent.len();parent.push(k);k});
        let rx=root(&mut parent,x);let ry=root(&mut parent,y);if rx!=ry {parent[ry]=rx;}
    }
    let output=unsafe { std::slice::from_raw_parts_mut(output,count) };output.fill(0);
    for ((owner,_),index) in ids { if root(&mut parent,index)==index {output[owner as usize]+=1;} }
    0
}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dll", type=Path, required=True)
    baseline_path = parser.parse_args().baseline_dll.resolve()
    code = inspect.getsource(mesh_components.component_boundary_signature)
    marker = "    edges = np.concatenate(\n"
    inject = """    if len(triangles) >= 4096:
        unique, owners = np.unique(labels, return_inverse=True)
        if len(unique) > 64:
            return full_rust(triangles, owners, len(unique))
"""
    if code.count(marker) != 1:
        raise RuntimeError("Unexpected source")
    rng = np.random.default_rng(42)
    fixtures = {}
    for count in (100, 1000, 5000, 20_000):
        base = np.arange(count, dtype=np.int64)[:, None] * 4
        faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
        labels = np.tile(np.arange(count, dtype=np.int64) * 7 + 3, 2)
        permutation = rng.permutation(len(faces)); fixtures[str(count)] = (faces[permutation], labels[permutation])
    count = 2500; base_u64 = np.arange(count, dtype=np.uint64) * 4 + np.uint64(2**63); zeros = np.zeros(count, dtype=np.uint64)
    faces = np.vstack((np.column_stack((zeros, base_u64 + 1, base_u64 + 2)), np.column_stack((zeros, base_u64 + 2, base_u64 + 3))))
    fixtures["shared_vertex_u64"] = (faces, np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2))
    report = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-boundary-full-") as temp, ExitStack() as handles:
        source, path = Path(temp) / "full.rs", Path(temp) / "full.dll"; source.write_text(RUST, encoding="utf-8")
        subprocess.run(["rustc", "--crate-type", "cdylib", "-C", "opt-level=3", str(source), "-o", str(path)], check=True, capture_output=True)
        lib = ctypes.CDLL(str(path)); handles.callback(_ctypes.FreeLibrary, lib._handle)
        lib.full.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p]; lib.full.restype = ctypes.c_int
        old_get, old_loaded = rust_geometry._get_rust_lib, rust_geometry.rust_library_loaded
        native_lib = ctypes.CDLL(str(baseline_path)); handles.callback(_ctypes.FreeLibrary, native_lib._handle)
        native_lib.s2c_rust_boundary_components.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        native_lib.s2c_rust_boundary_components.restype = ctypes.c_int
        handles.callback(setattr, rust_geometry, "_get_rust_lib", old_get); handles.callback(setattr, rust_geometry, "rust_library_loaded", old_loaded)
        rust_geometry._get_rust_lib = lambda: native_lib; rust_geometry.rust_library_loaded = lambda: True
        def full_rust(
            faces: np.ndarray, owners: np.ndarray, count: int
        ) -> tuple[int, ...]:
            f = np.ascontiguousarray(faces, dtype=np.uint64); c = np.ascontiguousarray(owners, dtype=np.uint64)
            output = np.empty(count, dtype=np.uint64)
            status = lib.full(f.ctypes.data, c.ctypes.data, len(f), count, output.ctypes.data)
            if status == 1: raise ValueError("INVALID_COMPONENT_BOUNDARY_SIGNATURE")
            if status != 0: raise RuntimeError("Rust prototype failed")
            return tuple(sorted(map(int, output)))
        namespace = dict(vars(mesh_components), full_rust=full_rust)
        exec(compile(code.replace(marker, inject + marker), mesh_components.__file__, "exec"), namespace)
        candidate = namespace["component_boundary_signature"]
        for name, (faces, labels) in fixtures.items():
            expected = mesh_components.component_boundary_signature(faces, labels); samples: dict[str, list[float]] = {"baseline": [], "rust": []}
            for iteration in range(5):
                functions = (("baseline", mesh_components.component_boundary_signature), ("rust", candidate))
                for mode, fn in (functions if iteration % 2 == 0 else reversed(functions)):
                    started = time.perf_counter(); result = fn(faces, labels); samples[mode].append((time.perf_counter() - started) * 1000)
                    if result != expected: raise RuntimeError(f"Boundary parity failed: {name}")
            report[name] = {"faces": len(faces), "components": len(expected), "samples_ms": samples,
                            "median_ms": {key: statistics.median(values) for key, values in samples.items()}, "exact_parity": True}
        faces, labels = fixtures["5000"]; bad_faces = faces.copy(); bad_labels = labels.copy(); bad_faces[1] = bad_faces[0]; bad_labels[1] = bad_labels[0] + 1
        for fn in (mesh_components.component_boundary_signature, candidate):
            try: fn(bad_faces, bad_labels)
            except ValueError as exc:
                if str(exc) != "INVALID_COMPONENT_BOUNDARY_SIGNATURE": raise
            else: raise RuntimeError("Cross-component shared edge accepted")
    print(json.dumps({"cases": report, "cross_component_edge_rejected": True,
                      "limitations": "Temporary trusted-input prototype; no production ABI or GPU."}, indent=2))


if __name__ == "__main__":
    main()
