from __future__ import annotations

import zipfile
from pathlib import Path
import cadquery as cq
import numpy as np
import pytest
from scan2cad_recovery.slicer_integration import (
    SlicerIntegrationError,
    find_slicer_executable,
    open_in_slicer,
)
from scan2cad_recovery.threemf_export import (
    ThreeMfExportError,
    export_3mf_bytes,
    export_cadquery_to_3mf,
    mesh_to_3dmodel_xml,
)

pytestmark = pytest.mark.unit


def test_mesh_to_3dmodel_xml():
    verts = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0]])
    tris = np.array([[0, 1, 2]])
    xml_str = mesh_to_3dmodel_xml(verts, tris, title="Test Plate")
    assert "<model" in xml_str
    assert 'unit="millimeter"' in xml_str
    assert "<vertex" in xml_str
    assert "<triangle" in xml_str
    assert "Test Plate" in xml_str


def test_export_3mf_bytes_structure():
    verts = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0]])
    tris = np.array([[0, 1, 2]])
    data = export_3mf_bytes(verts, tris)
    assert len(data) > 0

    # Unpack zip and verify contents
    import io
    with zipfile.ZipFile(io.BytesIO(data), "r") as z:
        names = z.namelist()
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "3D/3dmodel.model" in names
        model_xml = z.read("3D/3dmodel.model").decode("utf-8")
        assert "Scan2CAD" in model_xml


def test_export_cadquery_to_3mf(tmp_path: Path):
    box = cq.Workplane("XY").box(20, 15, 10)
    out_file = tmp_path / "part.3mf"
    data = export_cadquery_to_3mf(box, output_path=out_file)
    assert out_file.is_file()
    assert len(data) > 0
    assert out_file.stat().st_size == len(data)


def test_slicer_integration_dry_run(tmp_path: Path):
    dummy_model = tmp_path / "model.step"
    dummy_model.write_text("ISO-10303-21;")

    res = open_in_slicer(dummy_model, slicer_name="bambu", dry_run=True)
    assert res["status"] == "DRY_RUN"
    assert res["slicer"] == "bambu"
    assert res["model_file"] == str(dummy_model.resolve())

    # Unsupported slicer
    with pytest.raises(SlicerIntegrationError, match="Unsupported slicer"):
        open_in_slicer(dummy_model, slicer_name="unknown_slicer")

    # Nonexistent file
    with pytest.raises(SlicerIntegrationError, match="does not exist"):
        open_in_slicer(tmp_path / "nonexistent.step")
