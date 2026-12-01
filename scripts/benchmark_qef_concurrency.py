"""Compare serial and production QEF grid queries under concurrent load."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import scipy.spatial
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends as backends


def affinity_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.GetProcessAffinityMask.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel.GetProcessAffinityMask.restype = ctypes.c_int
    kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    kernel.SetProcessAffinityMask.restype = ctypes.c_int
    process = kernel.GetCurrentProcess()
    current, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.GetProcessAffinityMask(
        process, ctypes.byref(current), ctypes.byref(system)
    ):
        raise ctypes.WinError(ctypes.get_last_error())

    def apply(mask):
        if not kernel.SetProcessAffinityMask(process, mask):
            raise ctypes.WinError(ctypes.get_last_error())

    return current.value, apply


def main():
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-native-source-20261201/release/scan2cad_geometry_core.dll"
    digest = hashlib.sha256(dll.read_bytes()).hexdigest()
    assert digest == "043d6baa415ccc315bd3e1f5480b52b5a485db14cc5228c830c02250f9288c5f"
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    fixture = root / "fixtures/real_scans/fandisk.ply"
    mesh = trimesh.load(fixture, file_type="ply", force="mesh", process=True)
    points, normals = np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals)
    native_names = (
        "qef_edge_cell_groups_rust",
        "qef_cell_grouped_rust",
        "qef_dual_contouring_faces_rust",
    )
    originals = {name: getattr(backends, name) for name in native_names}
    calls = dict.fromkeys(native_names, 0)
    for name in native_names:

        def observe(*args, _name=name, **kwargs):
            value = originals[_name](*args, **kwargs)
            assert value is not None
            calls[_name] += 1
            return value

        setattr(backends, name, observe)
    tree = scipy.spatial.KDTree
    original_mask, set_mask = affinity_api()
    selected = [
        1 << i for i in range(original_mask.bit_length()) if original_mask & (1 << i)
    ]
    assert len(selected) >= 2
    cases = {}
    reference = None
    try:
        for label, mask in (
            ("available_cpus", original_mask),
            ("two_cpu_affinity", selected[0] | selected[1]),
        ):
            set_mask(mask)
            for concurrency in (1, 2, 4):
                samples = {
                    "serial_grid": [],
                    "two_grid_workers": [],
                    "production_policy": [],
                }
                for run in range(4):
                    modes = list(samples)
                    modes = modes[run % len(modes) :] + modes[: run % len(modes)]
                    for mode in modes:

                        class SelectedTree(tree):
                            def query(self, x, *args, **kwargs):
                                if len(x) == 32**3 and mode != "production_policy":
                                    kwargs["workers"] = (
                                        1 if mode == "serial_grid" else 2
                                    )
                                return super().query(x, *args, **kwargs)

                        scipy.spatial.KDTree = SelectedTree
                        start = time.perf_counter()
                        with ThreadPoolExecutor(max_workers=concurrency) as pool:
                            futures = [
                                pool.submit(
                                    backends.run_qef_dual_contouring,
                                    points,
                                    normals,
                                    32,
                                )
                                for _ in range(concurrency)
                            ]
                            meshes = [future.result() for future in futures]
                        elapsed = (time.perf_counter() - start) * 1000
                        for item in meshes:
                            if reference is None:
                                reference = (
                                    np.asarray(item.vertices).copy(),
                                    np.asarray(item.faces).copy(),
                                )
                            else:
                                np.testing.assert_array_equal(
                                    item.vertices, reference[0]
                                )
                                np.testing.assert_array_equal(item.faces, reference[1])
                        if run:
                            samples[mode].append(elapsed)
                cases[f"{label}_{concurrency}"] = {
                    "affinity_cpu_count": mask.bit_count(),
                    "concurrent_calls": concurrency,
                    "median_batch_ms": {
                        key: statistics.median(v) for key, v in samples.items()
                    },
                    "batch_samples_ms": samples,
                }
    finally:
        set_mask(original_mask)
        scipy.spatial.KDTree = tree
        for name, original in originals.items():
            setattr(backends, name, original)
    assert all(value == 168 for value in calls.values())
    report = {
        "logical_cpu_count": os.cpu_count(),
        "initial_affinity_cpu_count": original_mask.bit_count(),
        "dll_sha256": digest,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "surface_backends_sha256": hashlib.sha256(
            Path(backends.__file__).read_bytes()
        ).hexdigest(),
        "resolution": 32,
        "native_calls": calls,
        "cases": cases,
        "limits": "Synthetic thread concurrency of one fixture on one Windows host; affinity applies only to this benchmark process; not app request scheduling or GPU/VR.",
    }
    (
        root / "docs/superpowers/evidence/qef-concurrency-three-modes-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
