"""Compare full detector with a specific Rust DLL and its Python fallback."""

from __future__ import annotations

import _ctypes
import argparse
import ctypes
import hashlib
import json
import statistics
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.reconstruction import geometric_evidence

if TYPE_CHECKING:
    from tests.test_general_primitive_evidence import _extruded_rounded_profile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    path = parser.parse_args().dll.resolve()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "tests"))
    from test_general_primitive_evidence import _extruded_rounded_profile  # type: ignore[import-not-found]

    bunny = cast(
        trimesh.Trimesh,
        trimesh.load(root / "fixtures/real_scans/bunny.ply", process=True),
    )
    rounded = _extruded_rounded_profile(groove=False)
    many = cast(
        trimesh.Trimesh,
        trimesh.util.concatenate(
            [rounded.copy().apply_translation((i * 100, 0, 0)) for i in range(110)]
        ),
    )
    sphere = trimesh.creation.icosphere(subdivisions=4, radius=20)
    box = trimesh.creation.box(extents=(20, 40, 6)).subdivide().subdivide()
    report: dict[str, Any] = {}
    with ExitStack() as handles:
        lib = ctypes.CDLL(str(path))
        handles.callback(_ctypes.FreeLibrary, lib._handle)
        native = lib.s2c_rust_weighted_face_pairs
        native.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                           ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        native.restype = ctypes.c_int
        old_get = rust_geometry._get_rust_lib
        old_loaded = getattr(geometric_evidence, "rust_library_loaded")
        old_batch = getattr(geometric_evidence, "weighted_face_pairs_rust")
        handles.callback(setattr, rust_geometry, "_get_rust_lib", old_get)
        handles.callback(setattr, geometric_evidence, "rust_library_loaded", old_loaded)
        handles.callback(setattr, geometric_evidence, "weighted_face_pairs_rust", old_batch)
        setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        calls: list[int | None] = []

        def observed(values: np.ndarray, weights: np.ndarray) -> Any:
            result = old_batch(values, weights)
            calls.append(None if result is None else len(result))
            return result

        setattr(geometric_evidence, "weighted_face_pairs_rust", observed)
        for name, mesh in (("bunny", bunny), ("many_parts", many), ("sphere", sphere), ("box", box)):
            args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.area_faces),
                    np.asarray(mesh.face_adjacency), np.asarray(mesh.face_normals), 1.0, 0.1)
            samples: dict[str, list[float]] = {"fallback": [], "rust": []}
            native_groups: list[int | None] = []
            reference: str | None = None
            for iteration in range(7):
                order = ("fallback", "rust") if iteration % 2 == 0 else ("rust", "fallback")
                for mode in order:
                    setattr(
                        geometric_evidence,
                        "rust_library_loaded",
                        lambda: mode == "rust",
                    )
                    before = len(calls)
                    started = time.perf_counter(); result = geometric_evidence._detect_mesh_transition_evidence(*args)
                    samples[mode].append((time.perf_counter() - started) * 1000)
                    native_groups.extend(calls[before:])
                    encoded = json.dumps(result, sort_keys=True, default=lambda obj: obj.tolist())
                    if reference is None:
                        reference = encoded
                    if encoded != reference:
                        raise RuntimeError(f"Detector parity failed: {name}")
            report[name] = {"faces": len(mesh.faces), "samples_ms": samples,
                            "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                            "native_groups": native_groups, "fillets": len(result[0]), "grooves": len(result[1]),
                            "exact_json_parity": True}
    print(json.dumps({"dll_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "cases": report}, indent=2))


if __name__ == "__main__":
    main()
