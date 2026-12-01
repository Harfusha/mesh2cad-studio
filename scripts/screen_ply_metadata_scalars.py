"""Compare binary colored-face metadata counting with a batched candidate."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path

from scan2cad_recovery import importers


def main():
    code = inspect.getsource(importers._ply_intake_counts)
    old = '''                if len(face_element["properties"]) == 1:
                    start = source.tell()
                    _, count_type, item_type, _ = vertex_list
                    try:
                        dtype = np.dtype(
                            [
                                ("count", TYPE_MAP[count_type]),
                                ("indices", TYPE_MAP[item_type], (3,)),
                            ]
                        )'''
    new = '''                if len(list_properties) == 1:
                    start = source.tell()
                    try:
                        dtype = np.dtype([
                            field
                            for i, prop in enumerate(face_element["properties"])
                            for field in ([(f"scalar_{i}", TYPE_MAP[prop[1]])] if prop[0] == "scalar" else [
                                ("count", TYPE_MAP[prop[1]]), ("indices", TYPE_MAP[prop[2]], (3,))])
                        ])'''
    assert code.count(new) == 1
    namespace = dict(vars(importers))
    exec(compile(code.replace(new, old), importers.__file__, "exec"), namespace)
    baseline = namespace["_ply_intake_counts"]
    path = Path("fixtures/real_scans/cycloidal.ply")
    timings = {"baseline": [], "candidate": []}
    for iteration in range(7):
        order = ("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")
        for mode in order:
            start = time.perf_counter()
            value = (baseline if mode == "baseline" else importers._ply_intake_counts)(path)
            timings[mode].append((time.perf_counter() - start) * 1000)
            assert value == (21384, 43368)
    print(json.dumps({"input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "counts": value, "samples_ms": timings,
                      "median_ms": {name: statistics.median(values) for name, values in timings.items()}}, indent=2))


if __name__ == "__main__":
    main()
