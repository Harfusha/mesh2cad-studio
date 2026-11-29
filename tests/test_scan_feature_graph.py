import pytest

pytestmark = pytest.mark.unit


def test_scan_feature_graph_is_source_bound_and_order_independent():
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    primitives = {
        "planar_faces": [
            {"feature_id": "plane_b", "confidence": 0.9, "support_face_indices": [4]},
            {"feature_id": "plane_a", "confidence": 0.8, "support_face_indices": [1]},
        ],
        "cylindrical_patches": [
            {"feature_id": "cylinder_c", "status": "UNCERTAIN", "confidence": 0.3,
             "uncertainty_mm": 0.2, "support_face_indices": [8]},
        ],
        "feature_adjacency": [
            {"source": "plane_b", "target": "cylinder_c", "relation": "ADJACENT_ON_SCAN"},
        ],
    }
    args = {"source_sha256": "a" * 64, "source_hash_basis": "SOURCE_FILE_BYTES",
            "fallback_feature_id": "feat_brep",
            "unknown_regions": [{"status": "UNKNOWN", "reason": "OPEN_BOUNDARY"}]}

    graph = build_scan_feature_graph(primitives, **args)
    reordered = build_scan_feature_graph(
        {key: list(reversed(value)) for key, value in primitives.items()}, **args
    )

    assert graph == reordered
    assert graph["status"] == "PARTIAL"
    assert graph["mode"] == "EVIDENCE_ONLY"
    assert graph["editable_operations"] == []
    assert graph["fallback_feature_id"] == "feat_brep"
    assert graph["unknown_regions"] == args["unknown_regions"]
    assert graph["edges"] == [{
        "source": "scan_feature_cylinder_c",
        "target": "scan_feature_plane_b",
        "relation": "ADJACENT_ON_SCAN",
    }]
    uncertain = next(node for node in graph["nodes"] if node["source_feature_id"] == "cylinder_c")
    assert uncertain["status"] == "UNCERTAIN"
    assert uncertain["source_sha256"] == args["source_sha256"]


def test_scan_feature_graph_does_not_treat_fit_residual_as_uncertainty():
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    graph = build_scan_feature_graph(
        {"planar_faces": [{"feature_id": "plane_a", "fit_residual_mm": 0.12}]},
        source_sha256="a" * 64,
        source_hash_basis="SOURCE_FILE_BYTES",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
    )

    node = graph["nodes"][0]
    assert node["uncertainty_mm"] is None
    assert node["measurements"]["fit_residual_mm"] == 0.12


@pytest.mark.parametrize("source_sha256", ["", "g" * 64, "a" * 63])
def test_scan_feature_graph_rejects_invalid_source_hash(source_sha256):
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    with pytest.raises(ValueError, match="INVALID_SCAN_FEATURE_GRAPH"):
        build_scan_feature_graph({}, source_sha256=source_sha256,
                                 source_hash_basis="SOURCE_FILE_BYTES",
                                 fallback_feature_id="feat_brep", unknown_regions=[])


def test_scan_feature_graph_uses_detected_mesh_adjacency():
    import trimesh

    from scan2cad_recovery.general_reconstruction import detect_geometric_primitives
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)

    graph = build_scan_feature_graph(
        primitives,
        source_sha256="b" * 64,
        source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
    )

    assert len(graph["nodes"]) == 6
    assert graph["edges"]
    assert all(edge["relation"] == "ADJACENT_ON_SCAN" for edge in graph["edges"])
    assert all(edge["source"] != edge["target"] for edge in graph["edges"])


def test_scan_feature_ids_survive_triangle_order_changes():
    import trimesh

    from scan2cad_recovery.general_reconstruction import detect_geometric_primitives
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    reordered_faces = mesh.faces[::-1].copy()
    first = detect_geometric_primitives(mesh.vertices, mesh.faces)
    reordered = detect_geometric_primitives(mesh.vertices, reordered_faces)
    graphs = [
        build_scan_feature_graph(
            primitives,
            source_sha256=source_hash,
            source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
            fallback_feature_id="feat_brep",
            unknown_regions=[],
        )
        for primitives, source_hash in ((first, "c" * 64), (reordered, "d" * 64))
    ]

    assert {node["id"] for node in graphs[0]["nodes"]} == {
        node["id"] for node in graphs[1]["nodes"]
    }


def test_scan_feature_graph_keeps_adjacency_for_small_meshes():
    import numpy as np

    from scan2cad_recovery.general_reconstruction import detect_geometric_primitives
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    vertices = np.asarray([
        [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1],
    ], dtype=np.float64)
    faces = np.asarray([[0, 1, 2], [1, 3, 2], [0, 1, 5], [0, 5, 4]], dtype=np.int64)
    primitives = detect_geometric_primitives(vertices, faces)
    graph = build_scan_feature_graph(
        primitives,
        source_sha256="e" * 64,
        source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
        fallback_feature_id="feat_brep",
        unknown_regions=[{"status": "UNKNOWN", "reason": "OPEN_BOUNDARY"}],
    )

    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1


def test_complete_observed_cylinder_proposes_compilable_operation():
    import numpy as np
    import trimesh

    from scan2cad_recovery.cad_compiler import CadCompiler, CompilerError
    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_cylinder_operation,
    )
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)
    operation = infer_observed_cylinder_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=mesh.is_watertight
    )

    assert operation is not None
    assert operation["operation"] == "CYLINDER"
    assert operation["parameters"]["radius"] == pytest.approx(5.0, abs=0.02)
    assert operation["parameters"]["height"] == pytest.approx(12.0, abs=1e-6)
    assert operation["user_confirmed"] is False
    graph = build_scan_feature_graph(
        primitives,
        source_sha256="f" * 64,
        source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
        editable_operations=[operation],
    )
    assert graph["editable_operations"] == [operation]
    assert any(node["node_kind"] == "CAD_OPERATION" for node in graph["nodes"])
    assert all(edge["relation"] == "SUPPORTS_OPERATION_PARAMETERS"
               for edge in graph["edges"] if edge["target"] == operation["id"])
    cad_ir = {
        "schema_version": 1,
        "units": "mm",
        "features": [operation],
        "result_feature_id": operation["id"],
    }
    compiled = CadCompiler(cad_ir).compile_to_brep().val()

    assert compiled.isValid()
    assert len(compiled.Solids()) == 1
    assert compiled.Volume() == pytest.approx(mesh.volume, rel=0.01)
    bounds = compiled.BoundingBox()
    assert np.allclose(
        [bounds.xlen, bounds.ylen, bounds.zlen], mesh.bounding_box.extents, atol=0.05
    )
    assert infer_observed_cylinder_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=False
    ) is None

    invalid_axis_ir = {
        "schema_version": 1,
        "units": "mm",
        "features": [{
            "id": "bad-cylinder",
            "operation": "CYLINDER",
            "parameters": {"radius": 5.0, "height": 12.0,
                            "origin": [0.0, 0.0, 0.0], "axis_direction": [0.0, 0.0, 0.0]},
        }],
        "result_feature_id": "bad-cylinder",
    }
    with pytest.raises(CompilerError, match="INVALID_CYLINDER_AXIS_ORIGIN"):
        CadCompiler(invalid_axis_ir).compile_to_brep()


def test_arbitrary_reconstruction_keeps_brep_and_emits_compilable_cylinder_graph(tmp_path):
    import json

    import cadquery as cq
    import numpy as np
    import trimesh

    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import HAS_OCP, reconstruct_arbitrary_scan
    if not HAS_OCP:
        pytest.skip("OpenCASCADE / CadQuery required")

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    source = tmp_path / "cylinder.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"

    result = reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph = cad_ir["scan_feature_graph"]
    assert result["candidate_kind"] == "SOLID"
    assert graph["editable_operations"]
    assert graph["fallback_feature_id"] == cad_ir["result_feature"]
    assert cad_ir["features"][0]["operation"] == "GENERAL_BREP_SOLID"

    operation_ir = {
        "schema_version": 1,
        "units": "mm",
        "features": graph["editable_operations"],
        "result_feature_id": graph["editable_operations"][-1]["id"],
    }
    compiled = CadCompiler(operation_ir).compile_to_brep().val()
    fallback = cq.importers.importStep(str(output / "model.step")).val()
    assert compiled.isValid() and fallback.isValid()
    assert compiled.Volume() == pytest.approx(mesh.volume, rel=0.01)
    operation = graph["editable_operations"][0]
    axis = np.asarray(operation["parameters"]["axis_direction"])
    origin = np.asarray(operation["parameters"]["origin"])
    side_centers = mesh.triangles_center[
        np.abs(mesh.face_normals @ axis) < 0.1
    ]
    offsets = side_centers - origin
    radial = offsets - np.outer(offsets @ axis, axis)
    assert (
        np.max(np.abs(np.linalg.norm(radial, axis=1) - operation["parameters"]["radius"]))
        <= operation["fit_tolerance_mm"]
    )


def test_closed_observed_hollow_cylinder_proposes_cut_and_step_roundtrips(tmp_path):
    import copy

    import trimesh

    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_hollow_cylinder_operations,
    )
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    mesh = trimesh.creation.annulus(r_min=2.0, r_max=5.0, height=12.0, sections=48)
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)
    operations = infer_observed_hollow_cylinder_operations(
        mesh.vertices, mesh.faces, primitives, source_is_closed=mesh.is_watertight
    )

    assert [operation["operation"] for operation in operations] == [
        "CYLINDER", "CYLINDER", "CUT"
    ]
    assert operations[-1]["depends_on"] == [operations[0]["id"], operations[1]["id"]]
    assert operations[-1]["target"] == operations[0]["id"]
    assert operations[-1]["tool"] == operations[1]["id"]
    assert all(operation["user_confirmed"] is False for operation in operations)

    graph = build_scan_feature_graph(
        primitives,
        source_sha256="1" * 64,
        source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
        editable_operations=operations,
    )
    cad_ir = {
        "schema_version": 1,
        "units": "mm",
        "features": operations,
        "result_feature_id": operations[-1]["id"],
    }
    compiler = CadCompiler(cad_ir)
    compiled = compiler.compile_to_brep().val()
    assert compiled.isValid()
    assert len(compiled.Solids()) == 1
    assert compiled.Volume() == pytest.approx(mesh.volume, rel=0.01)
    report = compiler.export_all(tmp_path / "hollow")
    assert report["step_roundtrip_valid"] is True
    assert graph["fallback_feature_id"] == "feat_brep"

    incomplete = copy.deepcopy(primitives)
    incomplete["planar_faces"].pop()
    assert infer_observed_hollow_cylinder_operations(
        mesh.vertices, mesh.faces, incomplete, source_is_closed=True
    ) is None
    assert infer_observed_hollow_cylinder_operations(
        mesh.vertices, mesh.faces, primitives, source_is_closed=False
    ) is None


def test_hollow_cylinder_reconstruction_keeps_brep_fallback_and_emits_operation_graph(tmp_path):
    import json

    import cadquery as cq
    import pytest
    import trimesh

    from scan2cad_recovery.general_reconstruction import HAS_OCP, reconstruct_arbitrary_scan
    if not HAS_OCP:
        pytest.skip("OpenCASCADE / CadQuery required")

    mesh = trimesh.creation.annulus(r_min=2.0, r_max=5.0, height=12.0, sections=48)
    source = tmp_path / "hollow-cylinder.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"

    result = reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph = cad_ir["scan_feature_graph"]

    assert result["candidate_kind"] == "SOLID"
    assert cad_ir["features"][0]["operation"] == "GENERAL_BREP_SOLID"
    assert graph["fallback_feature_id"] == cad_ir["result_feature"]
    assert [operation["operation"] for operation in graph["editable_operations"]] == [
        "CYLINDER", "CYLINDER", "CUT"
    ]
    fallback = cq.importers.importStep(str(output / "model.step")).val()
    assert fallback.isValid()
    assert fallback.Volume() == pytest.approx(mesh.volume, rel=0.01)


def test_complete_observed_rectangular_prism_proposes_compilable_extrusion():
    import numpy as np
    import trimesh

    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_rectangular_prism_operation,
    )
    from scan2cad_recovery.geometry_evidence import build_scan_feature_graph

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces)
    operation = infer_observed_rectangular_prism_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=mesh.is_watertight
    )

    assert operation is not None
    assert operation["operation"] == "EXTRUDED_RECTANGLE"
    assert operation["parameters"]["length"] == pytest.approx(10.0)
    assert operation["parameters"]["width"] == pytest.approx(8.0)
    assert operation["parameters"]["height"] == pytest.approx(6.0)
    assert operation["user_confirmed"] is False
    graph = build_scan_feature_graph(
        primitives,
        source_sha256="e" * 64,
        source_hash_basis="RECONSTRUCTED_MESH_ARRAYS",
        fallback_feature_id="feat_brep",
        unknown_regions=[],
        editable_operations=[operation],
    )
    operation_node = next(node for node in graph["nodes"] if node["id"] == operation["id"])
    assert operation_node["source_sha256"] == graph["source_sha256"]
    assert operation_node["source_feature_ids"] == operation["source_feature_ids"]
    compiled = CadCompiler({
        "schema_version": 1,
        "units": "mm",
        "features": [operation],
        "result_feature_id": operation["id"],
    }).compile_to_brep().val()
    assert compiled.isValid()
    assert len(compiled.Solids()) == 1
    assert compiled.Volume() == pytest.approx(mesh.volume)
    assert np.allclose(
        [compiled.BoundingBox().xlen, compiled.BoundingBox().ylen,
         compiled.BoundingBox().zlen],
        mesh.bounding_box.extents,
    )

    incomplete = {**primitives, "planar_faces": primitives["planar_faces"][:-1]}
    assert infer_observed_rectangular_prism_operation(
        mesh.vertices, mesh.faces, incomplete, source_is_closed=True
    ) is None
    assert infer_observed_rectangular_prism_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=False
    ) is None
    reordered = {**primitives, "planar_faces": list(reversed(primitives["planar_faces"]))}
    assert infer_observed_rectangular_prism_operation(
        mesh.vertices, mesh.faces, reordered, source_is_closed=True
    )["id"] == operation["id"]
    rotated = mesh.copy()
    rotated.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 4, [0, 0, 1]))
    rotated_primitives = detect_geometric_primitives(rotated.vertices, rotated.faces)
    assert infer_observed_rectangular_prism_operation(
        rotated.vertices, rotated.faces, rotated_primitives, source_is_closed=True
    ) is None


def test_arbitrary_reconstruction_keeps_brep_and_emits_rectangular_extrusion_graph(tmp_path):
    import json

    import cadquery as cq
    import trimesh

    from scan2cad_recovery.general_reconstruction import HAS_OCP, reconstruct_arbitrary_scan
    if not HAS_OCP:
        pytest.skip("OpenCASCADE / CadQuery required")

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    vertices, faces = trimesh.remesh.subdivide(mesh.vertices, mesh.faces)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    source = tmp_path / "rectangular-prism.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"

    result = reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph = cad_ir["scan_feature_graph"]

    assert result["candidate_kind"] == "SOLID"
    assert cad_ir["features"][0]["operation"] == "GENERAL_BREP_SOLID"
    assert [operation["operation"] for operation in graph["editable_operations"]] == [
        "EXTRUDED_RECTANGLE"
    ]
    fallback = cq.importers.importStep(str(output / "model.step")).val()
    assert fallback.isValid()
    assert fallback.Volume() == pytest.approx(mesh.volume, rel=0.01)


def test_observed_rectangular_prism_hole_emits_compilable_operation_chain(tmp_path):
    import hashlib
    import json

    import numpy as np
    import trimesh

    import cadquery as cq
    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        HAS_OCP,
        detect_geometric_primitives,
        infer_observed_rectangular_prism_operations,
        reconstruct_arbitrary_scan,
    )

    cad_shape = cq.Workplane("XY").box(20.0, 15.0, 5.0).faces(">Z").workplane().hole(3.0).val()
    vertices, faces = cad_shape.tessellate(0.05, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces),
        process=True,
    )
    vertices, faces = trimesh.remesh.subdivide(mesh.vertices, mesh.faces)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    assert mesh.is_watertight
    primitives = detect_geometric_primitives(
        mesh.vertices, mesh.faces, _planar_patch_cache=[]
    )
    operations = infer_observed_rectangular_prism_operations(
        mesh.vertices, mesh.faces, primitives, source_is_closed=True
    )
    reordered = {
        **primitives,
        "planar_faces": list(reversed(primitives["planar_faces"])),
        "cylindrical_patches": list(reversed(primitives["cylindrical_patches"])),
        "holes": list(reversed(primitives["holes"])),
    }
    reordered_operations = infer_observed_rectangular_prism_operations(
        mesh.vertices, mesh.faces, reordered, source_is_closed=True
    )

    assert [operation["operation"] for operation in operations] == [
        "EXTRUDED_RECTANGLE", "HOLE_PATTERN"
    ]
    assert [operation["id"] for operation in reordered_operations] == [
        operation["id"] for operation in operations
    ]
    assert operations[1]["depends_on"] == [operations[0]["id"]]
    assert operations[1]["user_confirmed"] is False
    compiled = CadCompiler({
        "schema_version": 1,
        "units": "mm",
        "features": operations,
        "result_feature_id": operations[-1]["id"],
    }).compile_to_brep().val()
    assert compiled.isValid()
    assert len(compiled.Solids()) == 1
    assert compiled.Volume() == pytest.approx(cad_shape.Volume(), rel=0.02)

    source = tmp_path / "prism-with-hole.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"
    result = reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph = cad_ir["scan_feature_graph"]
    source_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()

    assert HAS_OCP
    assert result["candidate_kind"] == "SOLID"
    assert cad_ir["features"][0]["operation"] == "GENERAL_BREP_SOLID"
    assert [operation["operation"] for operation in graph["editable_operations"]] == [
        "EXTRUDED_RECTANGLE", "HOLE_PATTERN"
    ]
    assert graph["source_sha256"] == source_sha256
    assert all(node["source_sha256"] == source_sha256
               for node in graph["nodes"] if node.get("node_kind") == "CAD_OPERATION")
    uncertain_hole = {
        **primitives,
        "holes": [{**primitives["holes"][0], "confidence": 0.94}],
    }
    assert infer_observed_rectangular_prism_operations(
        mesh.vertices, mesh.faces, uncertain_hole, source_is_closed=True
    ) is None


def test_observed_rectangular_prism_blind_hole_records_measured_depth():
    import numpy as np
    import trimesh

    import cadquery as cq
    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_rectangular_prism_operations,
    )

    cad_shape = cq.Workplane("XY").box(20.0, 15.0, 5.0).faces(">Z").workplane().hole(3.0, depth=2.0).val()
    vertices, faces = cad_shape.tessellate(0.05, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces),
        process=True,
    )
    vertices, faces = trimesh.remesh.subdivide(mesh.vertices, mesh.faces)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    primitives = detect_geometric_primitives(
        mesh.vertices, mesh.faces, _planar_patch_cache=[]
    )
    operations = infer_observed_rectangular_prism_operations(
        mesh.vertices, mesh.faces, primitives, source_is_closed=True
    )

    assert [operation["operation"] for operation in operations] == [
        "EXTRUDED_RECTANGLE", "HOLE_PATTERN"
    ]
    assert operations[1]["depth_mode"] == "BLIND"
    assert operations[1]["depth"] == pytest.approx(2.0, abs=0.15)
    assert operations[1]["source_feature_ids"]
    assert all(isinstance(feature_id, str) and feature_id
               for feature_id in operations[1]["source_feature_ids"])
    compiled = CadCompiler({
        "schema_version": 1,
        "units": "mm",
        "features": operations,
        "result_feature_id": operations[-1]["id"],
    }).compile_to_brep().val()
    assert compiled.isValid()
    assert compiled.Volume() == pytest.approx(cad_shape.Volume(), rel=0.03)


def test_complete_observed_rectangular_pocket_proposes_compilable_feature_chain(tmp_path):
    import hashlib
    import json
    import numpy as np
    import trimesh
    import cadquery as cq

    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_rectangular_pocket_operations,
    )

    cad_shape = (cq.Workplane("XY").box(20.0, 15.0, 5.0).faces(">Z").workplane()
                 .rect(5.0, 4.0).cutBlind(-2.0).val().translate((3.0, -2.0, 8.0)))
    vertices, faces = cad_shape.tessellate(0.05, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces),
        process=True,
    )
    vertices, faces = trimesh.remesh.subdivide(mesh.vertices, mesh.faces)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces, _planar_patch_cache=[])

    operations = infer_observed_rectangular_pocket_operations(
        mesh.vertices, mesh.faces, primitives, source_is_closed=mesh.is_watertight,
    )

    assert [operation["operation"] for operation in operations] == ["EXTRUDED_RECTANGLE", "POCKET"]
    assert operations[1]["parameters"] == {"length": pytest.approx(5.0), "width": pytest.approx(4.0), "depth": pytest.approx(2.0), "face": ">Z"}
    assert operations[1]["depends_on"] == [operations[0]["id"]]
    assert operations[1]["user_confirmed"] is False
    compiled = CadCompiler({
        "schema_version": 1, "units": "mm", "features": operations,
        "result_feature_id": operations[-1]["id"],
    }).compile_to_brep().val()
    assert compiled.isValid()
    assert len(compiled.Solids()) == 1
    assert compiled.Volume() == pytest.approx(cad_shape.Volume(), rel=1e-6)
    assert [compiled.BoundingBox().xmin, compiled.BoundingBox().ymin, compiled.BoundingBox().zmin] == pytest.approx(
        [mesh.bounds[0, 0], mesh.bounds[0, 1], mesh.bounds[0, 2]], abs=0.06,
    )

    from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan
    source = tmp_path / "box-with-pocket.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"
    reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph_operations = cad_ir["scan_feature_graph"]["editable_operations"]
    assert [operation["operation"] for operation in graph_operations] == [
        "EXTRUDED_RECTANGLE", "POCKET"
    ]
    assert cad_ir["scan_feature_graph"]["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert all(operation["user_confirmed"] is False and operation["parameters_locked"] is False
               for operation in graph_operations)

    assert infer_observed_rectangular_pocket_operations(
        mesh.vertices, mesh.faces, primitives, source_is_closed=False,
    ) is None
    off_center = cq.Workplane("XY").box(20.0, 15.0, 5.0).faces(">Z").workplane().center(1.0, 0.0).rect(5.0, 4.0).cutBlind(-2.0).val()
    vertices, faces = off_center.tessellate(0.05, 0.1)
    off_mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces), process=True,
    )
    off_primitives = detect_geometric_primitives(off_mesh.vertices, off_mesh.faces, _planar_patch_cache=[])
    assert infer_observed_rectangular_pocket_operations(
        off_mesh.vertices, off_mesh.faces, off_primitives, source_is_closed=off_mesh.is_watertight,
    ) is None


def test_complete_observed_stepped_rotational_mesh_proposes_compilable_revolve():
    import numpy as np
    import trimesh
    import cadquery as cq

    from scan2cad_recovery.cad_compiler import CadCompiler
    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_revolve_operation,
    )

    cad_shape = (
        cq.Workplane("XY").circle(5.0).extrude(6.0)
        .union(cq.Workplane("XY").workplane(offset=6.0).circle(3.0).extrude(6.0))
        .val()
    )
    vertices, faces = cad_shape.tessellate(0.05, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces),
        process=True,
    )
    vertices, faces = trimesh.remesh.subdivide(mesh.vertices, mesh.faces)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces, _planar_patch_cache=[])

    operation = infer_observed_revolve_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=mesh.is_watertight
    )

    assert operation is not None
    assert operation["operation"] == "REVOLVE"
    assert np.allclose(
        operation["parameters"]["profile"],
        [[0.0, 0.0], [5.0, 0.0], [5.0, 6.0], [3.0, 6.0], [3.0, 12.0], [0.0, 12.0]],
        atol=0.08,
    )
    assert operation["user_confirmed"] is False
    assert operation["parameters_locked"] is False
    reordered_mesh = trimesh.Trimesh(
        vertices=mesh.vertices.copy(), faces=mesh.faces[::-1].copy(), process=False
    )
    reordered_primitives = detect_geometric_primitives(
        reordered_mesh.vertices, reordered_mesh.faces, _planar_patch_cache=[]
    )
    reordered_operation = infer_observed_revolve_operation(
        reordered_mesh.vertices, reordered_mesh.faces, reordered_primitives,
        source_is_closed=reordered_mesh.is_watertight,
    )
    assert reordered_operation is not None
    assert reordered_operation["id"] == operation["id"]
    compiled = CadCompiler({
        "schema_version": 1,
        "units": "mm",
        "features": [operation],
        "result_feature_id": operation["id"],
    }).compile_to_brep().val()
    assert compiled.isValid()
    assert len(compiled.Solids()) == 1
    assert compiled.Volume() == pytest.approx(204.0 * np.pi, rel=0.02)
    bounds = compiled.BoundingBox()
    assert [bounds.xlen, bounds.ylen, bounds.zlen] == pytest.approx(
        [10.0, 10.0, 12.0], abs=0.08
    )

    assert infer_observed_revolve_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=False
    ) is None

    incomplete = {**primitives, "planar_faces": primitives["planar_faces"][:-1]}
    assert infer_observed_revolve_operation(
        mesh.vertices, mesh.faces, incomplete, source_is_closed=True
    ) is None
    misaligned = {
        **primitives,
        "cylindrical_patches": [
            {**primitives["cylindrical_patches"][0], "axis_direction": [1.0, 0.0, 0.0]},
            *primitives["cylindrical_patches"][1:],
        ],
    }
    assert infer_observed_revolve_operation(
        mesh.vertices, mesh.faces, misaligned, source_is_closed=True
    ) is None


def test_stepped_revolve_rejects_radius_residual_above_fit_budget():
    import numpy as np
    import trimesh
    import cadquery as cq

    from scan2cad_recovery.general_reconstruction import (
        detect_geometric_primitives,
        infer_observed_revolve_operation,
    )

    shape = (
        cq.Workplane("XY").circle(5.0).extrude(6.0)
        .union(cq.Workplane("XY").workplane(offset=6.0).circle(3.0).extrude(6.0))
        .val()
    )
    vertices, faces = shape.tessellate(0.05, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces), process=True,
    )
    vertices, faces = trimesh.remesh.subdivide(mesh.vertices, mesh.faces)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    primitives = detect_geometric_primitives(mesh.vertices, mesh.faces, _planar_patch_cache=[])
    cylinder = primitives["cylindrical_patches"][0]
    cylinder["radius_mm"] += 0.02
    cylinder["fit_tolerance_mm"] = 0.001
    cylinder["fit_residual_mm"] = 0.0

    assert infer_observed_revolve_operation(
        mesh.vertices, mesh.faces, primitives, source_is_closed=mesh.is_watertight
    ) is None


def test_arbitrary_reconstruction_keeps_brep_and_emits_revolve_graph(tmp_path):
    import hashlib
    import json
    import numpy as np
    import trimesh
    import cadquery as cq

    from scan2cad_recovery.general_reconstruction import HAS_OCP, reconstruct_arbitrary_scan
    if not HAS_OCP:
        pytest.skip("OpenCascade / CadQuery required")

    cad_shape = (
        cq.Workplane("XY").circle(5.0).extrude(6.0)
        .union(cq.Workplane("XY").workplane(offset=6.0).circle(3.0).extrude(6.0))
        .val()
    )
    vertices, faces = cad_shape.tessellate(0.05, 0.1)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces),
        process=True,
    )
    source = tmp_path / "stepped-shaft.stl"
    source.write_bytes(mesh.export(file_type="stl"))
    output = tmp_path / "candidate"
    result = reconstruct_arbitrary_scan(source, output)
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    graph = cad_ir["scan_feature_graph"]
    operations = graph["editable_operations"]

    assert result["candidate_kind"] == "SOLID"
    assert cad_ir["features"][0]["operation"] == "GENERAL_BREP_SOLID"
    assert [operation["operation"] for operation in operations] == ["REVOLVE"]
    assert graph["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert operations[0]["source_feature_ids"]
    assert all(node["source_sha256"] == graph["source_sha256"]
               for node in graph["nodes"] if node.get("node_kind") == "CAD_OPERATION")
