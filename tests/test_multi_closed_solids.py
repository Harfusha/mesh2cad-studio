"""Regressions for preserving disconnected, watertight mesh components."""
from __future__ import annotations

import json
import pytest
import torch

from scan2cad_recovery.smart_cad_engine import (
    HAS_OCP,
    SmartGPUEngine,
    _closed_solid_compound,
    mesh_surface_topology,
    validate_step_roundtrip,
)
pytestmark = pytest.mark.unit


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for face counts")
def test_direct_face_count_matches_cadquery_on_compounds():
    import cadquery as cq
    from scan2cad_recovery.smart_cad_engine import _count_unique_faces

    first = cq.Workplane("XY").box(2, 2, 2).val()
    second = cq.Workplane("XY").box(3, 3, 3).translate((5, 0, 0)).val()
    curved = cq.Workplane("XY").circle(4).extrude(6).faces(">Z").workplane().hole(2).val()
    for shape in (first, second, curved, cq.Compound.makeCompound((first, second)), cq.Compound.makeCompound((first, first)), cq.Compound.makeCompound((curved, first.Faces()[0]))):
        assert _count_unique_faces(shape) == len(shape.Faces())


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP roundtrip")
def test_step_roundtrip_rejects_compound_with_loose_face(tmp_path):
    import cadquery as cq

    solid = cq.Workplane("XY").box(2, 2, 2).val()
    loose = cq.Workplane("XY").box(1, 1, 1).translate((5, 0, 0)).val().Faces()[0]
    path = tmp_path / "loose.step"
    cq.exporters.export(cq.Compound.makeCompound((solid, loose)), str(path))
    assert validate_step_roundtrip(path) is False


def test_disconnected_closed_meshes_are_reported_as_multiple_closed_components():
    trimesh = pytest.importorskip("trimesh")
    first = trimesh.creation.box(extents=(2, 2, 2))
    second = trimesh.creation.box(extents=(2, 2, 2))
    second.apply_translation((5, 0, 0))
    mesh = trimesh.util.concatenate((first, second))

    result = mesh_surface_topology(mesh.vertices, mesh.faces)

    assert result["component_count"] == 2
    assert result["closed_component_count"] == 2
    assert result["all_components_watertight"] is True
    assert result["can_form_solid"] is False
    assert result["boundary_edges"] == 0


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for solid conversion")
def test_closed_solid_compound_converts_every_disconnected_shell():
    import cadquery as cq

    first = cq.Workplane("XY").box(2, 2, 2).val()
    second = cq.Workplane("XY").box(2, 2, 2).translate((5, 0, 0)).val()
    shell_compound = cq.Compound.makeCompound((first.Shells()[0], second.Shells()[0]))

    converted = _closed_solid_compound(shell_compound.wrapped, expected_count=2)

    assert converted is not None
    shape, solid_count = converted
    assert solid_count == 2
    assert len(shape.Solids()) == 2
    assert shape.isValid()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP roundtrip")
def test_step_roundtrip_accepts_valid_compound_with_multiple_solids(tmp_path):
    import cadquery as cq

    first = cq.Workplane("XY").box(2, 2, 2).val()
    second = cq.Workplane("XY").box(2, 2, 2).translate((5, 0, 0)).val()
    compound = cq.Compound.makeCompound((first, second))
    step_path = tmp_path / "two-solids.step"
    cq.exporters.export(compound, str(step_path))

    assert len(cq.importers.importStep(str(step_path)).val().Solids()) == 2
    assert validate_step_roundtrip(step_path) is True


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP reconstruction")
def test_reconstruction_preserves_two_disconnected_closed_bodies(tmp_path):
    import cadquery as cq
    import trimesh

    first = trimesh.creation.box(extents=(4, 4, 4))
    second = trimesh.creation.box(extents=(3, 3, 3))
    second.apply_translation((8, 0, 0))
    source_path = tmp_path / "two-solids.stl"
    trimesh.util.concatenate((first, second)).export(source_path)

    output_dir = tmp_path / "output"
    result = SmartGPUEngine(device=torch.device("cpu")).process_and_reconstruct(
        source_path,
        output_dir,
        scale_mm=1.0,
        enable_design_intent=False,
    )
    validation = json.loads((output_dir / "validation.json").read_text(encoding="utf-8"))
    exported = cq.importers.importStep(str(output_dir / "model.step")).val()

    assert result["status"] == "SUCCESS"
    assert result["solid_status"] == "SOLID_WATERTIGHT"
    assert result["solid_count"] == 2
    assert validation["surface_topology"]["component_count"] == 2
    assert validation["surface_topology"]["closed_component_count"] == 2
    assert validation["step_roundtrip_valid"] is True
    assert len(exported.Solids()) == 2
