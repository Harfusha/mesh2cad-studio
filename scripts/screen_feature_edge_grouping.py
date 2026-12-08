"""Screen a NumPy edge-grouping prototype against complete feature extraction."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias, cast

import numpy as np
import trimesh

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor

ExtractFeatures: TypeAlias = Callable[
    [FeatureEdgeExtractor, np.ndarray, np.ndarray], dict[str, Any]
]


def main() -> None:
    original = FeatureEdgeExtractor.extract_features
    source = textwrap.dedent(inspect.getsource(original))
    start = source.index("    # 2. Compute") if "    # 2. Compute" in source else source.index("    # 2. Build")
    end = source.index("    # 4. Chain")
    replacement = """    rows = np.stack((tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]), axis=1).reshape(-1, 2)
    rows.sort(axis=1)
    unique, first, inverse, counts = np.unique(rows, axis=0, return_index=True, return_inverse=True, return_counts=True)
    grouped = np.argsort(inverse, kind='stable')
    offsets = np.concatenate(([0], np.cumsum(counts)))
    crease_edges, boundary_edges = [], []
    for group in np.argsort(first):
        count = counts[group]
        i0, i1 = map(int, unique[group])
        if count == 1:
            boundary_edges.append((i0, i1))
        elif count == 2:
            f0, f1 = grouped[offsets[group]:offsets[group + 1]] // 3
            if valid_faces[f0] and valid_faces[f1] and float(np.dot(face_normals[f0], face_normals[f1])) < self.threshold_cos:
                crease_edges.append((i0, i1))
    edge_total = len(unique)

"""
    source = source[:start] + replacement + source[end:]
    total_edges_contract = '"total_edges": len(edge_map) if groups is None else len(groups)'
    assert source.count(total_edges_contract) == 1
    source = source.replace(total_edges_contract, '"total_edges": edge_total')
    scope = {"np": np, "Any": object}
    exec(source, scope)
    candidate = cast(ExtractFeatures, scope["extract_features"])
    extractor = FeatureEdgeExtractor()
    path = Path("fixtures/real_scans/bunny.ply")
    mesh = cast(trimesh.Trimesh, trimesh.load(path, process=True))
    times: dict[str, list[float]] = {"baseline": [], "candidate": []}
    expected: str | None = None
    for i in range(5):
        for name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
            started_at = time.perf_counter()
            result = (original if name == "baseline" else candidate)(extractor, mesh.vertices, mesh.faces)
            times[name].append((time.perf_counter() - started_at) * 1000)
            encoded = json.dumps(result, sort_keys=True, separators=(",", ":"))
            if expected is not None:
                assert encoded == expected
            expected = encoded
    print(json.dumps({"fixture": str(path), "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "vertices": len(mesh.vertices), "faces": len(mesh.faces), "exact_parity": True,
                      "samples_ms": times, "median_ms": {name: statistics.median(values) for name, values in times.items()}}, indent=2))


if __name__ == "__main__":
    main()
