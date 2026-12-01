"""Compare complete CPU feature extraction with both edge-chaining variants."""

from __future__ import annotations

import cProfile
import hashlib
import inspect
import json
import pstats
import statistics
import textwrap
import time
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor


def main():
    candidate = FeatureEdgeExtractor._chain_edges_to_polylines
    source = textwrap.dedent(inspect.getsource(candidate))
    new = """                nxt = next(
                    (n for n in adj[curr] if (min(curr, n), max(curr, n)) not in visited_edges),
                    None,
                )
                if nxt is None:
                    break
"""
    old = """                next_nodes = [
                    n
                    for n in adj[curr]
                    if (min(curr, n), max(curr, n)) not in visited_edges
                ]
                if not next_nodes:
                    break
                nxt = next_nodes[0]
"""
    assert source.count(new) == 1
    scope = {"np": np}
    exec(source.replace(new, old), scope)
    baseline = scope["_chain_edges_to_polylines"]
    path = Path("fixtures/real_scans/bunny.ply")
    mesh = trimesh.load(path, process=True)
    extractor = FeatureEdgeExtractor()
    times = {"baseline": [], "candidate": []}
    expected = None
    try:
        for i in range(5):
            for name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
                FeatureEdgeExtractor._chain_edges_to_polylines = baseline if name == "baseline" else candidate
                start = time.perf_counter()
                result = extractor.extract_features(mesh.vertices, mesh.faces)
                times[name].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(result, sort_keys=True, separators=(",", ":"))
                if expected is not None:
                    assert encoded == expected
                expected = encoded
        FeatureEdgeExtractor._chain_edges_to_polylines = candidate
        profile = cProfile.Profile()
        profile.runcall(extractor.extract_features, mesh.vertices, mesh.faces)
        stats = pstats.Stats(profile)
        functions = [{"function": key[2], "calls": value[1], "self_seconds": value[2], "cumulative_seconds": value[3]}
                     for key, value in stats.stats.items() if key[0].endswith("feature_extractor.py")]
        print(json.dumps({"fixture": str(path), "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                          "vertices": len(mesh.vertices), "faces": len(mesh.faces),
                          "crease_segments": result["crease_segments_count"], "boundary_segments": result["boundary_segments_count"],
                          "exact_parity": True, "samples_ms": times,
                          "median_ms": {name: statistics.median(values) for name, values in times.items()},
                          "profile": functions}, indent=2))
    finally:
        FeatureEdgeExtractor._chain_edges_to_polylines = candidate


if __name__ == "__main__":
    main()
