"""Compare a temporary edge-chain candidate against the current implementation."""

from __future__ import annotations

import inspect
import argparse
import json
import statistics
import textwrap
import time
from typing import Any

import numpy as np

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--simplify", action="store_true")
    args = parser.parse_args()
    candidate = FeatureEdgeExtractor._chain_edges_to_polylines
    source = textwrap.dedent(inspect.getsource(candidate))
    old = """                next_nodes = [
                    n
                    for n in adj[curr]
                    if (min(curr, n), max(curr, n)) not in visited_edges
                ]
                if not next_nodes:
                    break
                nxt = next_nodes[0]
"""
    new = """                nxt = next(
                    (n for n in adj[curr] if (min(curr, n), max(curr, n)) not in visited_edges),
                    None,
                )
                if nxt is None:
                    break
"""
    assert source.count(new) == 1
    scope: dict[str, Any] = {"np": np}
    exec(source.replace(new, old), scope)
    original = scope["_chain_edges_to_polylines"]
    extractor = FeatureEdgeExtractor()
    results: list[dict[str, Any]] = []
    for kind in ("chain", "star"):
        count = 2000
        vertices = np.column_stack((np.arange(count + 1), np.zeros(count + 1), np.zeros(count + 1)))
        edges = [(i, i + 1) for i in range(count)] if kind == "chain" else [(0, i + 1) for i in range(count)]
        times: dict[str, list[float]] = {"baseline": [], "candidate": []}
        expected = None
        for i in range(7):
            for name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
                start = time.perf_counter()
                result = (original if name == "baseline" else candidate)(extractor, vertices, edges, simplify=args.simplify)
                times[name].append((time.perf_counter() - start) * 1000)
                if expected is not None:
                    assert result == expected
                expected = result
        results.append({"shape": kind, "edges": count, "simplify": args.simplify, "exact_parity": True, "samples_ms": times,
                        "median_ms": {name: statistics.median(values) for name, values in times.items()}})
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
