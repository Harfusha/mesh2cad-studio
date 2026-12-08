"""Compare complete feature extraction with candidate Rust dispatch and fallback."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
import trimesh

from scan2cad_recovery import feature_extractor, rust_geometry
from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor


def scalar_classify(
    groups: NDArray[np.int64],
    normals: NDArray[np.float64],
    valid_faces: NDArray[np.bool_],
    threshold: float,
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    crease: list[tuple[int, int]] = []
    boundary: list[tuple[int, int]] = []
    for i0, i1, f0, f1, count in groups.tolist():
        if count == 1:
            boundary.append((i0, i1))
        elif count == 2 and valid_faces[f0] and valid_faces[f1]:
            if float(np.dot(normals[f0], normals[f1])) < threshold:
                crease.append((i0, i1))
    return crease, boundary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dll", required=True, type=Path)
    parser.add_argument("--faces", type=int, default=0)
    parser.add_argument("--fixture", choices=["bunny", "fandisk"], default="bunny")
    parser.add_argument("--threshold", type=float, default=35.0)
    parser.add_argument("--compare-classification", action="store_true")
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    lib = ctypes.CDLL(str(dll))
    ptr = ctypes.POINTER(ctypes.c_int64)
    lib.s2c_rust_feature_edge_groups.argtypes = [ptr, ctypes.c_size_t, ptr, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    lib.s2c_rust_feature_edge_groups.restype = ctypes.c_int
    path = Path("fixtures/real_scans") / f"{args.fixture}.ply"
    mesh = trimesh.load(path, process=True)
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError(f"expected triangle mesh, got {type(mesh).__name__}")
    if args.faces < 0 or args.faces > len(mesh.faces):
        parser.error("faces must be zero or no greater than the fixture face count")
    faces = np.asarray(mesh.faces if not args.faces else mesh.faces[:args.faces], dtype=np.int64)
    if not 4096 <= len(faces) <= 250_000:
        parser.error("face count must activate native dispatch")
    extractor = FeatureEdgeExtractor(args.threshold)
    old_get = rust_geometry._get_rust_lib
    old_classifier = feature_extractor._classify_native_edge_groups
    names = ("scalar", "batch") if args.compare_classification else ("fallback", "rust")
    times: dict[str, list[float]] = {name: [] for name in names}
    native = getattr(lib, "s2c_rust_feature_edge_groups")
    calls = []

    def observe(*args: Any) -> int:
        status = int(native(*args))
        calls.append(status)
        return status

    setattr(lib, "s2c_rust_feature_edge_groups", observe)
    expected: str | None = None
    try:
        for i in range(7):
            for name in (names if i % 2 == 0 else names[::-1]):
                def get_library() -> ctypes.CDLL | None:
                    return None if name == "fallback" else lib

                setattr(rust_geometry, "_get_rust_lib", get_library)
                feature_extractor._classify_native_edge_groups = scalar_classify if name == "scalar" else old_classifier
                calls.clear()
                start = time.perf_counter()
                result = extractor.extract_features(mesh.vertices, faces)
                times[name].append((time.perf_counter() - start) * 1000)
                assert calls == ([0] if name != "fallback" else [])
                encoded = json.dumps(result, sort_keys=True, separators=(",", ":"))
                if expected is not None:
                    assert encoded == expected
                expected = encoded
    finally:
        rust_geometry._get_rust_lib = old_get
        feature_extractor._classify_native_edge_groups = old_classifier
    print(json.dumps({"fixture": str(path), "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(), "faces": len(faces),
                      "threshold_deg": args.threshold, "exact_parity": True, "samples_ms": times,
                      "median_ms": {name: statistics.median(values) for name, values in times.items()}}, indent=2))


if __name__ == "__main__":
    main()
