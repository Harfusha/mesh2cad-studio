from collections import Counter

import numpy as np
import pytest

import scan2cad_recovery.general_reconstruction as reconstruction
pytestmark = pytest.mark.unit


def test_planar_patch_boundary_change_falls_back_to_original_triangle_shell(monkeypatch):
    calls = []

    def make_shell(vertices, faces, patches, *, projected_vertices):
        calls.append(tuple(patches))
        shape = {"patch_count": len(patches)}
        stats = {"patch_count": len(patches), "merged_face_count": len(patches)}
        return shape, len(faces), [], stats, vertices

    monkeypatch.setattr(reconstruction, "_make_indexed_surface_shell", make_shell)
    vertices = np.zeros((4, 3), dtype=np.float64)
    faces = np.asarray([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
    patches = [{"face_indices": [0, 1]}]

    result = reconstruction._make_indexed_surface_shell_preserving_boundaries(
        vertices,
        faces,
        patches,
        projected_vertices={},
        source_boundary_count=4,
        boundary_count=lambda shape: 8 if shape["patch_count"] else 4,
    )

    assert calls == [tuple(patches), ()]
    assert result[0] == {"patch_count": 0}
    assert result[3]["build_fallback_reason"] == "PLANAR_PATCH_CHANGED_OPEN_BOUNDARIES"
    assert result[3]["patch_count"] == 0
    assert result[3]["merged_face_count"] == 0


def test_unpatched_triangle_shell_boundary_mismatch_still_fails(monkeypatch):
    def make_shell(vertices, faces, patches, *, projected_vertices):
        return {"patch_count": 0}, len(faces), [], {}, vertices

    monkeypatch.setattr(reconstruction, "_make_indexed_surface_shell", make_shell)
    with pytest.raises(reconstruction.GeneralReconstructionError, match="Sewing changed open mesh boundaries"):
        reconstruction._make_indexed_surface_shell_preserving_boundaries(
            np.zeros((3, 3), dtype=np.float64),
            np.asarray([[0, 1, 2]], dtype=np.int32),
            [],
            projected_vertices={},
            source_boundary_count=3,
            boundary_count=lambda _shape: 6,
        )


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE is required")
def test_brep_boundary_edge_count_matches_face_edge_occurrences():
    import cadquery as cq

    sheet = reconstruction._make_indexed_surface_shell(
        np.asarray(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]
        ),
        np.asarray([[0, 1, 2], [0, 2, 3]]),
        [],
        projected_vertices={},
    )[0]
    shapes = [
        cq.Workplane("XY").box(1, 1, 1).val(),
        cq.Workplane("XY").cylinder(2, 1).val(),
        cq.Shape(sheet),
    ]
    for shape in shapes:
        expected = sum(
            count == 1
            for count in Counter(
                edge.hashCode() for face in shape.Faces() for edge in face.Edges()
            ).values()
        )
        assert reconstruction._brep_boundary_edge_count(shape) == expected
