"""Screen direct OCC triangle extraction against CadQuery on fresh shapes."""

from __future__ import annotations

import inspect
import json
import statistics
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, cast

import cadquery as cq
import numpy as np
from OCP.BRep import BRep_Tool  # type: ignore[import-untyped]
from OCP.TopAbs import TopAbs_Orientation  # type: ignore[import-untyped]
from OCP.TopLoc import TopLoc_Location  # type: ignore[import-untyped]

from scan2cad_recovery import viewer_preview
if TYPE_CHECKING or __package__:
    from scripts.benchmark_brep_premesh import shape_and_bindings
else:
    from benchmark_brep_premesh import shape_and_bindings

ViewerTessellation = Callable[
    [Any, list[dict[str, Any]]],
    tuple[np.ndarray, np.ndarray, list[dict[str, Any] | None]],
]


def direct_face(
    face: cq.Face,
) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    face.mesh(0.1, 0.1)
    loc = TopLoc_Location()
    poly = BRep_Tool.Triangulation_s(face.wrapped, loc)
    if poly is None:
        return [], []
    transform = loc.Transformation()
    reverse = face.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
    points: list[tuple[float, float, float]] = []
    for i in range(1, poly.NbNodes() + 1):
        point = poly.Node(i).Transformed(transform)
        points.append((point.X(), point.Y(), point.Z()))
    triangles: list[tuple[int, int, int]] = []
    for triangle in poly.Triangles():
        a, b, c = triangle.Value(1) - 1, triangle.Value(2) - 1, triangle.Value(3) - 1
        triangles.append((a, c, b) if reverse else (a, b, c))
    return points, triangles


def main() -> None:
    original: ViewerTessellation = viewer_preview.tessellate_brep_for_viewer
    code = inspect.getsource(original)
    namespace: dict[str, Any]
    if "face.tessellate(0.1)" in code:
        candidate_code = code.replace("face.tessellate(0.1)", "direct_face(face)").replace("vertex.toTuple()", "vertex")
        namespace = dict(vars(viewer_preview), direct_face=direct_face)
        exec(compile(candidate_code, viewer_preview.__file__, "exec"), namespace)
        candidate = cast(ViewerTessellation, namespace["tessellate_brep_for_viewer"])
    else:
        start = "        face.mesh(0.1, 0.1)\n"
        end = "        offset = len(vertices)\n"
        before, tail = code.split(start, 1)
        _, after = tail.split(end, 1)
        baseline_code = (before + "        face_vertices, face_triangles = face.tessellate(0.1)\n"
                         + "        if len(triangles) + len(face_triangles) > 250_000:\n"
                         + "            raise ValueError(\"VIEWER_BREP_TRIANGLE_LIMIT\")\n" + end + after)
        baseline_code = baseline_code.replace("vertices.extend(face_vertices)", "vertices.extend(vertex.toTuple() for vertex in face_vertices)")
        namespace = dict(vars(viewer_preview))
        exec(compile(baseline_code, viewer_preview.__file__, "exec"), namespace)
        original, candidate = cast(ViewerTessellation, namespace["tessellate_brep_for_viewer"]), original
    report: dict[str, object] = {}
    for kind in ("plate", "sleeve", "sphere"):
        samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
        cases: list[dict[str, object]] = []
        for iteration in range(7):
            results: dict[str, tuple[np.ndarray, np.ndarray, list[dict[str, Any] | None]]] = {}
            order = (("baseline", original), ("candidate", candidate))
            for name, function in (order if iteration % 2 == 0 else reversed(order)):
                shape, bindings = shape_and_bindings(kind)
                if iteration % 2:
                    shape = shape.rotate((0, 0, 0), (1, 2, 3), 37).translate((100, -23, 8))
                started = time.perf_counter()
                results[name] = function(shape, bindings)
                samples[name].append((time.perf_counter() - started) * 1000)
            old, new = results["baseline"], results["candidate"]
            cases.append({"vertices_equal": bool(np.array_equal(old[0], new[0])),
                          "faces_equal": bool(np.array_equal(old[1], new[1])),
                          "bindings_equal": old[2] == new[2], "faces": len(old[1])})
        report[kind] = {"samples_ms": samples,
                        "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                        "cases": cases}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
