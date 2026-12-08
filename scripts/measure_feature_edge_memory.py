"""Measure Windows process working set for one feature extraction."""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor


class Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
        )
    ]


def memory() -> dict[str, int]:
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = ctypes.c_void_p
    get_info = ctypes.windll.psapi.GetProcessMemoryInfo
    get_info.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    get_info.restype = ctypes.c_int
    if not get_info(current(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return {"working_set": counters.WorkingSetSize, "peak_working_set": counters.PeakWorkingSetSize}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--mode", choices=("rust", "fallback"), required=True)
    args = parser.parse_args()
    lib = ctypes.CDLL(str(args.dll.resolve(strict=True)))
    ptr = ctypes.POINTER(ctypes.c_int64)
    lib.s2c_rust_feature_edge_groups.argtypes = [ptr, ctypes.c_size_t, ptr, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    lib.s2c_rust_feature_edge_groups.restype = ctypes.c_int
    get_rust_lib: Callable[[], ctypes.CDLL | None]
    get_rust_lib = lambda: lib if args.mode == "rust" else None
    setattr(rust_geometry, "_get_rust_lib", get_rust_lib)
    mesh = cast(trimesh.Trimesh, trimesh.load("fixtures/real_scans/bunny.ply", process=True))
    gc.collect()
    before = memory()
    samples: list[int] = []
    stop = threading.Event()
    ready = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            samples.append(memory()["working_set"])
            ready.set()
            stop.wait(0.001)

    thread = threading.Thread(target=sample)
    thread.start()
    ready.wait()
    try:
        result = FeatureEdgeExtractor().extract_features(mesh.vertices, mesh.faces)
    finally:
        stop.set()
        thread.join()
    after = memory()
    print(json.dumps({"mode": args.mode, "faces": len(mesh.faces), "edges": result["total_edges"],
                      "before": before, "after": after, "samples": len(samples),
                      "sampled_peak_working_set": max(samples),
                      "sampled_peak_increment": max(samples) - before["working_set"]}, indent=2))


if __name__ == "__main__":
    main()
