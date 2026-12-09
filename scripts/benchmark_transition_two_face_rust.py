"""Screen an isolated Rust prototype for two-face weighted averages."""

from __future__ import annotations

import ctypes
import _ctypes
import inspect
import json
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import trimesh

from scan2cad_recovery.mesh_components import connected_face_components
from scan2cad_recovery.reconstruction import geometric_evidence
from scan2cad_recovery.reconstruction.geometric_evidence import _weighted_transition_average

RUST = r"""
#[no_mangle]
pub unsafe extern "C" fn weighted_pairs(values: *const f64, weights: *const f64, n: usize, output: *mut f64) {
    let values = unsafe { std::slice::from_raw_parts(values, n * 18) };
    let weights = unsafe { std::slice::from_raw_parts(weights, n * 2) };
    let output = unsafe { std::slice::from_raw_parts_mut(output, n * 9) };
    for i in 0..n {
        let w0 = weights[i * 2]; let w1 = weights[i * 2 + 1]; let total = w0 + w1;
        for channel in 0..3 {
            for axis in 0..3 {
                let offset = i * 18 + channel * 6 + axis;
                output[i * 9 + channel * 3 + axis] = ((0.0 + values[offset] * w0) + values[offset + 3] * w1) / total;
            }
        }
    }
}
"""


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    loaded_mesh = trimesh.load(root / "fixtures/real_scans/bunny.ply", process=True)
    if not isinstance(loaded_mesh, trimesh.Trimesh):
        raise TypeError("Expected the bunny fixture to load as one triangle mesh")
    mesh = loaded_mesh
    adjacency = mesh.face_adjacency
    normals = np.asarray(mesh.face_normals)
    angles = np.degrees(np.arccos(np.clip(np.abs(np.einsum("ij,ij->i", normals[adjacency[:, 0]], normals[adjacency[:, 1]])), -1, 1)))
    _, labels = connected_face_components(len(mesh.faces), adjacency[angles <= 0.1])
    order = np.argsort(labels, kind="stable")
    sorted_labels = labels[order]
    starts = np.concatenate(([0], np.flatnonzero(sorted_labels[1:] != sorted_labels[:-1]) + 1, [len(order)]))
    pair_starts = starts[:-1][np.diff(starts) == 2]
    pairs = order[pair_starts[:, None] + np.array([0, 1])]
    dominant = np.argmax(np.abs(normals), axis=1)
    canonical = normals * np.where(normals[np.arange(len(normals)), dominant] < 0, -1.0, 1.0)[:, None]
    centroids = np.asarray(mesh.vertices)[mesh.faces].mean(axis=1)
    weights = np.asarray(mesh.area_faces)

    with tempfile.TemporaryDirectory(prefix="scan2cad-rust-pairs-") as temp, ExitStack() as handles:
        source, library = Path(temp) / "weighted.rs", Path(temp) / "weighted.dll"
        source.write_text(RUST, encoding="utf-8")
        subprocess.run(["rustc", "--crate-type", "cdylib", "-C", "opt-level=3", str(source), "-o", str(library)], check=True, capture_output=True)
        dll = ctypes.CDLL(str(library))
        handles.callback(_ctypes.FreeLibrary, dll._handle)
        pointer = ctypes.POINTER(ctypes.c_double)
        dll.weighted_pairs.argtypes = [pointer, pointer, ctypes.c_size_t, pointer]
        dll.weighted_pairs.restype = None

        rng = np.random.default_rng(42)
        random_values = np.ascontiguousarray(rng.normal(size=(1000, 3, 2, 3)) * 1e100)
        random_values[0, :, :, 0] = [[-0.0, 0.0]] * 3
        random_values[1, :, :, 0] = [[-0.0, -0.0]] * 3
        random_weights = np.ascontiguousarray(rng.random((1000, 2)) * 1e-100)
        random_output = np.empty((1000, 3, 3), dtype=np.float64)
        dll.weighted_pairs(random_values.ctypes.data_as(pointer), random_weights.ctypes.data_as(pointer), 1000, random_output.ctypes.data_as(pointer))
        for i in range(1000):
            for channel in range(3):
                reference = _weighted_transition_average(random_values[i, channel], random_weights[i])
                if not np.array_equal(reference.view(np.uint64), random_output[i, channel].view(np.uint64)):
                    raise RuntimeError("Random weighted average parity failed")

        def baseline() -> npt.NDArray[np.float64]:
            result = np.empty((len(pairs), 3, 3), dtype=np.float64)
            for i, index in enumerate(pairs):
                w = weights[index]
                for channel, values in enumerate((canonical, centroids, normals)):
                    result[i, channel] = _weighted_transition_average(values[index], w)
            return result

        def candidate() -> npt.NDArray[np.float64]:
            values = np.ascontiguousarray(np.stack((canonical[pairs], centroids[pairs], normals[pairs]), axis=1))
            w = np.ascontiguousarray(weights[pairs])
            result = np.empty((len(pairs), 3, 3), dtype=np.float64)
            dll.weighted_pairs(values.ctypes.data_as(pointer), w.ctypes.data_as(pointer), len(pairs), result.ctypes.data_as(pointer))
            return result

        samples: dict[str, list[float]] = {"baseline": [], "rust": []}
        expected = baseline()
        for iteration in range(7):
            runs: tuple[tuple[str, Callable[[], npt.NDArray[np.float64]]], ...] = (
                ("baseline", baseline), ("rust", candidate)
            )
            for label, fn in (runs if iteration % 2 == 0 else reversed(runs)):
                started = time.perf_counter(); result = fn(); samples[label].append((time.perf_counter() - started) * 1000)
                if not np.array_equal(expected.view(np.uint64), result.view(np.uint64)):
                    raise RuntimeError("Bitwise parity failed")
        def prepare(
            face_order: npt.NDArray[Any],
            starts: npt.NDArray[Any],
            areas: npt.NDArray[Any],
            canonical_normals: npt.NDArray[Any],
            centers: npt.NDArray[Any],
            source_normals: npt.NDArray[Any],
            orientation_sign: float,
        ) -> dict[int, npt.NDArray[np.float64]]:
            if any(array.dtype != np.float64 for array in (areas, canonical_normals, centers, source_normals)):
                return {}
            two_starts = starts[:-1][np.diff(starts) == 2]
            indices = face_order[two_starts[:, None] + np.array([0, 1])]
            w = np.ascontiguousarray(areas[indices])
            with np.errstate(over="ignore", invalid="ignore"):
                values = np.ascontiguousarray(np.stack((canonical_normals[indices], centers[indices], source_normals[indices] * orientation_sign), axis=1))
                totals = w.sum(axis=1)
            valid = np.isfinite(w).all(axis=1) & np.isfinite(totals) & (totals > 0) & np.isfinite(values).all(axis=(1, 2, 3))
            indices, w, values = indices[valid], np.ascontiguousarray(w[valid]), np.ascontiguousarray(values[valid])
            result = np.empty((len(indices), 3, 3), dtype=np.float64)
            dll.weighted_pairs(values.ctypes.data_as(pointer), w.ctypes.data_as(pointer), len(indices), result.ctypes.data_as(pointer))
            return {int(index[0]): value for index, value in zip(indices, result)}

        code = inspect.getsource(geometric_evidence._detect_mesh_transition_evidence)
        marker = "    for face_indices in face_groups:\n"
        code = code.replace(marker, "    precomputed = prepare(face_order, starts, areas, canonical_normals, centroids, normals, orientation_sign) if len(flat_labels) >= 4096 else {}\n" + marker)
        marker = "        weights = areas[face_indices]\n"
        code = code.replace(marker, "        cached = precomputed.get(int(face_indices[0])) if len(face_indices) == 2 else None\n" + marker)
        replacements = {
            "normal = _weighted_transition_average(canonical_normals[face_indices], weights)": "normal = cached[0].copy() if cached is not None else _weighted_transition_average(canonical_normals[face_indices], weights)",
            "origin = _weighted_transition_average(centroids[face_indices], weights)": "origin = cached[1] if cached is not None else _weighted_transition_average(centroids[face_indices], weights)",
            "outward_normal = _weighted_transition_average(\n                normals[face_indices] * orientation_sign, weights\n            )": "outward_normal = cached[2].copy() if cached is not None else _weighted_transition_average(\n                normals[face_indices] * orientation_sign, weights\n            )",
        }
        for before, after in replacements.items():
            if code.count(before) != 1:
                raise RuntimeError("Unexpected transition source")
            code = code.replace(before, after)
        namespace = dict(vars(geometric_evidence), prepare=prepare)
        exec(compile(code, geometric_evidence.__file__, "exec"), namespace)
        detector = cast(
            Callable[..., tuple[list[dict[str, Any]], list[dict[str, Any]]]],
            namespace["_detect_mesh_transition_evidence"],
        )
        args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), weights, adjacency, normals, 1.0, 0.1)
        full_samples: dict[str, list[float]] = {"baseline": [], "rust": []}
        expected_full: str | None = None
        for iteration in range(5):
            full_runs: tuple[
                tuple[str, Callable[..., tuple[list[dict[str, Any]], list[dict[str, Any]]]]], ...
            ] = (("baseline", geometric_evidence._detect_mesh_transition_evidence), ("rust", detector))
            for label, full_fn in (full_runs if iteration % 2 == 0 else reversed(full_runs)):
                started = time.perf_counter(); full_result = full_fn(*args); full_samples[label].append((time.perf_counter() - started) * 1000)
                encoded = json.dumps(full_result, sort_keys=True, default=lambda obj: obj.tolist())
                if expected_full is None:
                    expected_full = encoded
                if encoded != expected_full:
                    raise RuntimeError("Full detector parity failed")
        sys.path.insert(0, str(root / "tests"))
        from test_general_primitive_evidence import _extruded_rounded_profile  # type: ignore[import-not-found]

        rounded = cast(trimesh.Trimesh, _extruded_rounded_profile(groove=False))
        groove = cast(trimesh.Trimesh, _extruded_rounded_profile(groove=True))
        combined = trimesh.util.concatenate(
            [rounded.copy().apply_translation((i * 100, 0, 0)) for i in range(65)]
        )
        if not isinstance(combined, trimesh.Trimesh):
            raise TypeError("Expected concatenated fixture to be one triangle mesh")
        many_parts = combined
        fixtures: tuple[tuple[str, trimesh.Trimesh], ...] = (
            ("rounded", rounded),
            ("groove", groove),
            ("many_parts", many_parts),
            ("sphere", trimesh.creation.icosphere(subdivisions=4, radius=20)),
        )
        additional: dict[str, dict[str, int | bool]] = {}
        for name, fixture in fixtures:
            for sign in (-1.0, 0.0, 1.0):
                fixture_args = (np.asarray(fixture.vertices), np.asarray(fixture.faces), np.asarray(fixture.area_faces),
                                np.asarray(fixture.face_adjacency), np.asarray(fixture.face_normals), sign, 0.1)
                old = geometric_evidence._detect_mesh_transition_evidence(*fixture_args)
                new = detector(*fixture_args)
                def encode(obj: Any) -> str:
                    return json.dumps(obj, sort_keys=True, default=lambda value: value.tolist())
                if encode(old) != encode(new):
                    raise RuntimeError(f"Full detector parity failed for {name}, sign {sign}")
                additional[f"{name}:{sign}"] = {"faces": len(fixture.faces), "fillets": len(new[0]), "grooves": len(new[1]), "exact": True}
        print(json.dumps({"faces": len(mesh.faces), "two_face_groups": len(pairs), "samples_ms": samples,
                          "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                          "full_detector_samples_ms": full_samples,
                          "full_detector_median_ms": {key: statistics.median(values) for key, values in full_samples.items()},
                          "bitwise_stage_parity": True, "random_groups_bitwise_parity": 1000,
                          "exact_detector_parity": True, "additional_cases": additional,
                          "limitations": "Prototype only; production ABI and broader real scans untested."}, indent=2))


if __name__ == "__main__":
    main()
