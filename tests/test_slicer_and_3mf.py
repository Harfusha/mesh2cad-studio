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


@pytest.mark.parametrize(
    ("vertices", "triangles"),
    [
        ([[0, 0, 0], [1, 0, 0]], [[0, 1, 0]]),
        ([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 3]]),
        ([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 0, 2]]),
        ([[0, 0, 0], [1, 0, 0], [0, 1, float("nan")]], [[0, 1, 2]]),
        ([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 1.5]]),
        ([[0, 0, 0], [1, 0, 0], [2, 0, 0]], [[0, 1, 2]]),
    ],
)
def test_mesh_to_3dmodel_xml_rejects_invalid_geometry(vertices, triangles):
    with pytest.raises(ThreeMfExportError):
        mesh_to_3dmodel_xml(vertices, triangles)


def test_mesh_to_3dmodel_xml_rejects_bad_shapes_and_escapes_metadata():
    with pytest.raises(ThreeMfExportError):
        mesh_to_3dmodel_xml([[0, 0], [1, 0], [0, 1]], [[0, 1, 2]])

    xml_str = mesh_to_3dmodel_xml(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
        [[0, 1, 2]],
        title="Část <A> & B",
    )
    assert "Část &lt;A&gt; &amp; B" in xml_str


def test_mesh_to_3dmodel_xml_preserves_submillimeter_faces_and_rejects_xml_controls():
    xml_str = mesh_to_3dmodel_xml(
        [[0, 0, 0], [1e-5, 0, 0], [0, 1e-5, 0]],
        [[0, 1, 2]],
    )
    assert 'x="1e-05"' in xml_str

    with pytest.raises(ThreeMfExportError, match="XML 1.0"):
        mesh_to_3dmodel_xml(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
            [[0, 1, 2]],
            title="Part\x01Name",
        )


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


def test_export_cadquery_to_3mf_rejects_non_shape_workplane():
    with pytest.raises(ThreeMfExportError, match="does not contain a shape"):
        export_cadquery_to_3mf(cq.Workplane("XY").center(1, 1))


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


def test_find_slicer_executable_platforms(monkeypatch: pytest.MonkeyPatch):
    import sys

    # Test Darwin
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "is_file", lambda p: "BambuStudio" in str(p))
    exe = find_slicer_executable("bambu")
    assert exe is not None
    assert "BambuStudio" in str(exe)

    # Test Linux
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(Path, "is_file", lambda p: "prusa-slicer" in str(p))
    exe_linux = find_slicer_executable("prusa")
    assert exe_linux is not None
    assert "prusa-slicer" in str(exe_linux)


def test_open_in_slicer_execution_mocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import subprocess
    dummy_model = tmp_path / "model.3mf"
    dummy_model.write_text("dummy")

    class MockProcess:
        pid = 12345

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: MockProcess())
    monkeypatch.setattr("scan2cad_recovery.slicer_integration.find_slicer_executable", lambda s: Path("C:/Tools/BambuStudio.exe"))

    res = open_in_slicer(dummy_model, slicer_name="bambu", dry_run=False)
    assert res["status"] == "DISPATCHED"
    assert res["executable_found"] is True
    assert "BambuStudio" in str(res["executable_path"])

    # Test protocol URI fallback launch
    import os
    startfile_targets: list[str] = []
    if hasattr(os, "startfile"):
        monkeypatch.setattr(os, "startfile", lambda target: startfile_targets.append(str(target)))
    else:
        monkeypatch.setattr("scan2cad_recovery.slicer_integration.os.startfile", lambda target: startfile_targets.append(str(target)), raising=False)
    monkeypatch.setattr("scan2cad_recovery.slicer_integration.find_slicer_executable", lambda s: None)

    res_uri = open_in_slicer(dummy_model, slicer_name="orca", dry_run=False)
    assert res_uri["status"] == "DISPATCHED"
    assert res_uri["executable_found"] is False
    assert "orcaslicer://" in res_uri["protocol_uri"]
    assert res_uri["protocol_uri"] is not None
    if os.name == "nt" or hasattr(os, "startfile"):
        assert len(startfile_targets) == 1
        assert "orcaslicer://" in startfile_targets[0]

