"""Screen direct OpenCASCADE face counts in complete STEP validation."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import cast

import cadquery as cq
from scan2cad_recovery import smart_cad_engine


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, action="append", default=[])
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    candidate = smart_cad_engine.validate_step_roundtrip
    code = inspect.getsource(candidate)
    for old, new in (
        ("_count_unique_faces(solid)", "len(solid.Faces())"),
        ("_count_unique_faces(shape)", "len(shape.Faces())"),
    ):
        if code.count(old) != 1:
            raise RuntimeError(f"Source changed: {old}")
        code = code.replace(old, new)
    namespace = dict(vars(smart_cad_engine))
    exec(compile(code, smart_cad_engine.__file__, "exec"), namespace)
    baseline = namespace["validate_step_roundtrip"]
    results = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-step-face-count-") as temp:
        cases = {}
        if args.fixture:
            for path in args.fixture:
                path = path.resolve(strict=True)
                cases[str(path)] = path
        else:
            for count in (1, 10, 50):
                solids: list[cq.Shape] = [
                    cast(
                        cq.Shape,
                        cq.Workplane("XY")
                        .box(2, 2, 2)
                        .translate((i * 3, 0, 0))
                        .val(),
                    )
                    for i in range(count)
                ]
                path = Path(temp) / f"{count}.step"
                cq.exporters.export(cq.Compound.makeCompound(solids), str(path))
                cases[str(count)] = path
        for name, path in cases.items():
            samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
            expected = baseline(path)
            if not args.fixture and expected is not True:
                raise RuntimeError(f"Invalid generated STEP: {name}")
            for iteration in range(args.repeats):
                modes = (("baseline", baseline), ("candidate", candidate))
                for mode, function in modes if iteration % 2 == 0 else modes[::-1]:
                    start = time.perf_counter()
                    result = function(path)
                    samples[mode].append((time.perf_counter() - start) * 1000)
                    if result != expected:
                        raise RuntimeError(f"STEP validation changed for {name}")
            results[name] = {
                "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "valid": expected,
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "parity": True,
            }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
