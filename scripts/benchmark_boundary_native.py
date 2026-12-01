"""Benchmark the complete boundary signature using a selected native DLL."""

from __future__ import annotations

import _ctypes
import argparse
import ctypes
import hashlib
import json
import statistics
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np

from scan2cad_recovery import mesh_components, rust_geometry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--mode", choices=("boundary", "euler", "full"), default="boundary")
    args = parser.parse_args()
    path = args.dll.resolve()
    rng = np.random.default_rng(42)
    fixtures = {}
    for count in (100, 1000, 5000, 20_000):
        base = np.arange(count, dtype=np.int64)[:, None] * 4
        faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
        labels = np.tile(np.arange(count, dtype=np.int64) * 7 + 3, 2)
        order = rng.permutation(len(faces))
        fixtures[str(count)] = (faces[order], labels[order])
    count = 2500
    base = np.arange(count, dtype=np.uint64) * 4 + np.uint64(2**63)
    zeros = np.zeros(count, dtype=np.uint64)
    faces = np.vstack((np.column_stack((zeros, base + 1, base + 2)),
                       np.column_stack((zeros, base + 2, base + 3))))
    if args.mode == "euler":
        faces[::13, 1] = faces[::13, 0]
    fixtures["shared_vertex_u64"] = (faces, np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2))
    faces = np.arange(60_000, dtype=np.int64).reshape(-1, 3)
    fixtures["one_component"] = (faces, np.zeros(len(faces), dtype=np.int64))
    report = {}
    with ExitStack() as handles:
        lib = ctypes.CDLL(str(path)); handles.callback(_ctypes.FreeLibrary, lib._handle)
        native = {"boundary": lib.s2c_rust_boundary_components, "euler": lib.s2c_rust_component_euler,
                  "full": lib.s2c_rust_full_boundary}[args.mode]
        native.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                           ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        native.restype = ctypes.c_int
        if args.mode == "full":
            lib.s2c_rust_boundary_components.argtypes = native.argtypes
            lib.s2c_rust_boundary_components.restype = ctypes.c_int
        batch_name = {"boundary": "boundary_components_rust", "euler": "component_euler_rust", "full": "full_boundary_rust"}[args.mode]
        signature = mesh_components.component_euler_signature if args.mode == "euler" else mesh_components.component_boundary_signature
        old_get, old_loaded, old_batch = rust_geometry._get_rust_lib, rust_geometry.rust_library_loaded, getattr(rust_geometry, batch_name)
        handles.callback(setattr, rust_geometry, "_get_rust_lib", old_get)
        handles.callback(setattr, rust_geometry, "rust_library_loaded", old_loaded)
        handles.callback(setattr, rust_geometry, batch_name, old_batch)
        rust_geometry._get_rust_lib = lambda: lib
        calls = []
        def observe(edges, owners, count):
            result = old_batch(edges, owners, count)
            calls.append(None if result is None else len(edges))
            return result
        setattr(rust_geometry, batch_name, observe)
        for name, (faces, labels) in fixtures.items():
            samples = {"fallback": [], "rust": []}
            native_edges = []
            expected = None
            for iteration in range(5):
                order = ("fallback", "rust") if iteration % 2 == 0 else ("rust", "fallback")
                for mode in order:
                    rust_geometry.rust_library_loaded = lambda: args.mode == "full" or mode == "rust"
                    if args.mode == "full":
                        setattr(rust_geometry, batch_name, observe if mode == "rust" else lambda *_: None)
                    before = len(calls)
                    started = time.perf_counter(); result = signature(faces, labels)
                    samples[mode].append((time.perf_counter() - started) * 1000)
                    native_edges.extend(calls[before:])
                    if expected is None:
                        expected = result
                    if result != expected:
                        raise RuntimeError(f"Boundary parity failed: {name}")
            report[name] = {"faces": len(faces), "components": len(expected), "native_items": native_edges,
                            "samples_ms": samples, "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                            "exact_parity": True}
    print(json.dumps({"mode": args.mode, "dll_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "cases": report}, indent=2))


if __name__ == "__main__":
    main()
