"""Compare face-by-face tessellation with premeshing on fresh CAD shapes."""

from __future__ import annotations

import json
import statistics
import time
from typing import Any

import cadquery as cq
import numpy as np

from scan2cad_recovery.viewer_preview import tessellate_brep_for_viewer


def shape_and_bindings(kind: str) -> tuple[cq.Shape, list[dict[str, Any]]]:
    if kind == "plate":
        shape = cq.Workplane("XY").box(80, 40, 5).faces(">Z").workplane().rarray(50, 24, 2, 2).hole(5).val()
    elif kind == "sleeve":
        shape = cq.Workplane("XY").circle(20).circle(12).extrude(30).val()
    else:
        shape = cq.Workplane("XY").sphere(20).val()
    if not isinstance(shape, cq.Shape):
        raise TypeError("Benchmark geometry did not produce a B-Rep shape")
    bindings = [
        {"face_index": index, "feature_id": str(index), "parameter_key": "hole_diameter", "surface_type": "CYLINDER"}
        for index, face in enumerate(shape.Faces()) if face.geomType() == "CYLINDER"
    ]
    return shape, bindings


def main() -> None:
    report: dict[str, object] = {}
    for kind in ("plate", "sleeve", "sphere"):
        samples: dict[str, list[float]] = {"baseline": [], "premesh": []}
        cases: list[dict[str, object]] = []
        for iteration in range(7):
            results: dict[str, tuple[np.ndarray, np.ndarray, list[dict[str, Any] | None]]] = {}
            order = ("baseline", "premesh") if iteration % 2 == 0 else ("premesh", "baseline")
            for name in order:
                shape, bindings = shape_and_bindings(kind)
                started = time.perf_counter()
                if name == "premesh":
                    shape.mesh(0.1, 0.1)
                results[name] = tessellate_brep_for_viewer(shape, bindings)
                samples[name].append((time.perf_counter() - started) * 1000)
            old, new = results["baseline"], results["premesh"]
            cases.append({"vertices_equal": bool(np.array_equal(old[0], new[0])),
                          "faces_equal": bool(np.array_equal(old[1], new[1])),
                          "bindings_equal": old[2] == new[2],
                          "baseline_vertices": len(old[0]), "premesh_vertices": len(new[0]),
                          "baseline_faces": len(old[1]), "premesh_faces": len(new[1])})
        report[kind] = {"samples_ms": samples,
                        "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                        "cases": cases}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
