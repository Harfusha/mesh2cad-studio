"""Compare full mesh-transition detection with stable component grouping."""

from __future__ import annotations

import argparse
import inspect
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np
from numpy.typing import NDArray
import trimesh

from scan2cad_recovery.reconstruction import geometric_evidence


def weighted_average(
    values: NDArray[np.floating[Any]], weights: NDArray[np.floating[Any]]
) -> NDArray[np.floating[Any]]:
    dtype = (np.result_type(values.dtype, weights.dtype, "f8")
             if np.issubdtype(values.dtype, np.integer) or np.issubdtype(values.dtype, np.bool_)
             else np.result_type(values.dtype, weights.dtype))
    expanded = weights[:, None]
    total = expanded.sum(axis=0, dtype=dtype)
    if np.any(total == 0.0):
        raise ZeroDivisionError("Weights sum to zero, can't be normalized")
    return cast(
        NDArray[np.floating[Any]],
        np.multiply(values, expanded, dtype=dtype).sum(axis=0) / total,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("groups", "pairs", "averages", "contacts"), default="groups")
    mode = parser.parse_args().mode
    original: Callable[..., Any] = geometric_evidence._detect_mesh_transition_evidence
    candidate: Callable[..., Any] = original
    code = inspect.getsource(original)
    old = """    precomputed = {}
    for label in np.unique(flat_labels):
        face_indices = np.flatnonzero(flat_labels == label)
        if len(face_indices) < 2:
            continue
        cached = None
"""
    new = """    if len(flat_labels) < 4096:
        face_groups = (np.flatnonzero(flat_labels == label) for label in np.unique(flat_labels))
    else:
        face_order = np.argsort(flat_labels, kind="stable")
        sorted_labels = flat_labels[face_order]
        starts = np.concatenate(([0], np.flatnonzero(sorted_labels[1:] != sorted_labels[:-1]) + 1, [len(face_order)]))
        face_groups = (face_order[start:end] for start, end in zip(starts[:-1], starts[1:]))
    for face_indices in face_groups:
        if len(face_indices) < 2:
            continue
"""
    namespace: dict[str, Any] = dict(vars(geometric_evidence))
    if mode == "contacts":
        candidate_loop = "    for candidate in candidates.values():\n"
        preparation = """    contact_index = None
    if len(candidates) >= 4:
        valid_edges = face_adjacency[((face_adjacency >= 0) & (face_adjacency < len(triangles))).all(axis=1)]
        edge_left, edge_right = valid_edges.T
        support_map = np.full(len(triangles), -1, dtype=np.int64)
        for face, support in face_to_support.items():
            support_map[face] = support
        contact_index = (edge_left, edge_right, support_map[edge_left], support_map[edge_right])
"""
        old_contacts = """        contacts: dict[int, int] = {}
        for left_face, right_face in face_adjacency:
            left_face, right_face = int(left_face), int(right_face)
            if left_face in transition_faces and right_face in face_to_support:
                support_index = face_to_support[right_face]
            elif right_face in transition_faces and left_face in face_to_support:
                support_index = face_to_support[left_face]
            else:
                continue
            contacts[support_index] = contacts.get(support_index, 0) + 1
"""
        new_contacts = """        contacts: dict[int, int] = {}
        if contact_index is None:
            for left_face, right_face in face_adjacency:
                left_face, right_face = int(left_face), int(right_face)
                if left_face in transition_faces and right_face in face_to_support:
                    support_index = face_to_support[right_face]
                elif right_face in transition_faces and left_face in face_to_support:
                    support_index = face_to_support[left_face]
                else:
                    continue
                contacts[support_index] = contacts.get(support_index, 0) + 1
        else:
            edge_left, edge_right, left_support, right_support = contact_index
            membership = np.zeros(len(triangles), dtype=bool)
            membership[np.fromiter(transition_faces, dtype=np.int64)] = True
            choose_right = membership[edge_left] & (right_support >= 0)
            choose_left = ~choose_right & membership[edge_right] & (left_support >= 0)
            valid = choose_right | choose_left
            for support_index in np.where(choose_right, right_support, left_support)[valid]:
                support_index = int(support_index)
                contacts[support_index] = contacts.get(support_index, 0) + 1
"""
        if code.count(candidate_loop) == 1 and code.count(old_contacts) == 1:
            code = code.replace(candidate_loop, preparation + candidate_loop).replace(old_contacts, new_contacts)
            exec(compile(code, geometric_evidence.__file__, "exec"), namespace)
            candidate = namespace["_detect_mesh_transition_evidence"]
        elif "    contact_index = None\n" in code:
            before, tail = code.split("    contact_index = None\n", 1)
            _, after = tail.split(candidate_loop, 1)
            code = before + candidate_loop + after
            before, tail = code.split("        contacts = None\n", 1)
            end = "        supports = []\n"
            _, after = tail.split(end, 1)
            exec(compile(before + old_contacts + end + after, geometric_evidence.__file__, "exec"), namespace)
            original, candidate = namespace["_detect_mesh_transition_evidence"], original
        else:
            raise RuntimeError("Unexpected contacts source")
    elif mode == "averages":
        substitutions = {
            "np.average(canonical_normals[face_indices], axis=0, weights=weights)": "_weighted_transition_average(canonical_normals[face_indices], weights)",
            "np.average(centroids[face_indices], axis=0, weights=weights)": "_weighted_transition_average(centroids[face_indices], weights)",
            "np.average(\n                normals[face_indices] * orientation_sign, axis=0, weights=weights\n            )": "_weighted_transition_average(\n                normals[face_indices] * orientation_sign, weights\n            )",
        }
        if all(code.count(before) == 1 for before in substitutions):
            for before, after in substitutions.items():
                code = code.replace(before, after)
            namespace["_weighted_transition_average"] = weighted_average
            exec(compile(code, geometric_evidence.__file__, "exec"), namespace)
            candidate = namespace["_detect_mesh_transition_evidence"]
        elif all(code.count(after) == 1 for after in substitutions.values()):
            for before, after in substitutions.items():
                code = code.replace(after, before)
            exec(compile(code, geometric_evidence.__file__, "exec"), namespace)
            original, candidate = namespace["_detect_mesh_transition_evidence"], original
        else:
            raise RuntimeError("Unexpected weighted average source")
        rng = np.random.default_rng(42)
        for dtype in (np.float32, np.float64):
            for size in (2, 3, 17, 1000):
                for _ in range(10):
                    values = cast(
                        NDArray[np.floating[Any]],
                        (rng.normal(size=(size, 3)) * 1e5).astype(dtype),
                    )
                    weights = cast(
                        NDArray[np.floating[Any]], rng.random(size).astype(dtype)
                    )
                    np.testing.assert_array_equal(weighted_average(values, weights), np.average(values, axis=0, weights=weights))
    elif mode == "pairs":
        old_pairs = """    patch_pairs = set()
    for (left_face, right_face), angle in zip(face_adjacency, face_angles):
        left_patch = face_to_support.get(int(left_face))
        right_patch = face_to_support.get(int(right_face))
        if left_patch is None or right_patch is None or left_patch == right_patch:
            continue
        if 1.0 <= angle <= 35.0:
            patch_pairs.add(tuple(sorted((left_patch, right_patch))))
    if not patch_pairs:
        return [], []
    patch_pairs = np.asarray(sorted(patch_pairs), dtype=np.int64)
"""
        new_pairs = """    support_map = np.full(len(triangles), -1, dtype=np.int64)
    for support_index, support in enumerate(strict_supports):
        support_map[support["face_indices"]] = support_index
    eligible = face_adjacency[(face_angles >= 1.0) & (face_angles <= 35.0)]
    mapped = support_map[eligible]
    mapped = mapped[(mapped[:, 0] >= 0) & (mapped[:, 1] >= 0) & (mapped[:, 0] != mapped[:, 1])]
    if not len(mapped):
        return [], []
    patch_pairs = np.unique(np.sort(mapped, axis=1), axis=0)
"""
        new_call = """    patch_pairs = _transition_patch_pairs(
        len(triangles), face_adjacency, face_angles, strict_supports
    )
    if not len(patch_pairs):
        return [], []
"""
        if code.count(old_pairs) == 1:
            exec(compile(code.replace(old_pairs, new_pairs), geometric_evidence.__file__, "exec"), namespace)
            candidate = namespace["_detect_mesh_transition_evidence"]
        elif code.count(new_call) == 1:
            exec(compile(code.replace(new_call, old_pairs), geometric_evidence.__file__, "exec"), namespace)
            original, candidate = namespace["_detect_mesh_transition_evidence"], original
        elif "    if len(face_adjacency) >= 10_000:\n" in code:
            before, tail = code.split("    if len(face_adjacency) >= 10_000:\n", 1)
            end = "    _, labels = connected_face_components(len(strict_supports), patch_pairs)\n"
            _, after = tail.split(end, 1)
            exec(compile(before + old_pairs + end + after, geometric_evidence.__file__, "exec"), namespace)
            original, candidate = namespace["_detect_mesh_transition_evidence"], original
        else:
            raise RuntimeError("Unexpected pair source; update benchmark")
    elif code.count(old) == 1:
        exec(compile(code.replace(old, new), geometric_evidence.__file__, "exec"), namespace)
        candidate = namespace["_detect_mesh_transition_evidence"]
    else:
        start = "    if len(flat_labels) < 4096:\n"
        end = "        weights = areas[face_indices]\n"
        before, tail = code.split(start, 1)
        _, after = tail.split(end, 1)
        exec(compile(before + old + end + after, geometric_evidence.__file__, "exec"), namespace)
        original, candidate = namespace["_detect_mesh_transition_evidence"], original
    bunny = cast(
        trimesh.Trimesh,
        trimesh.load(
            Path(__file__).resolve().parents[1] / "fixtures/real_scans/bunny.ply",
            process=True,
        ),
    )
    box = trimesh.creation.box(extents=(20, 40, 6)).subdivide().subdivide()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    from test_general_primitive_evidence import _extruded_rounded_profile  # type: ignore[import-not-found]  # tests/ is added to sys.path above.

    rounded = cast(trimesh.Trimesh, _extruded_rounded_profile(groove=False))
    groove = cast(trimesh.Trimesh, _extruded_rounded_profile(groove=True))
    sphere = trimesh.creation.icosphere(subdivisions=4, radius=20)
    n = 140
    x, y = np.meshgrid(np.arange(n), np.arange(n))
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(n * n)))
    a = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    faces = np.vstack((np.column_stack((a, a + 1, a + n)),
                       np.column_stack((a + 1, a + n + 1, a + n))))
    plane = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    many_parts = cast(
        trimesh.Trimesh,
        trimesh.util.concatenate(
            [rounded.copy().apply_translation((i * 100, 0, 0)) for i in range(65)]
        ),
    )
    report: dict[str, Any] = {}
    for name, mesh in (("bunny", bunny), ("box", box), ("rounded", rounded), ("groove", groove), ("sphere", sphere), ("plane", plane), ("many_parts", many_parts)):
        args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.area_faces),
                np.asarray(mesh.face_adjacency), np.asarray(mesh.face_normals), 1.0, 0.1)
        samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
        reference: str | None = None
        for iteration in range(5):
            order = (("baseline", original), ("candidate", candidate))
            for label, fn in (order if iteration % 2 == 0 else reversed(order)):
                started = time.perf_counter()
                result = fn(*args)
                samples[label].append((time.perf_counter() - started) * 1000)
                encoded = json.dumps(result, sort_keys=True, default=lambda obj: obj.tolist())
                if reference is None:
                    reference = encoded
                if encoded != reference:
                    raise RuntimeError(f"Transition output differs for {name}")
        report[name] = {"faces": len(mesh.faces), "samples_ms": samples,
                        "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                        "fillets": len(result[0]), "grooves": len(result[1]), "exact_json_parity": True}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
