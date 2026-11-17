import cadquery as cq
import pytest

from scan2cad_recovery.viewer_preview import sample_mesh_for_viewer, tessellate_brep_for_viewer

pytestmark = pytest.mark.integration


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
