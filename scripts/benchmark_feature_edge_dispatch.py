"""Compare complete feature extraction with candidate Rust dispatch and fallback."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery import feature_extractor, rust_geometry
from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor


def scalar_classify(groups, normals, valid_faces, threshold):
    crease, boundary = [], []
    for i0, i1, f0, f1, count in groups.tolist():
        if count == 1:
            boundary.append((i0, i1))
        elif count == 2 and valid_faces[f0] and valid_faces[f1]:
            if float(np.dot(normals[f0], normals[f1])) < threshold:
                crease.append((i0, i1))
    return crease, boundary


def main():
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
    if args.faces < 0 or args.faces > len(mesh.faces):
        parser.error("faces must be zero or no greater than the fixture face count")
    faces = mesh.faces if not args.faces else mesh.faces[:args.faces]
    if not 4096 <= len(faces) <= 250_000:
        parser.error("face count must activate native dispatch")
    extractor = FeatureEdgeExtractor(args.threshold)
    old_get = rust_geometry._get_rust_lib
    old_classifier = feature_extractor._classify_native_edge_groups
    names = ("scalar", "batch") if args.compare_classification else ("fallback", "rust")
    times = {name: [] for name in names}
    native = lib.s2c_rust_feature_edge_groups
    calls = []

    def observe(*args):
        status = native(*args)
        calls.append(status)
        return status

    lib.s2c_rust_feature_edge_groups = observe
    expected = None
    try:
        for i in range(7):
            for name in (names if i % 2 == 0 else names[::-1]):
                rust_geometry._get_rust_lib = (lambda: lib) if name != "fallback" else (lambda: None)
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
