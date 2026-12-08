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
from typing import Any, Callable, cast

import numpy as np
import trimesh

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor

ChainMethod = Callable[
    [FeatureEdgeExtractor, np.ndarray, list[tuple[int, int]], int, bool, float],
    list[list[list[float]]],
]
ProfileKey = tuple[str, int, str]
ProfileValue = tuple[int, int, float, float, float, Any]


def main() -> None:
    candidate: ChainMethod = FeatureEdgeExtractor._chain_edges_to_polylines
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
    scope: dict[str, Any] = {"np": np}
    exec(source.replace(new, old), scope)
    baseline = cast(ChainMethod, scope["_chain_edges_to_polylines"])
    path = Path("fixtures/real_scans/bunny.ply")
    mesh = trimesh.load(path, process=True)
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError(f"expected triangle mesh, got {type(mesh).__name__}")
    extractor = FeatureEdgeExtractor()
    times: dict[str, list[float]] = {"baseline": [], "candidate": []}
    expected: str | None = None
    result: dict[str, Any] = {}
    try:
        for i in range(5):
            for name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
                method = baseline if name == "baseline" else candidate
                setattr(FeatureEdgeExtractor, "_chain_edges_to_polylines", method)
                start = time.perf_counter()
                result = extractor.extract_features(mesh.vertices, mesh.faces)
                times[name].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(result, sort_keys=True, separators=(",", ":"))
                if expected is not None:
                    assert encoded == expected
                expected = encoded
        assert expected is not None
        setattr(FeatureEdgeExtractor, "_chain_edges_to_polylines", candidate)
        profile = cProfile.Profile()
        profile.runcall(extractor.extract_features, mesh.vertices, mesh.faces)
        stats = pstats.Stats(profile)
        profile_stats = cast(
            dict[ProfileKey, ProfileValue], getattr(stats, "stats")
        )
        functions = [
            {
                "function": key[2],
                "calls": value[1],
                "self_seconds": value[2],
                "cumulative_seconds": value[3],
            }
            for key, value in profile_stats.items()
            if key[0].endswith("feature_extractor.py")
        ]
        print(json.dumps({"fixture": str(path), "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                          "vertices": len(mesh.vertices), "faces": len(mesh.faces),
                          "crease_segments": result["crease_segments_count"], "boundary_segments": result["boundary_segments_count"],
                          "exact_parity": True, "samples_ms": times,
                          "median_ms": {name: statistics.median(values) for name, values in times.items()},
                          "profile": functions}, indent=2))
    finally:
        setattr(FeatureEdgeExtractor, "_chain_edges_to_polylines", candidate)


if __name__ == "__main__":
    main()
