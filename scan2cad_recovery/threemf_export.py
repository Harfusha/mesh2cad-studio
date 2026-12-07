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

MAX_3MF_VERTICES = 2_000_000
MAX_3MF_TRIANGLES = 2_000_000
MAX_3MF_COORDINATE_MM = 10_000_000.0


def _validated_mesh_arrays(
    vertices: np.ndarray, triangles: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    try:
        verts = np.asarray(vertices, dtype=np.float64)
        raw_tris = np.asarray(triangles, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ThreeMfExportError(
            "Mesh coordinates and triangle indices must be numeric"
        ) from exc

    if verts.ndim != 2 or verts.shape[1] != 3 or not 0 < len(verts) <= MAX_3MF_VERTICES:
        raise ThreeMfExportError(
            "Vertices must be a non-empty Nx3 array within the 3MF limit"
        )
    if (
        raw_tris.ndim != 2
        or raw_tris.shape[1] != 3
        or not 0 < len(raw_tris) <= MAX_3MF_TRIANGLES
    ):
        raise ThreeMfExportError(
            "Triangles must be a non-empty Mx3 array within the 3MF limit"
        )
    if not np.isfinite(verts).all() or np.any(np.abs(verts) > MAX_3MF_COORDINATE_MM):
        raise ThreeMfExportError(
            "Vertex coordinates must be finite and within the supported millimeter range"
        )
    if not np.isfinite(raw_tris).all() or np.any(raw_tris != np.floor(raw_tris)):
        raise ThreeMfExportError("Triangle indices must be finite integers")
    if np.any(raw_tris < 0) or np.any(raw_tris >= len(verts)):
        raise ThreeMfExportError("Triangle index is outside the vertex array")

    tris = raw_tris.astype(np.int64)
    if np.any(
        (tris[:, 0] == tris[:, 1])
        | (tris[:, 1] == tris[:, 2])
        | (tris[:, 2] == tris[:, 0])
    ):
        raise ThreeMfExportError("Triangles must reference three distinct vertices")
    edges_a = verts[tris[:, 1]] - verts[tris[:, 0]]
    edges_b = verts[tris[:, 2]] - verts[tris[:, 0]]
    cross = np.cross(edges_a, edges_b)
    if not np.isfinite(cross).all() or np.any(np.einsum("ij,ij->i", cross, cross) == 0):
        raise ThreeMfExportError("Triangles must have non-zero finite area")
    return verts, tris


def _valid_xml_10_text(value: str) -> bool:
    return all(
        ord(char) in (0x9, 0xA, 0xD)
        or 0x20 <= ord(char) <= 0xD7FF
        or 0xE000 <= ord(char) <= 0xFFFD
        or 0x10000 <= ord(char) <= 0x10FFFF
        for char in value
    )


def mesh_to_3dmodel_xml(
    vertices: np.ndarray,
    triangles: np.ndarray,
    title: str = "Scan2CAD Model",
    designer: str = "Scan2CAD Recovery Studio",
    unit: str = "millimeter",
) -> str:
    """Generates 3D/3dmodel.model XML from vertices and triangle indices."""
    verts, tris = _validated_mesh_arrays(vertices, triangles)
    if unit not in {"micron", "millimeter", "centimeter", "inch", "foot", "meter"}:
        raise ThreeMfExportError("Unsupported 3MF unit")
    if (
        not isinstance(title, str)
        or not isinstance(designer, str)
        or len(title) > 255
        or len(designer) > 255
    ):
        raise ThreeMfExportError("3MF metadata must be text of at most 255 characters")
    if not _valid_xml_10_text(title) or not _valid_xml_10_text(designer):
        raise ThreeMfExportError(
            "3MF metadata contains characters forbidden by XML 1.0"
        )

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
                "x": str(float(v[0])),
                "y": str(float(v[1])),
                "z": str(float(v[2])),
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

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        root, encoding="unicode"
    )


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
    if not isinstance(shape, cq.Shape):
        raise ThreeMfExportError("CadQuery workplane does not contain a shape")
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

    # Validated tessellation repair: eliminate degenerate/zero-area triangles from CAD kernel tessellation
    if len(triangles) > 0 and len(vertices) > 0:
        edges_a = vertices[triangles[:, 1]] - vertices[triangles[:, 0]]
        edges_b = vertices[triangles[:, 2]] - vertices[triangles[:, 0]]
        cross = np.cross(edges_a, edges_b)
        lens = np.einsum("ij,ij->i", cross, cross)
        valid = (
            (lens > 0)
            & (triangles[:, 0] != triangles[:, 1])
            & (triangles[:, 1] != triangles[:, 2])
            & (triangles[:, 2] != triangles[:, 0])
        )
        if np.any(valid) and not np.all(valid):
            clean_tris = triangles[valid]
            unique_idx, inv = np.unique(clean_tris, return_inverse=True)
            vertices = vertices[unique_idx]
            triangles = inv.reshape(clean_tris.shape)

    pkg_bytes = export_3mf_bytes(vertices, triangles, title=title)
    if output_path is not None:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(pkg_bytes)
    return pkg_bytes
