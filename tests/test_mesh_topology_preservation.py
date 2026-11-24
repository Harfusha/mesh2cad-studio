from __future__ import annotations

import numpy as np
import trimesh
import pytest
from pathlib import Path

from scan2cad_recovery import general_reconstruction as reconstruction
from scan2cad_recovery import gpu_implicit
from scan2cad_recovery.reconstruction import mesh_conditioning
pytestmark = pytest.mark.unit


def test_dense_mesh_reducer_uses_mesh_decimator_and_rejects_topology_loss(monkeypatch):
    reducer = getattr(reconstruction, "reduce_triangle_mesh", None)
    assert callable(reducer), "dense meshes need a topology-aware reducer"

    source = trimesh.creation.icosphere(subdivisions=2)
    expected = trimesh.creation.icosphere(subdivisions=1)
    calls = []

    def simplify(vertices, faces, max_faces):
        calls.append(max_faces)
        return expected.vertices.copy(), expected.faces.copy()

    monkeypatch.setattr(mesh_conditioning, "_simplify_mesh_pymeshlab", simplify)
    vertices, faces = reducer(source.vertices, source.faces, max_faces=len(expected.faces))

    assert calls == [len(expected.faces)]
    assert len(faces) == len(expected.faces)
    assert len(vertices) == len(expected.vertices)
    assert trimesh.Trimesh(vertices=vertices, faces=faces, process=False).is_watertight


def test_dense_mesh_reducer_fails_closed_if_decimator_breaks_closed_shell(monkeypatch):
    reducer = getattr(reconstruction, "reduce_triangle_mesh", None)
    assert callable(reducer), "dense meshes need a topology-aware reducer"

    source = trimesh.creation.icosphere(subdivisions=2)
    opened = trimesh.creation.icosphere(subdivisions=1)
    mask = np.ones(len(opened.faces), dtype=bool)
    mask[-1] = False
    opened.update_faces(mask)

    def simplify(vertices, faces, max_faces):
        return opened.vertices.copy(), opened.faces.copy()

    monkeypatch.setattr(mesh_conditioning, "_simplify_mesh_pymeshlab", simplify)
    try:
        reducer(source.vertices, source.faces, max_faces=len(opened.faces))
    except reconstruction.GeneralReconstructionError as exc:
        assert "topology" in str(exc).lower()
    else:
        raise AssertionError("reducer accepted a simplification that opened a watertight shell")


def test_dense_mesh_reducer_rejects_erasing_a_small_through_hole(monkeypatch):
    source = trimesh.creation.annulus(r_min=0.35, r_max=10.0, height=20.0, sections=24)
    filled = trimesh.creation.cylinder(radius=10.0, height=20.0, sections=24)
    source_signature = trimesh.Trimesh(
        vertices=source.vertices, faces=source.faces, process=False,
    )
    filled_signature = trimesh.Trimesh(
        vertices=filled.vertices, faces=filled.faces, process=False,
    )
    assert source_signature.is_watertight and filled_signature.is_watertight
    assert source_signature.euler_number == 0
    assert filled_signature.euler_number == 2

    def erase_hole(_vertices, _faces, _max_faces, **_kwargs):
        return filled.vertices.copy(), filled.faces.copy()

    monkeypatch.setattr(mesh_conditioning, "_simplify_mesh_pymeshlab", erase_hole)
    with pytest.raises(reconstruction.GeneralReconstructionError, match="changed topology"):
        reconstruction.reduce_triangle_mesh(
            source.vertices, source.faces, max_faces=len(filled.faces),
        )


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_closed_mesh_reconstruction_rejects_thin_wall_deviation(tmp_path):
    source_mesh = trimesh.creation.annulus(
        r_min=9.5, r_max=10.0, height=20.0, sections=128,
    )
    source_path = tmp_path / "thin_wall.ply"
    source_mesh.export(source_path)

    with pytest.raises(
        reconstruction.GeneralReconstructionError,
        match="SIMPLIFICATION_DEVIATION_TOO_HIGH",
    ) as raised:
        reconstruction.reconstruct_arbitrary_scan(
            source_path,
            tmp_path / "candidate",
            max_faces=256,
        )
    deviation = raised.value.details["simplification_deviation"]
    assert deviation["max_mm"] > deviation["allowed_deviation_mm"]
    assert deviation["certified"] is False


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_closed_mesh_reconstruction_persists_accepted_sampled_deviation(tmp_path):
    import json

    source_mesh = trimesh.creation.box()
    for _ in range(4):
        source_mesh = source_mesh.subdivide()
    source_path = tmp_path / "dense_box.ply"
    source_mesh.export(source_path)

    result = reconstruction.reconstruct_arbitrary_scan(
        source_path,
        tmp_path / "candidate",
        max_faces=128,
    )

    validation = json.loads(Path(result["files"]["validation"]).read_text())
    deviation = validation["simplification_deviation"]
    assert result["status"] == "SUCCESS"
    assert deviation["within_limit"] is True
    assert deviation["certified"] is False


def test_dense_mesh_reducer_refuses_stride_fallback_when_backend_is_missing(monkeypatch):
    reducer = getattr(reconstruction, "reduce_triangle_mesh", None)
    assert callable(reducer), "dense meshes need a topology-aware reducer"

    source = trimesh.creation.icosphere(subdivisions=2)

    def unavailable(vertices, faces, max_faces):
        raise ModuleNotFoundError("pymeshlab")

    monkeypatch.setattr(mesh_conditioning, "_simplify_mesh_pymeshlab", unavailable)
    try:
        reducer(source.vertices, source.faces, max_faces=100)
    except reconstruction.GeneralReconstructionError as exc:
        assert "no faces were discarded" in str(exc)
    else:
        raise AssertionError("dense mesh was accepted without topology-aware decimation")


def test_repair_can_leave_unobserved_holes_unknown(monkeypatch):
    import inspect

    params = inspect.signature(gpu_implicit.repair_and_remesh_gpu).parameters
    assert "fill_holes" in params, "mesh repair must let callers preserve unknown surfaces"

    def unexpected_fill(mesh):
        raise AssertionError("unobserved scan area was filled")

    monkeypatch.setattr(trimesh.repair, "fill_holes", unexpected_fill)
    mesh = trimesh.creation.icosphere(subdivisions=1)
    mask = np.ones(len(mesh.faces), dtype=bool)
    mask[-1] = False
    mesh.update_faces(mask)

    vertices, faces = gpu_implicit.repair_and_remesh_gpu(
        mesh.vertices, mesh.faces, fill_holes=False
    )
    repaired = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    assert not repaired.is_watertight


def test_real_quadric_reduction_keeps_tunnel_topology():
    source = trimesh.creation.torus(major_radius=10.0, minor_radius=3.0, major_sections=48, minor_sections=24)
    original_euler = source.euler_number

    vertices, faces = reconstruction.reduce_triangle_mesh(
        source.vertices, source.faces, max_faces=700
    )
    result = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)

    assert len(faces) <= 700
    assert result.is_watertight
    assert result.euler_number == original_euler == 0


def test_dense_mesh_reduction_cannot_close_a_small_through_hole():
    source = trimesh.creation.annulus(
        r_min=0.25, r_max=10.0, height=8.0, sections=128
    )
    assert source.is_watertight and source.euler_number == 0

    try:
        vertices, faces = reconstruction.reduce_triangle_mesh(
            source.vertices, source.faces, max_faces=256
        )
    except reconstruction.GeneralReconstructionError as exc:
        assert "topology" in str(exc).lower()
        return

    result = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    assert result.is_watertight
    assert result.euler_number == source.euler_number


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_open_scan_exports_valid_surface_step_without_claiming_a_solid(tmp_path):
    scan = trimesh.creation.box()
    mask = np.ones(len(scan.faces), dtype=bool)
    mask[-1] = False
    scan.update_faces(mask)
    source = tmp_path / "open_scan.stl"
    scan.export(source)

    result = reconstruction.reconstruct_arbitrary_scan(
        source, tmp_path / "candidate", scale_mm=1.0
    )

    assert result["status"] == "SUCCESS"
    assert result["is_valid"] is True
    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["solid_count"] == 0
    assert result["volume_mm3"] is None
    validation = __import__("json").loads(
        Path(result["files"]["validation"]).read_text(encoding="utf-8")
    )
    assert validation["step_roundtrip_valid"] is True


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_disconnected_open_components_are_all_preserved_in_step(tmp_path):
    import cadquery as cq
    first = trimesh.creation.box()
    first.update_faces(np.arange(len(first.faces)) != 0)
    second = first.copy()
    second.apply_translation([5, 0, 0])
    combined = trimesh.util.concatenate([first, second])
    source = tmp_path / 'disconnected.stl'
    combined.export(source)
    result = reconstruction.reconstruct_arbitrary_scan(source, tmp_path / 'out', scale_mm=1.0)
    shape = cq.importers.importStep(result['files']['step']).val()
    assert shape.isValid()
    assert len(shape.Solids()) == 0
    assert len(shape.Faces()) == len(combined.faces)
    assert shape.BoundingBox().xlen == pytest.approx(6.0, abs=1e-4)


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_point_cloud_does_not_create_an_unsupported_convex_hull(tmp_path):
    from scan2cad_recovery.importers import write_binary_ply
    source = tmp_path / 'cloud.ply'
    write_binary_ply(source, np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
                                       [0., 0., 1.], [1., 1., 0.], [0., 1., 1.]]))
    with pytest.raises(reconstruction.GeneralReconstructionError, match='TOPOLOGY_REQUIRED'):
        reconstruction.reconstruct_arbitrary_scan(source, tmp_path / 'out')
    assert not (tmp_path / 'out' / 'model.step').exists()


def test_dense_mesh_reducer_preserves_boundary_holes_when_euler_matches(monkeypatch):
    reducer = getattr(reconstruction, "reduce_triangle_mesh", None)
    assert callable(reducer), "dense meshes need a topology-aware reducer"

    source_size = 20
    source_vertices = []
    for radius in (2.0, 1.0):
        for index in range(source_size):
            angle = 2.0 * np.pi * index / source_size
            source_vertices.append([radius * np.cos(angle), radius * np.sin(angle), 0.0])
    source_faces = []
    for index in range(source_size):
        following = (index + 1) % source_size
        source_faces.extend([
            [index, following, source_size + following],
            [index, source_size + following, source_size + index],
        ])

    torus_size = 4
    torus_vertices = []
    for i in range(torus_size):
        u = 2.0 * np.pi * i / torus_size
        for j in range(torus_size):
            v = 2.0 * np.pi * j / torus_size
            radius = 2.0 + 0.5 * np.cos(v)
            torus_vertices.append([
                radius * np.cos(u), radius * np.sin(u), 0.5 * np.sin(v),
            ])
    torus_faces = []
    for i in range(torus_size):
        for j in range(torus_size):
            a = i * torus_size + j
            b = ((i + 1) % torus_size) * torus_size + j
            c = ((i + 1) % torus_size) * torus_size + (j + 1) % torus_size
            d = i * torus_size + (j + 1) % torus_size
            torus_faces.extend([[a, b, c], [a, c, d]])

    source_vertices = np.asarray(source_vertices, dtype=np.float64)
    source_faces = np.asarray(source_faces, dtype=np.int64)
    torus_vertices = np.asarray(torus_vertices, dtype=np.float64)
    torus_faces = np.asarray(torus_faces, dtype=np.int64)
    assert len(source_faces) > len(torus_faces)
    monkeypatch.setattr(
        mesh_conditioning, "_mesh_vertex_feature_weights",
        lambda mesh: np.zeros(len(mesh.vertices), dtype=np.float64),
    )
    monkeypatch.setattr(
        mesh_conditioning, "_simplify_mesh_pymeshlab",
        lambda vertices, faces, max_faces: (torus_vertices, torus_faces),
    )

    with pytest.raises(reconstruction.GeneralReconstructionError, match="boundary topology"):
        reducer(source_vertices, source_faces, max_faces=len(torus_faces))


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_step_sewing_does_not_hide_a_narrow_open_gap(tmp_path):
    import cadquery as cq
    from collections import Counter
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
                         [1.005, 0., 0.], [1.005, 1., 0.], [.005, 1., 0.]])
    scan = trimesh.Trimesh(vertices=vertices, faces=[[0,1,2],[3,4,5]], process=False)
    source = tmp_path / 'gap.stl'; scan.export(source)
    try:
        result = reconstruction.reconstruct_arbitrary_scan(source, tmp_path / 'out', sewing_tolerance=.01)
    except reconstruction.GeneralReconstructionError:
        return
    shape = cq.importers.importStep(result['files']['step']).val()
    counts = Counter(edge.hashCode() for face in shape.Faces() for edge in face.Edges())
    assert sum(count == 1 for count in counts.values()) == 6


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_invalid_step_roundtrip_does_not_leave_a_downloadable_candidate(tmp_path, monkeypatch):
    from types import SimpleNamespace
    scan = trimesh.creation.box()
    source = tmp_path / 'box.stl'; scan.export(source)
    invalid_shape = SimpleNamespace(isValid=lambda: False)
    monkeypatch.setattr(reconstruction.cq.importers, 'importStep', lambda _path: SimpleNamespace(val=lambda: invalid_shape))
    with pytest.raises(reconstruction.GeneralReconstructionError, match='STEP_ROUNDTRIP_SHAPE_INVALID'):
        reconstruction.reconstruct_arbitrary_scan(source, tmp_path / 'out', sewing_tolerance=1e-6)
    assert not (tmp_path / 'out' / 'model.step').exists()


@pytest.mark.skipif(not reconstruction.HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_general_export_never_overwrites_previous_output(tmp_path):
    source = tmp_path / 'box.stl'; trimesh.creation.box().export(source)
    out = tmp_path / 'out'; out.mkdir()
    previous = out / 'model.step'; previous.write_bytes(b'previous candidate')
    with pytest.raises(reconstruction.GeneralReconstructionError, match='OUTPUT_ALREADY_EXISTS'):
        reconstruction.reconstruct_arbitrary_scan(source, out)
    assert previous.read_bytes() == b'previous candidate'
