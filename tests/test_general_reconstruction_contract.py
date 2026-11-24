from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_mesh_conditioning_facade_exports_same_public_symbols():
    from scan2cad_recovery import general_reconstruction
    from scan2cad_recovery.reconstruction import mesh_conditioning

    for name in (
        'GeneralReconstructionError',
        'open_boundary_envelopes',
        '_count_face_components',
        '_mesh_vertex_feature_weights',
        '_simplify_mesh_pymeshlab',
        'reduce_triangle_mesh',
    ):
        assert getattr(general_reconstruction, name) is getattr(mesh_conditioning, name)


def test_geometric_evidence_facade_exports_same_public_symbols():
    from scan2cad_recovery import general_reconstruction
    from scan2cad_recovery.reconstruction import geometric_evidence

    for name in (
        'detect_geometric_primitives',
        '_detect_pockets_evidence',
        '_detect_hole_fillet_combos',
        '_detect_mesh_transition_evidence',
    ):
        assert getattr(general_reconstruction, name) is getattr(geometric_evidence, name)
