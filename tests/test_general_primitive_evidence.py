from __future__ import annotations

import pytest
import numpy as np

pytestmark = pytest.mark.unit

trimesh = pytest.importorskip("trimesh")

from scan2cad_recovery.general_reconstruction import detect_geometric_primitives
from scan2cad_recovery.geometry_evidence import (
    build_geometry_evidence,
    build_scan_feature_graph,
)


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
    assert primitives["fillets"] == []
    assert primitives["grooves"] == []
    circle = circles[0]
    assert circle["status"] == "PROPOSED"
    assert circle["fit_basis"] == "SEGMENTED_CYLINDRICAL_MESH_PATCH_CROSS_SECTION"
    assert circle["support_face_indices"]
    assert circle["fit_residual_mm"] <= circle["fit_tolerance_mm"]

    inferred_circle = next(
        item
        for item in evidence["inferred_regions"]
        if item["kind"] == "CIRCULAR_PATCH"
    )
    assert inferred_circle["feature_id"] == circle["feature_id"]
    assert inferred_circle["support_face_indices"] == circle["support_face_indices"]
    assert inferred_circle["basis"] == circle["fit_basis"]
    assert not any(
        item["kind"] == "HOLE_FEATURE" for item in evidence["inferred_regions"]
    )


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
    inferred_holes = [
        item for item in evidence["inferred_regions"] if item["kind"] == "HOLE_FEATURE"
    ]
    assert len(inferred_holes) == 1
    assert inferred_holes[0]["feature_id"] == holes[0]["feature_id"]
    assert inferred_holes[0]["support_face_indices"] == holes[0]["support_face_indices"]

    reversed_mesh = mesh.copy()
    reversed_mesh.invert()
    reversed_primitives = detect_geometric_primitives(
        reversed_mesh.vertices, reversed_mesh.faces
    )
    assert reversed_primitives["holes"] == []

    side_faces = mesh.faces[np.abs(mesh.face_normals[:, 2]) < 0.5]
    open_cylinders = trimesh.Trimesh(
        vertices=mesh.vertices, faces=side_faces, process=False
    )
    assert not open_cylinders.is_watertight
    open_primitives = detect_geometric_primitives(
        open_cylinders.vertices, open_cylinders.faces
    )
    assert open_primitives["holes"] == []
    assert open_primitives["fillets"] == []
    assert open_primitives["grooves"] == []


def _extruded_rounded_profile(
    *,
    groove: bool,
    segments: int = 12,
    arc_degrees: float = 90.0,
    radial_perturbation: float = 0.0,
    groove_concave: bool = True,
):
    radius = 2.0
    if groove:
        groove_direction = -1.0 if groove_concave else 1.0
        arc = [
            (
                10.0 + radius * np.cos(angle),
                20.0 + groove_direction * radius * np.sin(angle),
            )
            for angle in np.linspace(0.0, np.pi, segments + 1)
        ]
        profile = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), *arc, (0.0, 20.0)]
    else:
        arc = [
            (
                18.0
                + radius
                * (1.0 + radial_perturbation * np.sin(2.0 * angle))
                * np.cos(angle),
                18.0
                + radius
                * (1.0 + radial_perturbation * np.sin(2.0 * angle))
                * np.sin(angle),
            )
            for angle in np.linspace(0.0, np.radians(arc_degrees), segments + 1)
        ]
        profile = [(0.0, 0.0), (20.0, 0.0), *arc, (0.0, 20.0)]

    count = len(profile)
    vertices = [[x, y, z] for z in (0.0, 8.0) for x, y in profile]
    vertices.extend(
        [
            [
                float(np.mean([point[0] for point in profile])),
                float(np.mean([point[1] for point in profile])),
                z,
            ]
            for z in (0.0, 8.0)
        ]
    )
    bottom_center, top_center = 2 * count, 2 * count + 1
    faces = []
    for index in range(count):
        next_index = (index + 1) % count
        faces.extend(
            [
                [index, next_index, count + next_index],
                [index, count + next_index, count + index],
                [bottom_center, next_index, index],
                [top_center, count + index, count + next_index],
            ]
        )
    return trimesh.Trimesh(
        vertices=np.asarray(vertices), faces=np.asarray(faces), process=False
    )


@pytest.mark.parametrize(("groove", "key"), [(False, "fillets"), (True, "grooves")])
def test_swept_round_profiles_emit_supported_reviewable_evidence(groove, key):
    mesh = _extruded_rounded_profile(groove=groove)

    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)
    candidates = primitives[key]

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["status"] == "PROPOSED"
    assert candidate["support_face_indices"]
    assert all(
        0 <= index < len(mesh.faces) for index in candidate["support_face_indices"]
    )
    transition_normals = np.round(
        mesh.face_normals[candidate["support_face_indices"]], 2
    )
    assert len(np.unique(transition_normals, axis=0)) >= 6
    assert candidate["fit_residual_mm"] <= candidate["fit_tolerance_mm"]
    assert candidate["radius_mm"] == pytest.approx(2.0, abs=0.1)
    assert np.isfinite(candidate["uncertainty_mm"])

    evidence = build_geometry_evidence(
        triangle_count=len(mesh.faces),
        surface_representation="TRIANGULATED_FALLBACK",
        unknown_regions=[],
        primitives=primitives,
    )
    inferred = next(
        item
        for item in evidence["inferred_regions"]
        if item["feature_id"] == candidate["feature_id"]
    )
    assert inferred["support_face_indices"] == candidate["support_face_indices"]
    assert inferred["status"] == "PROPOSED"
    assert (
        inferred["uncertainty_basis"]
        == "MESH_PROFILE_RADIUS_COVARIANCE_HEURISTIC_NOT_METROLOGY"
    )
    graph = build_scan_feature_graph(
        primitives,
        source_sha256="a" * 64,
        source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
        fallback_feature_id="mesh_candidate",
        unknown_regions=[],
    )
    assert graph["source_sha256"] == "a" * 64
    assert graph["editable_operations"] == []
    observed = next(
        node
        for node in graph["nodes"]
        if node["source_feature_id"] == candidate["feature_id"]
    )
    assert observed["geometry_kind"] == (
        "FILLET_CANDIDATE" if key == "fillets" else "GROOVE_CANDIDATE"
    )
    assert observed["source_sha256"] == graph["source_sha256"]
    assert observed["support_face_indices"] == candidate["support_face_indices"]
    reordered = detect_geometric_primitives(mesh.vertices, mesh.faces[::-1].copy())
    assert [item["feature_id"] for item in reordered[key]] == [candidate["feature_id"]]
    reversed_winding = mesh.copy()
    reversed_winding.invert()
    reversed_primitives = detect_geometric_primitives(
        reversed_winding.vertices, reversed_winding.faces
    )
    assert [item["feature_id"] for item in reversed_primitives[key]] == [
        candidate["feature_id"]
    ]
    side_faces = mesh.faces[np.arange(len(mesh.faces)) % 4 < 2]
    open_mesh = trimesh.Trimesh(vertices=mesh.vertices, faces=side_faces, process=False)
    assert not open_mesh.is_watertight
    open_primitives = detect_geometric_primitives(open_mesh.vertices, open_mesh.faces)
    assert open_primitives["fillets"] == []
    assert open_primitives["grooves"] == []


def test_faceted_round_transition_survives_planar_fit_tolerance():
    mesh = _extruded_rounded_profile(groove=False, segments=6)

    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)

    assert len(primitives["fillets"]) == 1
    assert primitives["fillets"][0]["radius_mm"] == pytest.approx(2.0, abs=0.1)


def test_convex_round_bead_is_not_mislabeled_as_a_concave_groove():
    mesh = _extruded_rounded_profile(groove=True, groove_concave=False)

    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)

    assert primitives["grooves"] == []


@pytest.mark.parametrize(
    ("arc_degrees", "radial_perturbation"),
    [(30.0, 0.0), (60.0, 0.0), (69.0, 0.0), (89.9, 0.0), (90.0, 0.3)],
)
def test_partial_or_out_of_tolerance_rounding_is_not_proposed(
    arc_degrees, radial_perturbation
):
    mesh = _extruded_rounded_profile(
        groove=False,
        segments=12,
        arc_degrees=arc_degrees,
        radial_perturbation=radial_perturbation,
    )

    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)

    assert all(
        item["status"] != "PROPOSED"
        for item in primitives["fillets"] + primitives["grooves"]
    )


def test_fully_covered_rounded_prism_proposes_unconfirmed_fillet_operation(tmp_path):
    import hashlib
    import json
    import trimesh

    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        HAS_OCP,
        reconstruct_arbitrary_scan,
    )

    if not HAS_OCP:
        pytest.skip("OpenCASCADE / CadQuery required")

    mesh = _extruded_rounded_profile(groove=False)
    source = tmp_path / "rounded_prism.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"

    result = reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph = cad_ir["scan_feature_graph"]

    assert result["candidate_kind"] == "SOLID"
    operations = graph["editable_operations"]
    assert [item["operation"] for item in operations] == [
        "EXTRUDED_RECTANGLE",
        "FILLET",
    ]
    assert operations[-1]["user_confirmed"] is False
    assert operations[-1]["parameters_locked"] is False
    assert operations[-1]["source_feature_ids"]
    assert graph["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert cad_ir["features"][0]["operation"] == "GENERAL_BREP_SOLID"
    mesh = trimesh.load(source, force="mesh", process=False)
    compiled = (
        CadCompiler(
            {
                "schema_version": 1,
                "units": "mm",
                "features": operations,
                "result_feature_id": operations[-1]["id"],
            }
        )
        .compile_to_brep()
        .val()
    )
    assert compiled.isValid()
    assert compiled.Volume() == pytest.approx(mesh.volume, rel=0.01)
