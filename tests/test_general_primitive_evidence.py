from __future__ import annotations

import pytest
import numpy as np
pytestmark = pytest.mark.unit

trimesh = pytest.importorskip("trimesh")

from scan2cad_recovery.general_reconstruction import detect_geometric_primitives
from scan2cad_recovery.geometry_evidence import build_geometry_evidence


def test_cylindrical_mesh_segment_emits_supported_circle_evidence():
    mesh = trimesh.creation.cylinder(radius=5.0, height=10.0, sections=64)

    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)
    evidence = build_geometry_evidence(
        triangle_count=len(mesh.faces),
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[],
        primitives=primitives,
    )

    circles = primitives["circular_patches"]
    assert circles
    circle = circles[0]
    assert circle["status"] == "PROPOSED"
    assert circle["fit_basis"] == "SEGMENTED_CYLINDRICAL_MESH_PATCH_CROSS_SECTION"
    assert circle["support_face_indices"]
    assert circle["fit_residual_mm"] <= circle["fit_tolerance_mm"]

    inferred_circle = next(
        item for item in evidence["inferred_regions"] if item["kind"] == "CIRCULAR_PATCH"
    )
    assert inferred_circle["feature_id"] == circle["feature_id"]
    assert inferred_circle["support_face_indices"] == circle["support_face_indices"]
    assert inferred_circle["basis"] == circle["fit_basis"]
    assert not any(item["kind"] == "HOLE_FEATURE" for item in evidence["inferred_regions"])


def test_closed_oriented_annulus_marks_only_inward_cylinder_as_hole_candidate():
    mesh = trimesh.creation.annulus(r_min=2.0, r_max=5.0, height=10.0, sections=64)

    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)

    holes = primitives.get("holes", [])
    assert len(holes) == 1
    assert holes[0]["status"] == "PROPOSED"
    assert holes[0]["radius_mm"] == pytest.approx(2.0, abs=0.01)
    assert holes[0]["support_face_indices"]

    evidence = build_geometry_evidence(
        triangle_count=len(mesh.faces),
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[],
        primitives=primitives,
    )
    inferred_holes = [item for item in evidence["inferred_regions"] if item["kind"] == "HOLE_FEATURE"]
    assert len(inferred_holes) == 1
    assert inferred_holes[0]["feature_id"] == holes[0]["feature_id"]
    assert inferred_holes[0]["support_face_indices"] == holes[0]["support_face_indices"]

    reversed_mesh = mesh.copy()
    reversed_mesh.invert()
    reversed_primitives = detect_geometric_primitives(reversed_mesh.vertices, reversed_mesh.faces)
    assert reversed_primitives["holes"] == []

    side_faces = mesh.faces[np.abs(mesh.face_normals[:, 2]) < 0.5]
    open_cylinders = trimesh.Trimesh(vertices=mesh.vertices, faces=side_faces, process=False)
    assert not open_cylinders.is_watertight
    open_primitives = detect_geometric_primitives(open_cylinders.vertices, open_cylinders.faces)
    assert open_primitives["holes"] == []
