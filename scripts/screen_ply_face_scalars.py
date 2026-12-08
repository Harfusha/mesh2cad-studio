"""Screen batched binary PLY face validation with scalar properties."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path

from scan2cad_recovery import importers, preview_worker


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    code = inspect.getsource(importers.read_ply_with_metadata)
    old = '''            if (
                binary
                and element["name"] == "face"
                and len(props) == 1
                and props[0][0] == "list"
                and props[0][-1] in ("vertex_indices", "vertex_index")
            ):
                dtype = np.dtype(
                    [
                        ("count", TYPE_MAP[props[0][1]]),
                        ("indices", TYPE_MAP[props[0][2]], (3,)),
                    ]
                )'''
    new = '''            if (
                binary
                and element["name"] == "face"
                and sum(prop[0] == "list" for prop in props) == 1
                and any(prop[0] == "list" and prop[-1] in ("vertex_indices", "vertex_index") for prop in props)
            ):
                dtype = _ply_face_dtype(props)'''
    assert code.count(new) == 1
    namespace = dict(vars(importers))
    exec(compile(code.replace(new, old), importers.__file__, "exec"), namespace)
    baseline = namespace["read_ply_with_metadata"]
    candidate = importers.read_ply_with_metadata
    source = Path("fixtures/real_scans/cycloidal.ply")
    timings: dict[str, list[float]] = {"baseline": [], "candidate": []}
    expected: bytes | None = None
    for iteration in range(7):
        order = ("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")
        for mode in order:
            function = baseline if mode == "baseline" else candidate
            start = time.perf_counter()
            if args.preview:
                importers.read_ply_with_metadata = function
                result = json.dumps(preview_worker.preview(source, "ply", 1.0, 500_000), sort_keys=True).encode()
            else:
                points, metadata = function(source)
                result = points.tobytes() + repr(metadata).encode()
            timings[mode].append((time.perf_counter() - start) * 1000)
            if expected is not None:
                assert result == expected
            expected = result
    if expected is None:
        raise RuntimeError("No PLY samples were produced")
    print(json.dumps({"input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                      "result_sha256": hashlib.sha256(expected).hexdigest(), "preview": args.preview,
                      "exact_parity": True, "samples_ms": timings,
                      "median_ms": {name: statistics.median(values) for name, values in timings.items()}}, indent=2))


if __name__ == "__main__":
    main()
