"""3MF (3D Manufacturing Format) Packaging and Export Engine.

Exports reconstructed CAD models and scan meshes to the standard 3MF packaging format
for direct ingestion by slicers (Bambu Studio, PrusaSlicer, OrcaSlicer, Cura).
Includes model geometry, units (mm), designer metadata, and print preparation attributes.
"""
from __future__ import annotations

import io
import math
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import cadquery as cq
import numpy as np


class ThreeMfExportError(ValueError):
    """Raised when 3MF export fails."""
    pass


CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


def mesh_to_3dmodel_xml(
    vertices: np.ndarray,
    triangles: np.ndarray,
    title: str = "Scan2CAD Model",
    designer: str = "Scan2CAD Recovery Studio",
    unit: str = "millimeter",
) -> str:
    """Generates 3D/3dmodel.model XML from vertices and triangle indices."""
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int64)

    if len(verts) == 0 or len(tris) == 0:
        raise ThreeMfExportError("Vertices and triangles cannot be empty for 3MF export")

    root = ET.Element(
        "model",
        {
            "unit": unit,
            "xml:lang": "en-US",
            "xmlns": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
        },
    )

    meta_title = ET.SubElement(root, "metadata", {"name": "Title"})
    meta_title.text = title

    meta_app = ET.SubElement(root, "metadata", {"name": "Application"})
    meta_app.text = "Scan2CAD Recovery Module"

    meta_designer = ET.SubElement(root, "metadata", {"name": "Designer"})
    meta_designer.text = designer

    resources = ET.SubElement(root, "resources")
    obj = ET.SubElement(resources, "object", {"id": "1", "type": "model"})
    mesh = ET.SubElement(obj, "mesh")

    v_elem = ET.SubElement(mesh, "vertices")
    for v in verts:
        ET.SubElement(
            v_elem,
            "vertex",
            {
                "x": f"{v[0]:.4f}",
                "y": f"{v[1]:.4f}",
                "z": f"{v[2]:.4f}",
            },
        )

    t_elem = ET.SubElement(mesh, "triangles")
    for t in tris:
        ET.SubElement(
            t_elem,
            "triangle",
            {
                "v1": str(t[0]),
                "v2": str(t[1]),
                "v3": str(t[2]),
            },
        )

    build = ET.SubElement(root, "build")
    ET.SubElement(build, "item", {"objectid": "1"})

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def export_3mf_bytes(
    vertices: np.ndarray,
    triangles: np.ndarray,
    title: str = "Scan2CAD Model",
    designer: str = "Scan2CAD Operator",
) -> bytes:
    """Builds a valid .3mf ZIP archive in memory and returns bytes."""
    model_xml = mesh_to_3dmodel_xml(vertices, triangles, title=title, designer=designer)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES_XML.strip())
        z.writestr("_rels/.rels", RELS_XML.strip())
        z.writestr("3D/3dmodel.model", model_xml)

    return buf.getvalue()


def export_cadquery_to_3mf(
    shape_or_workplane: cq.Shape | cq.Workplane,
    output_path: Path | str | None = None,
    tolerance_mm: float = 0.05,
    title: str = "Scan2CAD Parametric Part",
) -> bytes:
    """Tessellates a CadQuery solid/shape and exports to .3mf archive."""
    shape = (
        shape_or_workplane.val()
        if isinstance(shape_or_workplane, cq.Workplane)
        else shape_or_workplane
    )
    # Tessellate shape to mesh
    mesh_data = shape.tessellate(tolerance_mm)
    if len(mesh_data[0]) > 0 and len(mesh_data[1]) > 0:
        vertices = np.array([[v.x, v.y, v.z] for v in mesh_data[0]], dtype=np.float64)
        triangles = np.array(mesh_data[1], dtype=np.int64)
    else:
        # Fallback for Compounds: tessellate individual faces and stitch indices
        verts_list: list[list[float]] = []
        tris_list: list[list[int]] = []
        faces = shape.Faces() if hasattr(shape, "Faces") else []
        for face in faces:
            f_mesh = face.tessellate(tolerance_mm)
            if not f_mesh[0] or not f_mesh[1]:
                continue
            base_idx = len(verts_list)
            for v in f_mesh[0]:
                verts_list.append([v.x, v.y, v.z])
            for t in f_mesh[1]:
                tris_list.append([t[0] + base_idx, t[1] + base_idx, t[2] + base_idx])

        vertices = np.array(verts_list, dtype=np.float64)
        triangles = np.array(tris_list, dtype=np.int64)

    pkg_bytes = export_3mf_bytes(vertices, triangles, title=title)
    if output_path is not None:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(pkg_bytes)
    return pkg_bytes
