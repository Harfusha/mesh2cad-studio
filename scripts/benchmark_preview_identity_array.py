"""Compare identity-preview array packing on identical synthetic input."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import preview_worker


def main():
    candidate = preview_worker.preview
    source = inspect.getsource(candidate)
    current = 'sampled = pts.round(5)'
    assert source.count(current) == 1
    namespace = dict(vars(preview_worker))
    exec(source.replace(current, 'sampled = np.asarray(pts.round(5).tolist(), dtype=np.float64)'), namespace)
    original = namespace["preview"]
    previous_load = preview_worker.load_scan
    results = []
    try:
        for count in (2_000, 200_000):
            points = np.random.default_rng(42).normal(size=(count, 3))
            points[0] = [-0.0, 1.234565, -0.000005]
            preview_worker.load_scan = lambda *_args: points
            namespace["load_scan"] = preview_worker.load_scan
            times = {"baseline": [], "candidate": []}
            reference = None
            for i in range(7):
                for name, function in ((("baseline", original), ("candidate", candidate)) if i % 2 == 0
                                       else (("candidate", candidate), ("baseline", original))):
                    start = time.perf_counter()
                    result = function(Path("synthetic.ply"), "ply", 1.0, count)
                    times[name].append((time.perf_counter() - start) * 1000)
                    encoded = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
                    if reference is not None:
                        assert encoded == reference
                    reference = encoded
            results.append({"points": count, "exact_byte_parity": True,
                            "result_sha256": hashlib.sha256(reference).hexdigest(), "samples_ms": times,
                            "median_ms": {name: statistics.median(values) for name, values in times.items()}})
    finally:
        preview_worker.load_scan = previous_load
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
