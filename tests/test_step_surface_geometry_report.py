"""Regression coverage for repeated STEP face-boundary comparisons."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import spatial

from scan2cad_recovery import general_reconstruction


pytestmark = pytest.mark.unit


def test_step_surface_report_reuses_source_trees_across_imported_faces(monkeypatch):
    source_rows = [
        np.asarray([[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 2.0, 0.0]]),
        np.asarray([[-2.0, 0.0, 0.0], [1.0, -1.0, 0.0], [1.0, 1.0, 0.0]]),
        np.asarray([[-1.0, 0.0, 0.0], [2.0, -1.0, 0.0], [-1.0, 1.0, 0.0]]),
    ]
    vertices = np.concatenate(source_rows)
    face_groups = [list(range(index * 3, index * 3 + 3)) for index in range(3)]
    imported_rows = [
        source_rows[0] + [0.0, 0.0, 0.1],
        source_rows[0],
        source_rows[1],
    ]

    class Point:
        def __init__(self, values):
            self.values = values

        def toTuple(self):
            return tuple(self.values)

    class Vertex:
        def __init__(self, values):
            self.values = values

        def Center(self):
            return Point(self.values)

    class Face:
        def __init__(self, values):
            self.values = values

        def Vertices(self):
            return [Vertex(value) for value in self.values]

    class Shape:
        def Faces(self):
            return [Face(row) for row in imported_rows]

    original_tree = spatial.cKDTree
    calls: dict[int, int] = {}
    retained_inputs = []

    def tracked_tree(points, *args, **kwargs):
        calls[id(points)] = calls.get(id(points), 0) + 1
        retained_inputs.append(points)
        return original_tree(points, *args, **kwargs)

    monkeypatch.setattr(spatial, "cKDTree", tracked_tree)
    report = general_reconstruction._step_surface_geometry_report(
        vertices, face_groups, Shape(), tolerance=1e-7
    )

    assert report == {
        "matches": False,
        "unmatched_face_count": 1,
        "max_vertex_deviation_mm": pytest.approx(0.1),
    }
    assert calls and max(calls.values()) == 1
