from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest
import trimesh

from scan2cad_recovery import (
    general_reconstruction,
    universal_cad_reconstruction as universal,
)

pytestmark = pytest.mark.unit


def test_topology_classifier_rejects_small_input_and_selects_multi_or_organic() -> None:
    with pytest.raises(
        universal.UniversalReconstructionError, match="Insufficient points"
    ):
        universal.detect_geometry_topology_class(np.zeros((3, 3)), [])

    points = np.arange(30, dtype=float).reshape(10, 3)
    planes = [
        {"type": "PLANAR_SURFACE", "plane_normal": [1, 0, 0]},
        {"type": "PLANAR_SURFACE", "plane_normal": [0, 1, 0]},
    ]
    multi = universal.detect_geometry_topology_class(
        points, planes + [{"type": "CYLINDER", "inliers": [0]}]
    )
    organic = universal.detect_geometry_topology_class(points, [])

    assert multi["strategy"] == "MULTI_PRIMITIVE_BREP"
    assert multi["plane_count"] == 2
    assert organic["strategy"] == "ORGANIC_NURBS_SURFACING"


def test_rdp_simplifier_handles_lines_and_duplicate_endpoints() -> None:
    line = np.array([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]])
    np.testing.assert_array_equal(universal._rdp_simplify_2d(line, 0.1), line[[0, 2]])
    assert len(universal._simplify_closed_contour(line[:3], 0.1)) >= 3


def test_mesh_sanitizer_removes_zero_area_faces_without_mutating_source() -> None:
    mesh = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [3, 3, 3]],
        faces=[[0, 1, 2], [0, 0, 1]],
        process=False,
    )
    original_faces = mesh.faces.copy()

    sanitized = universal.heal_and_sanitize_mesh(mesh)

    assert len(sanitized.faces) == 1
    np.testing.assert_array_equal(mesh.faces, original_faces)
    assert len(mesh.vertices) == 4


def test_mesh_sanitizer_keeps_mesh_when_meshlab_repair_throws(monkeypatch) -> None:
    mesh = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]],
        faces=[[0, 1, 2], [1, 0, 3], [0, 1, 4]],
        process=False,
    )
    original_faces = mesh.faces.copy()
    monkeypatch.setattr(
        universal,
        "mesh_edge_incidence",
        lambda *_args, **_kwargs: (np.array([[0, 1]]), np.array([3]), np.empty((0, 2))),
    )

    meshlab = ModuleType("pymeshlab")

    def fail_mesh_set():
        raise RuntimeError("PyMeshLab unavailable")

    meshlab.MeshSet = fail_mesh_set
    monkeypatch.setitem(sys.modules, "pymeshlab", meshlab)

    sanitized = universal.heal_and_sanitize_mesh(mesh)

    np.testing.assert_array_equal(sanitized.faces, original_faces)
    np.testing.assert_array_equal(mesh.faces, original_faces)


def test_open_sheet_thickening_preserves_watertight_mesh_identity() -> None:
    mesh = trimesh.creation.box()

    result = universal.thicken_open_sheet_to_solid(mesh, thickness_mm=2.0)

    assert result is mesh


def test_fidelity_check_fails_closed_when_cad_tessellation_raises() -> None:
    class BrokenShape:
        def tessellate(self, tolerance):
            raise RuntimeError(f"cannot tessellate at {tolerance}")

    assert universal.evaluate_solid_points_fidelity(
        BrokenShape(), np.zeros((4, 3))
    ) == (False, 999.0, 999.0)


def test_path_input_uses_mesh_fallback_when_analytical_routes_fail(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "open.stl"
    trimesh.creation.box().export(source)
    output = tmp_path / "fallback"

    class EmptySegmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {"primitives": []}

    monkeypatch.setattr(universal, "GeometricPointSegmenter", EmptySegmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {"strategy": "ORGANIC_NURBS_SURFACING"},
    )
    monkeypatch.setattr(
        general_reconstruction,
        "_make_indexed_surface_shell",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("shell route failed")
        ),
    )
    monkeypatch.setattr(
        universal,
        "fit_prismatic_solid_from_points",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("prismatic route failed")
        ),
    )
    monkeypatch.setattr(
        universal,
        "fit_auto_surface_solid",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("surface route failed")
        ),
    )
    calls = []

    def reconstruct(path, destination, **_kwargs):
        calls.append(path)
        if len(calls) == 2:
            (destination / "model.step").write_bytes(b"step")
            (destination / "model.stl").write_bytes(b"stl")
        return {"solid_count": 0, "volume_mm3": None}

    monkeypatch.setattr(universal, "reconstruct_arbitrary_scan", reconstruct)

    result = universal.reconstruct_universal_cad(
        source, output_dir=output, unify_same_domain=False
    )

    assert result["status"] == "SUCCESS"
    assert result["strategy"] == "FALLBACK_MESH_SURFACE"
    assert result["step_path"] == str(output / "model.step")
    assert result["stl_path"] == str(output / "model.stl")
    assert calls == [source, source]


def test_path_input_rejects_scene_without_mesh_geometry(tmp_path, monkeypatch) -> None:
    source = tmp_path / "empty-scene.glb"
    source.touch()
    monkeypatch.setattr(universal.trimesh, "load", lambda *_args, **_kwargs: trimesh.Scene())

    with pytest.raises(
        universal.UniversalReconstructionError,
        match="Input scene does not contain a mesh or point cloud",
    ):
        universal.reconstruct_universal_cad(source)


def test_mesh_reconstruction_returns_surface_brep_when_phase_two_exports_files(
    tmp_path, monkeypatch
) -> None:
    class EmptySegmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {"primitives": []}

    monkeypatch.setattr(universal, "GeometricPointSegmenter", EmptySegmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {"strategy": "ORGANIC_NURBS_SURFACING"},
    )

    def reconstruct(_path, destination, **_kwargs):
        (destination / "model.step").write_bytes(b"step")
        (destination / "model.stl").write_bytes(b"stl")
        return {"solid_count": 0, "volume_mm3": None}

    monkeypatch.setattr(universal, "reconstruct_arbitrary_scan", reconstruct)

    result = universal.reconstruct_universal_cad(
        trimesh.creation.box(),
        output_dir=tmp_path / "surface",
        unify_same_domain=False,
    )

    assert result["status"] == "SUCCESS"
    assert result["strategy"] == "MANIFOLD_SURFACE_BREP"
    assert result["solid_count"] == 0


def test_prismatic_fallback_exports_valid_step_and_stl(tmp_path, monkeypatch) -> None:
    class EmptySegmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {"primitives": []}

    exported = []
    shape = universal.cq.Workplane().box(10, 8, 6)
    monkeypatch.setattr(universal, "GeometricPointSegmenter", EmptySegmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {"strategy": "ORGANIC_NURBS_SURFACING"},
    )
    monkeypatch.setattr(
        universal, "fit_prismatic_solid_from_points", lambda *_args, **_kwargs: shape
    )

    def export(_shape, filename, file_type):
        with open(filename, "wb") as output_file:
            output_file.write(file_type.encode())
        exported.append(file_type)

    monkeypatch.setattr(universal.cq.exporters, "export", export)

    result = universal.reconstruct_universal_cad(
        np.asarray(trimesh.creation.box().vertices),
        output_dir=tmp_path / "prismatic",
    )

    assert result["status"] == "SUCCESS"
    assert result["strategy"] == "PRISMATIC_EXTRUSION"
    assert result["volume_mm3"] > 0
    assert exported == ["STEP", "STL"]


def test_analytical_prismatic_route_exports_when_fidelity_passes(
    tmp_path, monkeypatch
) -> None:
    class Segmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {"primitives": [{"type": "PLANAR_SURFACE"}]}

    shape = universal.cq.Workplane().box(10, 8, 6)
    monkeypatch.setattr(universal, "GeometricPointSegmenter", Segmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {
            "strategy": "PRISMATIC_EXTRUSION",
            "extrusion_axis": [0, 0, 1],
        },
    )
    monkeypatch.setattr(
        universal, "fit_prismatic_solid_from_points", lambda *_args, **_kwargs: shape
    )
    monkeypatch.setattr(
        universal,
        "evaluate_solid_points_fidelity",
        lambda *_args, **_kwargs: (True, 0.01, 0.02),
    )

    result = universal.reconstruct_universal_cad(
        np.arange(60, dtype=float).reshape(20, 3),
        output_dir=tmp_path / "analytic-prismatic",
        unify_same_domain=False,
    )

    assert result["strategy"] == "PRISMATIC_EXTRUSION"
    assert Path(result["step_path"]).is_file()
    assert Path(result["stl_path"]).is_file()


def test_analytical_revolute_route_exports_when_fidelity_passes(
    tmp_path, monkeypatch
) -> None:
    class Segmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {
                "primitives": [
                    {
                        "type": "CYLINDER",
                        "inliers": list(range(20)),
                        "radius_mm": 4.0,
                    }
                ]
            }

    shape = universal.cq.Workplane().box(10, 8, 6).val()
    monkeypatch.setattr(universal, "GeometricPointSegmenter", Segmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {
            "strategy": "REVOLUTE_TURNING",
            "axis_origin": [0, 0, 0],
            "axis_direction": [0, 0, 1],
        },
    )
    monkeypatch.setattr(
        universal, "fit_revolute_solid_from_points", lambda *_args, **_kwargs: shape
    )
    monkeypatch.setattr(
        universal,
        "evaluate_solid_points_fidelity",
        lambda *_args, **_kwargs: (True, 0.01, 0.02),
    )

    result = universal.reconstruct_universal_cad(
        np.arange(60, dtype=float).reshape(20, 3),
        output_dir=tmp_path / "analytic-revolute",
        unify_same_domain=False,
    )

    assert result["strategy"] == "REVOLUTE_TURNING"
    assert Path(result["step_path"]).is_file()
    assert Path(result["stl_path"]).is_file()


def test_multi_primitive_route_imports_and_exports_validated_brep(
    tmp_path, monkeypatch
) -> None:
    class EmptySegmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {"primitives": []}

    shape = universal.cq.Workplane().box(10, 8, 6).val()
    monkeypatch.setattr(universal, "GeometricPointSegmenter", EmptySegmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {"strategy": "MULTI_PRIMITIVE_BREP"},
    )
    monkeypatch.setattr(
        universal,
        "reconstruct_generic_brep",
        lambda *_args, **_kwargs: {
            "is_solid": True,
            "solid_count": 1,
            "step_bytes": b"test step",
            "volume_mm3": 480.0,
        },
    )
    monkeypatch.setattr(universal.cq.importers, "importStep", lambda _path: shape)

    def export(_shape, path, _format=None):
        with open(path, "wb") as output_file:
            output_file.write(b"stl")

    monkeypatch.setattr(universal.cq.exporters, "export", export)

    result = universal.reconstruct_universal_cad(
        np.arange(60, dtype=float).reshape(20, 3),
        output_dir=tmp_path / "multi-brep",
        unify_same_domain=False,
    )

    assert result["strategy"] == "MULTI_PRIMITIVE_BREP"
    assert result["solid_count"] == 1
    assert result["volume_mm3"] == 480.0
    assert Path(result["step_path"]).read_bytes() == b"test step"
    assert Path(result["stl_path"]).read_bytes() == b"stl"
