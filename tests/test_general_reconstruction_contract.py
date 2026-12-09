from __future__ import annotations

import pytest

from scan2cad_recovery import general_reconstruction

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "name",
    (
        "_count_face_components",
        "_mesh_vertex_feature_weights",
        "_simplify_mesh_pymeshlab",
        "reduce_triangle_mesh",
        "_detect_pockets_evidence",
        "_detect_hole_fillet_combos",
        "_detect_mesh_transition_evidence",
    ),
)
def test_reconstruction_entrypoint_does_not_reexport_internal_helpers(
    name: str,
) -> None:
    assert not hasattr(general_reconstruction, name)
