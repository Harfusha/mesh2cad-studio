"""Measure STEP roundtrip stages on generated multi-solid compounds."""

from __future__ import annotations

import json
import math
import statistics
import tempfile
import time
from pathlib import Path
from collections.abc import Callable
from typing import TypeVar, cast

import cadquery as cq

T = TypeVar("T")


def main() -> None:
    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-step-stages-") as temp:
        for count in (1, 10, 50):
            solids = [
                cast(
                    cq.Solid,
                    cq.Workplane("XY").box(2, 2, 2).translate((i * 3, 0, 0)).val(),
                )
                for i in range(count)
            ]
            path = Path(temp) / f"{count}.step"
            cq.exporters.export(cq.Compound.makeCompound(solids), str(path))
            samples: dict[str, list[float]] = {
                key: []
                for key in (
                    "import",
                    "solids",
                    "shape_valid",
                    "volumes",
                    "solid_faces",
                    "solid_valid",
                    "shape_faces",
                    "total",
                )
            }
            for _ in range(5):
                total = time.perf_counter()

                def timed(name: str, action: Callable[[], T]) -> T:
                    start = time.perf_counter()
                    result = action()
                    samples[name].append((time.perf_counter() - start) * 1000)
                    return result

                shape = cast(
                    cq.Shape,
                    timed("import", lambda: cq.importers.importStep(str(path)).val()),
                )
                bodies = timed("solids", shape.Solids)
                valid = timed("shape_valid", shape.isValid)
                volumes = timed(
                    "volumes", lambda: [float(solid.Volume()) for solid in bodies]
                )
                faces = timed(
                    "solid_faces", lambda: sum(len(solid.Faces()) for solid in bodies)
                )
                solid_valid = timed(
                    "solid_valid", lambda: all(solid.isValid() for solid in bodies)
                )
                shape_faces = timed("shape_faces", lambda: len(shape.Faces()))
                samples["total"].append((time.perf_counter() - total) * 1000)
                if not (
                    valid
                    and len(bodies) == count
                    and solid_valid
                    and shape_faces == faces
                    and all(math.isfinite(v) and v > 0 for v in volumes)
                ):
                    raise RuntimeError("Invalid generated STEP roundtrip")
            report[str(count)] = {
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
            }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
