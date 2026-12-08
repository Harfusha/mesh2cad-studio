import cadquery as cq
import numpy as np
import pytest

from scan2cad_recovery.viewer_preview import sample_mesh_for_viewer, tessellate_brep_for_viewer
from scripts.benchmark_brep_premesh import shape_and_bindings

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("kind", ["plate", "sleeve", "sphere"])
def test_brep_benchmark_shape_factory_returns_valid_shapes(kind: str) -> None:
    shape, bindings = shape_and_bindings(kind)
    assert shape.isValid()
    assert all(0 <= binding["face_index"] < len(shape.Faces()) for binding in bindings)


def test_brep_face_feature_binding_survives_viewer_mesh_sampling():
    shape = cq.Workplane('XY').box(20, 20, 2).faces('>Z').workplane().hole(2).val()
    hole_index = next(index for index, face in enumerate(shape.Faces()) if face.geomType() == 'CYLINDER')
    bindings = [{'face_index': hole_index, 'feature_id': 'holes',
                 'parameter_key': 'hole_diameter', 'surface_type': 'CYLINDER'}]

    vertices, faces, triangle_bindings = tessellate_brep_for_viewer(shape, bindings)
    preview = sample_mesh_for_viewer(vertices, faces, seed=17, max_display_faces=len(faces),
                                     max_display_points=50, face_bindings=triangle_bindings)

    assert len(preview['display_face_bindings']) == len(preview['display_faces'])
    assert any(binding and binding['feature_id'] == 'holes'
               for binding in preview['display_face_bindings'])


@pytest.mark.parametrize("kind", ["plate", "sleeve", "sphere", "compound", "mirrored", "reversed_face"])
@pytest.mark.parametrize("transformed", [False, True])
def test_brep_tessellation_matches_cadquery_face_geometry(kind, transformed):
    if kind == "plate":
        shape = cq.Workplane("XY").box(80, 40, 5).faces(">Z").workplane().rarray(50, 24, 2, 2).hole(5).val()
    elif kind == "sleeve":
        shape = cq.Workplane("XY").circle(20).circle(12).extrude(30).val()
    elif kind == "sphere":
        shape = cq.Workplane("XY").sphere(20).val()
    elif kind == "compound":
        shape = cq.Compound.makeCompound([
            cq.Workplane("XY").box(15, 20, 5).val().translate((-30, 0, 0)),
            cq.Workplane("XY").sphere(10).val().translate((30, 0, 0)),
            cq.Workplane("XY").circle(8).circle(3).extrude(12).val(),
        ])
    elif kind == "mirrored":
        shape = cq.Workplane("XY").box(30, 20, 4).faces(">Z").workplane().center(5, 2).hole(3).val().mirror("YZ")
    else:
        from OCP.TopoDS import TopoDS

        face = cq.Workplane("XY").box(10, 12, 14).val().Faces()[0]
        shape = cq.Face(TopoDS.Face_s(face.wrapped.Reversed()))
    if transformed:
        shape = shape.rotate((0, 0, 0), (1, 2, 3), 37).translate((100, -23, 8))
    bindings = [{"face_index": i, "feature_id": str(i), "parameter_key": "p", "surface_type": face.geomType()}
                for i, face in enumerate(shape.Faces())]
    expected_vertices, expected_faces, expected_bindings = [], [], []
    for index, face in enumerate(shape.Faces()):
        vertices, triangles = face.tessellate(0.1)
        offset = len(expected_vertices)
        expected_vertices.extend(vertex.toTuple() for vertex in vertices)
        expected_faces.extend(tuple(offset + i for i in triangle) for triangle in triangles)
        expected_bindings.extend([bindings[index]] * len(triangles))
    vertices, faces, actual_bindings = tessellate_brep_for_viewer(shape, bindings)
    np.testing.assert_array_equal(vertices, expected_vertices)
    np.testing.assert_array_equal(faces, expected_faces)
    assert actual_bindings == expected_bindings


def test_brep_tessellation_rejects_over_triangle_budget():
    sphere = cq.Workplane("XY").sphere(20).val()
    compound = cq.Compound.makeCompound([sphere.translate((i * 50, 0, 0)) for i in range(33)])
    with pytest.raises(ValueError, match="VIEWER_BREP_TRIANGLE_LIMIT"):
        tessellate_brep_for_viewer(compound, [])


def test_oversized_brep_face_rejected_before_python_mesh_copy(monkeypatch):
    import OCP.BRep

    class OversizedMesh:
        def NbTriangles(self):
            return 250_001

        def NbNodes(self):
            raise AssertionError("oversized vertices must not be copied")

    class FakeBRepTool:
        @staticmethod
        def Triangulation_s(*_args):
            return OversizedMesh()

    monkeypatch.setattr(OCP.BRep, "BRep_Tool", FakeBRepTool)
    shape = cq.Workplane("XY").box(1, 1, 1).val()
    with pytest.raises(ValueError, match="VIEWER_BREP_TRIANGLE_LIMIT"):
        tessellate_brep_for_viewer(shape, [])
