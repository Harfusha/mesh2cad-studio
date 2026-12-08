"""Compare complete Euler signatures with stable grouped component faces."""

from __future__ import annotations

import argparse
import inspect
import json
import statistics
import time
from collections.abc import Callable

import numpy as np

from scan2cad_recovery import mesh_components

Signature = Callable[[np.ndarray, np.ndarray], tuple[int, ...]]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("grouped", "bulk", "boundary"), default="grouped")
    mode = parser.parse_args().mode
    original = mesh_components.component_boundary_signature if mode == "boundary" else mesh_components.component_euler_signature
    code = inspect.getsource(original)
    old = """    signature = []
    for label in np.unique(labels):
        component_faces = triangles[labels == label]
"""
    new = """    unique_labels = np.unique(labels)
    if len(labels) >= 4096 and len(unique_labels) > 64:
        order = np.argsort(labels, kind="stable")
        ordered_labels = labels[order]
        starts = np.concatenate(([0], np.flatnonzero(ordered_labels[1:] != ordered_labels[:-1]) + 1, [len(order)]))
        groups = (triangles[order[start:end]] for start, end in zip(starts[:-1], starts[1:]))
    else:
        groups = (triangles[labels == label] for label in unique_labels)
    signature = []
    for component_faces in groups:
"""
    if mode == "boundary":
        old = """    signature = []
    for label in np.unique(labels):
        component_edges = boundary_edges[boundary_owners == label]
"""
        new = """    unique_labels = np.unique(labels)
    if len(labels) >= 4096 and len(unique_labels) > 64 and not (labels.dtype.kind == "u" and labels.dtype.itemsize == 8):
        order = np.argsort(boundary_owners, kind="stable")
        owners = boundary_owners[order]
        starts = np.searchsorted(owners, unique_labels, side="left")
        ends = np.searchsorted(owners, unique_labels, side="right")
        groups = (boundary_edges[order[start:end]] for start, end in zip(starts, ends))
    else:
        groups = (boundary_edges[boundary_owners == label] for label in unique_labels)
    signature = []
    for component_edges in groups:
"""
    if mode == "bulk":
        new = """    unique_labels, component_ids, face_counts = np.unique(labels, return_inverse=True, return_counts=True)
    if len(labels) >= 4096 and len(unique_labels) > 64:
        vertex_keys = np.empty(len(triangles) * 3, dtype=[("component", np.intp), ("vertex", triangles.dtype)])
        vertex_keys["component"] = np.repeat(component_ids, 3)
        vertex_keys["vertex"] = triangles.reshape(-1)
        unique_vertices = np.unique(vertex_keys)
        vertex_counts = np.bincount(unique_vertices["component"], minlength=len(unique_labels))
        edges = np.sort(np.concatenate((triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]])), axis=1)
        edge_keys = np.empty(len(edges), dtype=[("component", np.intp), ("a", triangles.dtype), ("b", triangles.dtype)])
        edge_keys["component"] = np.tile(component_ids, 3)
        edge_keys["a"], edge_keys["b"] = edges[:, 0], edges[:, 1]
        unique_edges = np.unique(edge_keys)
        edge_counts = np.bincount(unique_edges["component"], minlength=len(unique_labels))
        return tuple(sorted(map(int, vertex_counts - edge_counts + face_counts)))
    signature = []
    for label in unique_labels:
        component_faces = triangles[labels == label]
"""
    namespace = dict(vars(mesh_components))
    if code.count(old) == 1:
        exec(compile(code.replace(old, new), mesh_components.__file__, "exec"), namespace)
        candidate = namespace["component_boundary_signature" if mode == "boundary" else "component_euler_signature"]
    elif mode == "boundary":
        start = "    unique_labels = np.unique(labels)\n    dense_owners = None\n"
        end = "    edges = np.concatenate(\n"
        before, tail = code.split(start, 1)
        _, after = tail.split(end, 1)
        code = before + end + after
        start = '    if labels.dtype.kind == "u" and labels.dtype.itemsize == 8:\n'
        end = "    edges = np.sort(edges, axis=1)\n"
        before, tail = code.split(start, 1)
        _, after = tail.split(end, 1)
        code = before + "    edge_components = np.tile(labels, 3)\n" + end + after
        start = "    if len(labels) >= 4096 and len(unique_labels) > 64:\n"
        end = "        if not len(component_edges):\n"
        before, tail = code.split(start, 1)
        _, after = tail.split(end, 1)
        exec(compile(before + old + end + after, mesh_components.__file__, "exec"), namespace)
        original, candidate = namespace["component_boundary_signature"], original
    else:
        start = "    unique_labels = np.unique(labels)\n"
        end = "        unique_vertices = len(np.unique(component_faces))\n"
        before, tail = code.split(start, 1)
        _, after = tail.split(end, 1)
        exec(compile(before + old + end + after, mesh_components.__file__, "exec"), namespace)
        baseline = namespace["component_euler_signature"]
        if mode == "bulk":
            original, candidate = baseline, original
        else:
            exec(compile(before + new + end + after, mesh_components.__file__, "exec"), namespace)
            original, candidate = baseline, namespace["component_euler_signature"]
    rng = np.random.default_rng(42)
    report: dict[str, dict[str, object]] = {}
    for count in (100, 1000, 5000, 20_000):
        base = np.arange(count, dtype=np.int64)[:, None] * 4
        faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
        labels = np.tile(np.arange(count, dtype=np.int64) * 7 + 3, 2)
        order = rng.permutation(len(faces))
        faces, labels = faces[order], labels[order]
        report[str(count)] = run_case(original, candidate, faces, labels)
    single_component_faces = np.arange(60_000, dtype=np.int64).reshape(-1, 3)
    report["one_component"] = run_case(
        original,
        candidate,
        single_component_faces,
        np.zeros(len(single_component_faces), dtype=np.int64),
    )
    print(json.dumps(report, indent=2))


def run_case(
    original: Signature,
    candidate: Signature,
    faces: np.ndarray,
    labels: np.ndarray,
) -> dict[str, object]:
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    reference = original(faces, labels)
    for iteration in range(5):
        order = (("baseline", original), ("candidate", candidate))
        for label, fn in (order if iteration % 2 == 0 else reversed(order)):
            started = time.perf_counter(); result = fn(faces, labels)
            samples[label].append((time.perf_counter() - started) * 1000)
            if result != reference:
                raise RuntimeError("Euler signature changed")
    return {"faces": len(faces), "components": len(reference), "samples_ms": samples,
            "median_ms": {key: statistics.median(values) for key, values in samples.items()},
            "exact_parity": True}


if __name__ == "__main__":
    main()
