from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def test_automatic_tolerance_rejects_coordinate_precision_coarser_than_fit_budget():
    from scan2cad_recovery.general_reconstruction import (
        GeneralReconstructionError,
        _automatic_planar_patch_tolerance,
        detect_geometric_primitives,
    )

    vertices = np.asarray([
        [1e14, 1e14, 1e14], [1e14 + 1.0, 1e14, 1e14],
        [1e14, 1e14 + 1.0, 1e14], [1e14 + 1.0, 1e14 + 1.0, 1e14],
    ])
    faces = np.asarray([[0, 1, 2], [1, 3, 2]], dtype=np.int64)

    with pytest.raises(
        GeneralReconstructionError,
        match="COORDINATE_PRECISION_EXCEEDS_FIT_TOLERANCE",
    ):
        detect_geometric_primitives(vertices, faces)

    representable = vertices - 1e14 + 1e12
    tolerance = _automatic_planar_patch_tolerance(representable, faces)
    assert np.spacing(1e12) < tolerance


def test_tolerance_policy_covers_heterogeneous_meshes_across_mm_scales():
    import trimesh

    from scan2cad_recovery.general_reconstruction import _automatic_planar_patch_tolerance

    create = trimesh.creation
    meshes = [
        create.box(extents=(40, 20, 0.5)),
        create.box(extents=(10, 8, 6)),
        create.box(extents=(1, 20, 10)),
        create.box(extents=(10, 8, 6)),
        create.cylinder(radius=1, height=8, sections=12),
        create.cylinder(radius=10, height=2, sections=32),
        create.cone(radius=3, height=10, sections=12),
        create.cone(radius=20, height=2, sections=48),
        create.annulus(r_min=4.9, r_max=5, height=10, sections=24),
        create.annulus(r_min=2, r_max=8, height=2, sections=64),
        create.capsule(height=10, radius=2),
        create.icosphere(subdivisions=1, radius=5),
        create.icosphere(subdivisions=3, radius=1),
        create.uv_sphere(radius=8, count=[16, 8]),
        create.torus(major_radius=8, minor_radius=1),
    ]
    meshes[3].apply_transform(trimesh.transformations.rotation_matrix(np.pi / 5, [1, 2, 3]))
    scales = (0.01, 0.1, 1.0, 10.0, 25.4)

    assert len(meshes) == 15
    for index, mesh in enumerate(meshes):
        vertices = np.asarray(mesh.vertices, dtype=np.float64) * scales[index % len(scales)]
        vertices += [1000.0, -2000.0, 3000.0]
        faces = np.asarray(mesh.faces, dtype=np.int64)
        tolerance = _automatic_planar_patch_tolerance(vertices, faces)
        edge_lengths = np.linalg.norm(
            vertices[faces[:, [1, 2, 0]]] - vertices[faces], axis=2
        ).reshape(-1)
        diagonal = float(np.linalg.norm(np.ptp(vertices, axis=0)))
        expected_cap = min(0.25, diagonal * 0.002, float(np.median(edge_lengths)) * 1.5)

        assert np.isfinite(tolerance) and tolerance > 0
        assert tolerance <= expected_cap + np.finfo(np.float64).eps * 16
        assert _automatic_planar_patch_tolerance(vertices, faces[::-1]) == pytest.approx(tolerance)
