"""Measure paired local HTTP STL uploads with Rust and NumPy validation."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import platform
import shutil
import statistics
import struct
import tempfile
import time
from pathlib import Path
from contextlib import contextmanager

from fastapi.testclient import TestClient

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.api import create_app
from scan2cad_recovery.pointcloud_octree import PointCloudOctreeBuilder
from scan2cad_recovery.routes import scans
from scan2cad_recovery.store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    dll = args.dll.resolve(strict=True)
    lib = ctypes.CDLL(str(dll))
    native = lib.s2c_rust_stl_areas
    native.argtypes = [
        ctypes.POINTER(ctypes.c_ubyte),
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_size_t,
    ]
    native.restype = ctypes.c_int
    root = Path(__file__).resolve().parents[1]
    raw = (root / "fixtures/real_scans/featuretype.stl").read_bytes()
    body = raw[84:]
    original_count = struct.unpack("<I", raw[80:84])[0]
    count = 100_000
    payload = (
        raw[:80]
        + struct.pack("<I", count)
        + body * (count // original_count)
        + body[: 50 * (count % original_count)]
    )
    saved_load, saved_get = scans.load_scan, rust_geometry._get_rust_lib
    saved_calculate = rust_geometry.binary_stl_areas_rust
    point_hashes, statuses = [], []
    stage_times = {}
    hooks = [
        (scans, "scan_intake_metadata"),
        (PointCloudOctreeBuilder, "build"),
        (Store, "publish"),
        (os, "fsync"),
        (os, "link"),
        (shutil, "copytree"),
    ]
    originals = [(owner, name, getattr(owner, name)) for owner, name in hooks]
    saved_transaction = Store.transaction

    @contextmanager
    def observe_transaction(*args, **kwargs):
        start = time.perf_counter()
        try:
            with saved_transaction(*args, **kwargs) as connection:
                yield connection
        finally:
            stage_times["transaction"] = (time.perf_counter() - start) * 1000

    def timed(name, fn):
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                stage_times[name] = (
                    stage_times.get(name, 0.0) + (time.perf_counter() - start) * 1000
                )

        return wrapper

    def observe_load(*args, **kwargs):
        result = timed("load_scan", saved_load)(*args, **kwargs)
        point_hashes.append(hashlib.sha256(result.tobytes()).hexdigest())
        return result

    def observe_native(*args, **kwargs):
        status = saved_calculate(*args, **kwargs)
        statuses.append(status)
        return status

    scans.load_scan = observe_load
    rust_geometry.binary_stl_areas_rust = observe_native
    for owner, name, original in originals:
        setattr(owner, name, timed(name, original))
    Store.transaction = observe_transaction
    samples = [[], []]
    stages = [[], []]
    reference = None
    try:
        with tempfile.TemporaryDirectory(prefix="stl-http-benchmark-") as temp:
            app = create_app(Path(temp) / "workspace", token="T" * 48)
            with TestClient(
                app,
                base_url="http://127.0.0.1",
                headers={"Authorization": "Bearer " + "T" * 48},
            ) as client:
                for iteration in range(args.repeats + 1):
                    for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                        rust_geometry._get_rust_lib = (
                            (lambda: None) if index == 0 else (lambda: lib)
                        )
                        project = client.post(
                            "/api/v1/projects",
                            json={"name": f"STL bench {iteration}-{index}"},
                        )
                        project.raise_for_status()
                        stage_times.clear()
                        start = time.perf_counter()
                        response = client.post(
                            f"/api/v1/projects/{project.json()['id']}/upload?expected_revision=0&filename=scan.stl",
                            content=payload,
                            headers={"Content-Type": "application/octet-stream"},
                        )
                        elapsed = time.perf_counter() - start
                        response.raise_for_status()
                        result = response.json()
                        evidence = (
                            point_hashes[-1],
                            result["sha256"],
                            result["point_count"],
                            result["intake_metadata"],
                        )
                        if reference is None:
                            reference = evidence
                        if evidence != reference or statuses[-1] != (
                            None if index == 0 else 0
                        ):
                            raise AssertionError(
                                "Upload result or native dispatch differs"
                            )
                        if iteration:
                            samples[index].append(elapsed * 1000)
                            stages[index].append(stage_times.copy())
    finally:
        scans.load_scan = saved_load
        rust_geometry._get_rust_lib = saved_get
        rust_geometry.binary_stl_areas_rust = saved_calculate
        for owner, name, original in originals:
            setattr(owner, name, original)
        Store.transaction = saved_transaction
    baseline, candidate = map(statistics.median, samples)
    report = {
        "platform": platform.platform(),
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "triangles": count,
        "repeats": args.repeats,
        "numpy_ms": samples[0],
        "rust_ms": samples[1],
        "numpy_stages_ms": stages[0],
        "rust_stages_ms": stages[1],
        "median_speedup": baseline / candidate,
        "point_sha256": reference[0],
        "source_sha256": reference[1],
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
