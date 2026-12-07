"""Write and verify open mesh surfaces as AP242 tessellated STEP."""

from __future__ import annotations

from pathlib import Path
import math
import os
import re
import tempfile
import threading
import time
from typing import Literal, NotRequired, TextIO, TypedDict

import numpy as np


class TessellatedStepError(ValueError):
    """A mesh could not be safely represented as tessellated STEP."""


class TessellatedStepReport(TypedDict):
    matches: Literal[True]
    representation: Literal["TESSELLATED_AP242"]
    triangle_count: int
    vertex_count: int
    solid_count: Literal[0]
    max_roundtrip_deviation_mm: float
    certified: Literal[False]
    note: str
    writer_backend: NotRequired[Literal["streamed_ap242", "ocp", "ocp_fallback"]]
    direct_fallback_reason: NotRequired[str]
    stage_timings_seconds: NotRequired[dict[str, float]]


_STEP_SETTINGS_LOCK = threading.RLock()
_COORDINATES_LIST_RE = re.compile(
    r"#(?P<id>\d+)\s*=\s*COORDINATES_LIST\('',\s*(?P<count>\d+),\s*"
    r"\(\((?P<coords>.*?)\)\)\s*\);",
    re.DOTALL,
)
_TRIANGULATED_SURFACE_SET_RE = re.compile(
    r"#(?P<id>\d+)\s*=\s*TRIANGULATED_SURFACE_SET\('',\s*"
    r"#(?P<coordinates_id>\d+),\s*\d+,\s*"
    r"\((?:\s*\([^()]*\)\s*,?)*\),\s*"
    r"\([^()]*\),\s*"
    r"\((?P<triangles>(?:\s*\([^()]*\)\s*,?)*)\)\s*\);",
    re.DOTALL,
)
_TRIANGULATED_SURFACE_SET_NO_NORMALS_RE = re.compile(
    r"#(?P<id>\d+)\s*=\s*TRIANGULATED_SURFACE_SET\('',\s*"
    r"#(?P<coordinates_id>\d+),\s*0,\s*\(\s*\),\s*\(\s*\),\s*"
    r"\((?P<triangles>(?:\s*\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)\s*,?)*)\)\s*\);",
    re.DOTALL,
)
_COORDINATES_LIST_HEADER_RE = re.compile(
    r"#(?P<id>\d+)\s*=\s*COORDINATES_LIST\('',\s*"
    r"(?P<count>\d+),\s*\(\("
)
_TRIANGULATED_SURFACE_SET_NO_NORMALS_HEADER_RE = re.compile(
    r"#(?P<id>\d+)\s*=\s*TRIANGULATED_SURFACE_SET\('',\s*"
    r"#(?P<coordinates_id>\d+),\s*0,\s*\(\s*\),\s*\(\s*\),\s*\("
)
_STEP_PARENS_TRANSLATION = str.maketrans({"(": None, ")": None})
_DIRECT_AP242_FACE_THRESHOLD = 250_000


def _step_face_index_dtype(vertex_count: int) -> type[np.signedinteger]:
    """Use the narrowest safe parser integer type for one-based STEP indices."""
    return np.int32 if vertex_count <= np.iinfo(np.int32).max else np.int64


def _oriented_triangle_keys(faces: np.ndarray) -> np.ndarray:
    """Return sorted, cyclically canonical face indices without losing winding."""
    triangles = np.asarray(faces, dtype=np.int64)
    if triangles.ndim != 2 or triangles.shape[1:] != (3,):
        raise TessellatedStepError("INVALID_TESSELLATED_MESH")
    if len(triangles) == 0:
        return np.empty((0, 3), dtype=np.int64)

    first, second, third = triangles.T
    first_min = (first < second) & (first < third)
    second_min = (second < first) & (second < third)
    third_min = ~(first_min | second_min)
    canonical = np.empty_like(triangles)
    canonical[first_min] = triangles[first_min]
    canonical[second_min] = triangles[second_min][:, (1, 2, 0)]
    canonical[third_min] = triangles[third_min][:, (2, 0, 1)]
    order = np.lexsort((canonical[:, 2], canonical[:, 1], canonical[:, 0]))
    return canonical[order]


def _oriented_triangles_match(expected: np.ndarray, actual: np.ndarray) -> bool:
    """Use a linear exact check; canonical sorting is fallback for reordered STEP data."""
    expected = np.asarray(expected, dtype=np.int64)
    actual = np.asarray(actual, dtype=np.int64)
    if expected.shape != actual.shape:
        return False
    if np.array_equal(expected, actual):
        return True
    return np.array_equal(
        _oriented_triangle_keys(expected),
        _oriented_triangle_keys(actual),
    )


def _ap242_template(output_dir: Path) -> tuple[str, str, str, str, str, bool]:
    """Build a tiny OCCT-authored AP242 envelope for streamed mesh entities."""
    from OCP.BRep import BRep_Builder  # type: ignore[import-untyped]
    from OCP.IFSelect import IFSelect_RetDone  # type: ignore[import-untyped]
    from OCP.Interface import Interface_Static  # type: ignore[import-untyped]
    from OCP.Poly import Poly_Triangulation, Poly_Triangle  # type: ignore[import-untyped]
    from OCP.STEPControl import (  # type: ignore[import-untyped]
        STEPControl_AsIs,
        STEPControl_Controller,
        STEPControl_Writer,
    )
    from OCP.TopoDS import TopoDS_Face  # type: ignore[import-untyped]
    from OCP.gp import gp_Pnt  # type: ignore[import-untyped]

    with tempfile.TemporaryDirectory(
        prefix=".scan2cad-ap242-template-", dir=output_dir
    ) as temp_dir:
        template_path = Path(temp_dir) / "template.step"
        triangulation = Poly_Triangulation(3, 1, False)
        triangulation.SetNode(1, gp_Pnt(0.0, 0.0, 0.0))
        triangulation.SetNode(2, gp_Pnt(1.0, 0.0, 0.0))
        triangulation.SetNode(3, gp_Pnt(0.0, 1.0, 0.0))
        triangulation.SetTriangle(1, Poly_Triangle(1, 2, 3))
        face = TopoDS_Face()
        BRep_Builder().MakeFace(face, triangulation)

        with _STEP_SETTINGS_LOCK:
            if not STEPControl_Controller.Init_s():
                raise TessellatedStepError("STEP_TRANSLATOR_INIT_FAILED")
            old_schema = Interface_Static.CVal_s("write.step.schema")
            old_write_tessellated = Interface_Static.IVal_s("write.step.tessellated")
            try:
                if not Interface_Static.SetCVal_s(
                    "write.step.schema", "AP242DIS"
                ) or not Interface_Static.SetIVal_s("write.step.tessellated", 1):
                    raise TessellatedStepError("STEP_TESSELLATION_SETTINGS_UNAVAILABLE")
                writer = STEPControl_Writer()
                writer.Model(True)
                if writer.Transfer(face, STEPControl_AsIs) != IFSelect_RetDone:
                    raise TessellatedStepError("TESSELLATED_STEP_TRANSFER_FAILED")
                if writer.Write(str(template_path)) != IFSelect_RetDone:
                    raise TessellatedStepError("TESSELLATED_STEP_WRITE_FAILED")
            finally:
                Interface_Static.SetCVal_s("write.step.schema", old_schema)
                Interface_Static.SetIVal_s(
                    "write.step.tessellated", old_write_tessellated
                )

        text = template_path.read_text(encoding="ascii", errors="replace")
    coordinate_matches = list(_COORDINATES_LIST_RE.finditer(text))
    surface_matches = list(_TRIANGULATED_SURFACE_SET_RE.finditer(text))
    if len(coordinate_matches) != 1 or len(surface_matches) != 1:
        raise TessellatedStepError("STEP_TESSELLATED_ENTITIES_MISSING")
    coordinate = coordinate_matches[0]
    surface = surface_matches[0]
    if surface.group("coordinates_id") != coordinate.group("id"):
        raise TessellatedStepError("TESSELLATED_STEP_COORDINATE_REFERENCE_MISMATCH")
    coordinate_first = coordinate.start() < surface.start()
    first, second = sorted((coordinate, surface), key=lambda match: match.start())
    return (
        text[: first.start()],
        text[first.end() : second.start()],
        text[second.end() :],
        coordinate.group("id"),
        surface.group("id"),
        coordinate_first,
    )


def _write_p21_rows(
    stream: TextIO, rows: np.ndarray, fmt: str, *, one_based: bool = False
) -> None:
    """Write a STEP tuple list with bounded row chunks and no final comma."""
    row_count = len(rows)
    if row_count == 0:
        raise TessellatedStepError("INVALID_TESSELLATED_MESH")
    last_row = row_count - 1
    for start in range(0, last_row, 32_768):
        block = rows[start : min(start + 32_768, last_row)]
        if one_based:
            block = block + 1
        np.savetxt(stream, block, fmt=fmt, newline=",\n")
    final = rows[last_row : last_row + 1]
    if one_based:
        final = final + 1
    np.savetxt(stream, final, fmt=fmt, newline="")


def _export_streamed_ap242(
    points: np.ndarray,
    triangles: np.ndarray,
    output_path: Path,
    pipeline_start: float,
) -> TessellatedStepReport:
    """Stream exact mesh arrays into an OCCT-compatible AP242 envelope."""
    output_dir = output_path.parent
    template_start = time.perf_counter()
    (prefix, middle, suffix, coordinate_id, surface_id, coordinate_first) = (
        _ap242_template(output_dir)
    )
    template_seconds = time.perf_counter() - template_start
    fd, staged_name = tempfile.mkstemp(
        prefix=".scan2cad-tessellated-", suffix=".step", dir=output_dir
    )
    os.close(fd)
    staged_path = Path(staged_name)
    try:
        write_start = time.perf_counter()
        coordinate_serialization_seconds = 0.0
        triangle_serialization_seconds = 0.0
        with staged_path.open("w", encoding="ascii", newline="\n") as stream:
            stream.write(prefix)

            def write_coordinates() -> None:
                nonlocal coordinate_serialization_seconds
                serialization_start = time.perf_counter()
                stream.write(
                    f"#{coordinate_id} = COORDINATES_LIST('', {len(points)}, (("
                )
                first_row = ",".join(
                    format(float(value), ".17g") for value in points[0]
                )
                stream.write(first_row + ")")
                if len(points) > 1:
                    stream.write(",\n")
                    _write_p21_rows(stream, points[1:], "(%.17g,%.17g,%.17g)")
                stream.write("));\n")
                coordinate_serialization_seconds += (
                    time.perf_counter() - serialization_start
                )

            def write_surface() -> None:
                nonlocal triangle_serialization_seconds
                serialization_start = time.perf_counter()
                stream.write(
                    f"#{surface_id} = TRIANGULATED_SURFACE_SET('', #{coordinate_id}, "
                    "0, (), (), (\n"
                )
                _write_p21_rows(stream, triangles, "(%d,%d,%d)", one_based=True)
                stream.write("));\n")
                triangle_serialization_seconds += (
                    time.perf_counter() - serialization_start
                )

            if coordinate_first:
                write_coordinates()
                stream.write(middle)
                write_surface()
            else:
                write_surface()
                stream.write(middle)
                write_coordinates()
            stream.write(suffix)
        file_write_seconds = time.perf_counter() - write_start

        read_start = time.perf_counter()
        text = staged_path.read_text(encoding="ascii", errors="strict")
        step_file_read_seconds = time.perf_counter() - read_start
        geometry_import_start = time.perf_counter()
        imported_vertices, imported_faces = _read_tessellation(staged_path, text=text)
        geometry_import_seconds = time.perf_counter() - geometry_import_start
        read_seconds = step_file_read_seconds + geometry_import_seconds
        validation_start = time.perf_counter()
        if len(imported_vertices) != len(points) or len(imported_faces) != len(
            triangles
        ):
            raise TessellatedStepError("TESSELLATED_STEP_MESH_COUNT_MISMATCH")
        if not np.array_equal(imported_vertices, points) or not np.array_equal(
            imported_faces, triangles
        ):
            raise TessellatedStepError("TESSELLATED_STEP_MESH_MISMATCH")
        try:
            os.link(staged_path, output_path)
        except FileExistsError as exc:
            raise TessellatedStepError("OUTPUT_ALREADY_EXISTS") from exc
        except OSError as exc:
            raise TessellatedStepError("TESSELLATED_STEP_PUBLISH_FAILED") from exc
        stage_timings_seconds = {
            "template_generation": template_seconds,
            "step_file_write": file_write_seconds,
            "coordinate_serialization": coordinate_serialization_seconds,
            "triangle_serialization": triangle_serialization_seconds,
            "step_file_read": step_file_read_seconds,
            "step_geometry_import": geometry_import_seconds,
            "step_roundtrip_read": read_seconds,
            "roundtrip_validation": time.perf_counter() - validation_start,
            "total": time.perf_counter() - pipeline_start,
        }
        report: TessellatedStepReport = {
            "matches": True,
            "representation": "TESSELLATED_AP242",
            "triangle_count": int(len(triangles)),
            "vertex_count": int(len(points)),
            "solid_count": 0,
            "max_roundtrip_deviation_mm": 0.0,
            "certified": False,
            "note": "AP242 trojúhelníková plocha; nejde o parametrický B-Rep ani uzavřené těleso.",
            "writer_backend": "streamed_ap242",
            "stage_timings_seconds": stage_timings_seconds,
        }
        return report
    finally:
        staged_path.unlink(missing_ok=True)


def _parse_ap242_tessellation(text: str) -> tuple[np.ndarray, np.ndarray]:
    """Read the single tessellated surface emitted by this AP242 writer."""
    if (
        "TESSELLATED_SHAPE_REPRESENTATION" not in text
        or "TRIANGULATED_SURFACE_SET" not in text
    ):
        raise TessellatedStepError("STEP_TESSELLATED_ENTITIES_MISSING")

    # Our streamed writer emits one no-normal surface and one coordinate list.
    # Parse only their short headers with regex, then slice to the entity
    # terminators. Matching a regex over every triangle row dominates roundtrip
    # time on dense scans even though the entity layout is already known.
    if (
        text.count("COORDINATES_LIST(") == 1
        and text.count("TRIANGULATED_SURFACE_SET(") == 1
    ):
        coordinates_match = _COORDINATES_LIST_HEADER_RE.search(text)
        surface_match = _TRIANGULATED_SURFACE_SET_NO_NORMALS_HEADER_RE.search(text)
        if coordinates_match is not None and surface_match is not None:
            coordinate_end = text.find("));", coordinates_match.end())
            triangle_end = text.find("));", surface_match.end())
            if (
                coordinate_end < 0
                or triangle_end < 0
                or surface_match.group("coordinates_id")
                != coordinates_match.group("id")
            ):
                raise TessellatedStepError("TESSELLATED_STEP_MESH_COUNT_MISMATCH")
            try:
                vertices = np.fromstring(
                    text[coordinates_match.end() : coordinate_end].translate(
                        _STEP_PARENS_TRANSLATION
                    ),
                    sep=",",
                    dtype=np.float64,
                ).reshape(-1, 3)
                faces = (
                    np.fromstring(
                        text[surface_match.end() : triangle_end].translate(
                            _STEP_PARENS_TRANSLATION
                        ),
                        sep=",",
                        dtype=_step_face_index_dtype(
                            int(coordinates_match.group("count"))
                        ),
                    ).reshape(-1, 3)
                    - 1
                )
            except (ValueError, OverflowError) as exc:
                raise TessellatedStepError("TESSELLATED_STEP_PARSE_FAILED") from exc
            if (
                len(vertices) != int(coordinates_match.group("count"))
                or not len(vertices)
                or not len(faces)
                or not np.isfinite(vertices).all()
                or np.any(faces < 0)
                or np.any(faces >= len(vertices))
            ):
                raise TessellatedStepError("TESSELLATED_STEP_MESH_COUNT_MISMATCH")
            return vertices, faces

    coordinates_matches = list(_COORDINATES_LIST_RE.finditer(text))
    if text.count("TRIANGULATED_SURFACE_SET(") == 1:
        surface_matches = list(_TRIANGULATED_SURFACE_SET_NO_NORMALS_RE.finditer(text))
        if not surface_matches:
            surface_matches = list(_TRIANGULATED_SURFACE_SET_RE.finditer(text))
    else:
        surface_matches = list(_TRIANGULATED_SURFACE_SET_RE.finditer(text))
    if len(coordinates_matches) != 1 or len(surface_matches) != 1:
        raise TessellatedStepError("TESSELLATED_STEP_FACE_COUNT_MISMATCH")
    coordinates_match = coordinates_matches[0]
    surface_match = surface_matches[0]
    if surface_match.group("coordinates_id") != coordinates_match.group("id"):
        raise TessellatedStepError("TESSELLATED_STEP_COORDINATE_REFERENCE_MISMATCH")

    try:
        vertices = np.fromstring(
            coordinates_match.group("coords").translate(_STEP_PARENS_TRANSLATION),
            sep=",",
            dtype=np.float64,
        ).reshape(-1, 3)
        faces = (
            np.fromstring(
                surface_match.group("triangles").translate(_STEP_PARENS_TRANSLATION),
                sep=",",
                dtype=_step_face_index_dtype(int(coordinates_match.group("count"))),
            ).reshape(-1, 3)
            - 1
        )
    except (ValueError, OverflowError) as exc:
        raise TessellatedStepError("TESSELLATED_STEP_PARSE_FAILED") from exc
    if (
        len(vertices) != int(coordinates_match.group("count"))
        or not len(vertices)
        or not len(faces)
        or not np.isfinite(vertices).all()
        or np.any(faces < 0)
        or np.any(faces >= len(vertices))
    ):
        raise TessellatedStepError("TESSELLATED_STEP_MESH_COUNT_MISMATCH")
    return vertices, faces


def _read_tessellation_with_ocp(path: Path) -> tuple[np.ndarray, np.ndarray]:
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_Controller
    from OCP.BRep import BRep_Tool
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE  # type: ignore[import-untyped]
    from OCP.TopExp import TopExp_Explorer  # type: ignore[import-untyped]
    from OCP.TopLoc import TopLoc_Location  # type: ignore[import-untyped]
    from OCP.TopoDS import TopoDS

    with _STEP_SETTINGS_LOCK:
        if not STEPControl_Controller.Init_s():
            raise TessellatedStepError("STEP_TRANSLATOR_INIT_FAILED")
        old_read_tessellated = Interface_Static.IVal_s("read.step.tessellated")
        try:
            if not Interface_Static.SetIVal_s("read.step.tessellated", 1):
                raise TessellatedStepError("STEP_TESSELLATION_SETTINGS_UNAVAILABLE")
            reader = STEPControl_Reader()
            if (
                reader.ReadFile(str(path)) != IFSelect_RetDone
                or reader.TransferRoots() != 1
            ):
                raise TessellatedStepError("TESSELLATED_STEP_READ_FAILED")
            shape = reader.OneShape()
            explorer = TopExp_Explorer(shape, TopAbs_FACE)
            rows: list[tuple[np.ndarray, np.ndarray]] = []
            while explorer.More():
                face = TopoDS.Face_s(explorer.Current())
                location = TopLoc_Location()
                triangulation = BRep_Tool.Triangulation_s(face, location)
                if triangulation is None:
                    raise TessellatedStepError("TESSELLATED_STEP_TRIANGULATION_MISSING")
                nodes = np.asarray(
                    [
                        triangulation.Node(index)
                        .Transformed(location.Transformation())
                        .Coord()
                        for index in range(1, triangulation.NbNodes() + 1)
                    ],
                    dtype=np.float64,
                )
                triangles = np.asarray(
                    [
                        [
                            triangulation.Triangle(index).Value(1) - 1,
                            triangulation.Triangle(index).Value(2) - 1,
                            triangulation.Triangle(index).Value(3) - 1,
                        ]
                        for index in range(1, triangulation.NbTriangles() + 1)
                    ],
                    dtype=np.int64,
                )
                rows.append((nodes, triangles))
                explorer.Next()
            if len(rows) != 1:
                raise TessellatedStepError("TESSELLATED_STEP_FACE_COUNT_MISMATCH")
            return rows[0]
        finally:
            Interface_Static.SetIVal_s("read.step.tessellated", old_read_tessellated)


def _read_tessellation(
    path: Path,
    *,
    text: str | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Use a bounded AP242 reader; retain OCCT fallback for other STEP layouts."""
    if text is None:
        try:
            text = Path(path).read_text(encoding="ascii", errors="replace")
        except OSError as exc:
            raise TessellatedStepError("TESSELLATED_STEP_READ_FAILED") from exc
    try:
        return _parse_ap242_tessellation(text)
    except TessellatedStepError:
        return _read_tessellation_with_ocp(Path(path))


def validate_tessellated_step(
    step_path: Path,
    expected_vertices: np.ndarray,
    expected_faces: np.ndarray,
) -> TessellatedStepReport:
    """Verify a stored AP242 mesh STEP against its candidate mesh artifact."""
    points = np.asarray(expected_vertices, dtype=np.float64)
    raw_faces = np.asarray(expected_faces)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not len(points)
        or not np.isfinite(points).all()
        or raw_faces.ndim != 2
        or raw_faces.shape[1:] != (3,)
        or not len(raw_faces)
        or not np.issubdtype(raw_faces.dtype, np.integer)
    ):
        raise TessellatedStepError("INVALID_TESSELLATED_MESH")
    triangles = raw_faces.astype(np.int64, copy=False)
    if (
        np.any(triangles < 0)
        or np.any(triangles >= len(points))
        or np.any(triangles[:, 0] == triangles[:, 1])
        or np.any(triangles[:, 1] == triangles[:, 2])
        or np.any(triangles[:, 2] == triangles[:, 0])
    ):
        raise TessellatedStepError("INVALID_TESSELLATED_MESH")
    used = np.unique(triangles.reshape(-1))
    points = points[used]
    remap = np.full(len(expected_vertices), -1, dtype=np.int64)
    remap[used] = np.arange(len(used), dtype=np.int64)
    triangles = remap[triangles]

    step_path = Path(step_path)
    try:
        text = step_path.read_text(encoding="ascii", errors="replace")
    except OSError as exc:
        raise TessellatedStepError("TESSELLATED_STEP_READ_FAILED") from exc
    if (
        "TESSELLATED_SHAPE_REPRESENTATION" not in text
        or "TRIANGULATED_SURFACE_SET" not in text
    ):
        raise TessellatedStepError("STEP_TESSELLATED_ENTITIES_MISSING")

    imported_vertices, imported_faces = _read_tessellation(step_path, text=text)

    if len(imported_vertices) != len(points) or len(imported_faces) != len(triangles):
        raise TessellatedStepError("TESSELLATED_STEP_MESH_COUNT_MISMATCH")
    from scipy.spatial import cKDTree  # type: ignore[import-untyped]

    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    coordinate_magnitude = float(np.max(np.abs(points), initial=0.0))
    # Candidate STL uses IEEE-754 float32 coordinates; STEP keeps the source
    # float64 coordinates. Permit only that encoding's rounding error, and
    # require each matched STEP vertex to round back to the exact STL value.
    stl_serialization_tolerance = float(np.finfo(np.float32).eps) * coordinate_magnitude
    tolerance = max(1e-7, diagonal * 1e-9, stl_serialization_tolerance)
    deviations, nearest = cKDTree(points).query(imported_vertices, k=1)
    with np.errstate(over="ignore", invalid="ignore"):
        quantized_matches = np.array_equal(
            imported_vertices.astype(np.float32),
            points[nearest].astype(np.float32),
        )
    if (
        float(np.max(deviations, initial=0.0)) > tolerance
        or len(np.unique(nearest)) != len(points)
        or not quantized_matches
    ):
        raise TessellatedStepError("TESSELLATED_STEP_VERTEX_MISMATCH")
    mapped_faces = nearest[imported_faces]
    if not _oriented_triangles_match(triangles, mapped_faces):
        raise TessellatedStepError("TESSELLATED_STEP_TRIANGLE_MISMATCH")
    return {
        "matches": True,
        "representation": "TESSELLATED_AP242",
        "triangle_count": int(len(triangles)),
        "vertex_count": int(len(points)),
        "solid_count": 0,
        "max_roundtrip_deviation_mm": float(np.max(deviations, initial=0.0)),
        "certified": False,
        "note": "AP242 trojúhelníková plocha; nejde o parametrický B-Rep ani uzavřené těleso.",
    }


def export_tessellated_step(
    vertices: np.ndarray,
    faces: np.ndarray,
    output_path: Path,
) -> TessellatedStepReport:
    """Atomically export one open tessellated face and verify STEP roundtrip.

    Result is AP242 mesh geometry, not an analytic or closed B-Rep solid.
    ``vertices`` are millimetres. All source triangles and winding are checked
    after importing the STEP entity back through OCCT's tessellation reader.
    """
    from OCP.BRep import BRep_Builder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.Poly import Poly_Triangulation, Poly_Triangle
    from OCP.STEPControl import (
        STEPControl_AsIs,
        STEPControl_Controller,
        STEPControl_Writer,
    )
    from OCP.TopoDS import TopoDS_Face
    from OCP.gp import gp_Pnt

    pipeline_start = time.perf_counter()
    points = np.asarray(vertices, dtype=np.float64)
    raw_faces = np.asarray(faces)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not len(points)
        or not np.isfinite(points).all()
        or raw_faces.ndim != 2
        or raw_faces.shape[1:] != (3,)
        or not len(raw_faces)
        or not np.issubdtype(raw_faces.dtype, np.integer)
    ):
        raise TessellatedStepError("INVALID_TESSELLATED_MESH")
    triangles = raw_faces.astype(np.int64, copy=False)
    if (
        np.any(triangles < 0)
        or np.any(triangles >= len(points))
        or np.any(triangles[:, 0] == triangles[:, 1])
        or np.any(triangles[:, 1] == triangles[:, 2])
        or np.any(triangles[:, 2] == triangles[:, 0])
    ):
        raise TessellatedStepError("INVALID_TESSELLATED_MESH")
    lengths = np.linalg.norm(
        np.cross(
            points[triangles[:, 1]] - points[triangles[:, 0]],
            points[triangles[:, 2]] - points[triangles[:, 0]],
        ),
        axis=1,
    )
    if np.any(lengths <= np.finfo(np.float64).eps):
        raise TessellatedStepError("DEGENERATE_TESSELLATED_TRIANGLE")

    used = np.unique(triangles.reshape(-1))
    if len(used) != len(points):
        remap = np.full(len(points), -1, dtype=np.int64)
        remap[used] = np.arange(len(used), dtype=np.int64)
        points = points[used]
        triangles = remap[triangles]

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    direct_fallback_reason = None
    if len(triangles) >= _DIRECT_AP242_FACE_THRESHOLD:
        try:
            return _export_streamed_ap242(
                points, triangles, output_path, pipeline_start
            )
        except TessellatedStepError as exc:
            if str(exc) in ("OUTPUT_ALREADY_EXISTS", "TESSELLATED_STEP_PUBLISH_FAILED"):
                raise
            direct_fallback_reason = str(exc)
    fd, staged_name = tempfile.mkstemp(
        prefix=".scan2cad-tessellated-", suffix=".step", dir=output_path.parent
    )
    os.close(fd)
    staged_path = Path(staged_name)
    try:
        stage_start = time.perf_counter()
        triangulation = Poly_Triangulation(len(points), len(triangles), False)
        for index, point in enumerate(points, start=1):
            triangulation.SetNode(index, gp_Pnt(*map(float, point)))
        for index, triangle in enumerate(triangles, start=1):
            triangulation.SetTriangle(
                index,
                Poly_Triangle(*(int(vertex) + 1 for vertex in triangle)),
            )
        triangulation_build_seconds = time.perf_counter() - stage_start
        face = TopoDS_Face()
        BRep_Builder().MakeFace(face, triangulation)

        with _STEP_SETTINGS_LOCK:
            if not STEPControl_Controller.Init_s():
                raise TessellatedStepError("STEP_TRANSLATOR_INIT_FAILED")
            old_schema = Interface_Static.CVal_s("write.step.schema")
            old_write_tessellated = Interface_Static.IVal_s("write.step.tessellated")
            old_read_tessellated = Interface_Static.IVal_s("read.step.tessellated")
            try:
                if (
                    not Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
                    or not Interface_Static.SetIVal_s("write.step.tessellated", 1)
                    or not Interface_Static.SetIVal_s("read.step.tessellated", 1)
                ):
                    raise TessellatedStepError("STEP_TESSELLATION_SETTINGS_UNAVAILABLE")
                writer = STEPControl_Writer()
                writer.Model(True)
                phase_start = time.perf_counter()
                if writer.Transfer(face, STEPControl_AsIs) != IFSelect_RetDone:
                    raise TessellatedStepError("TESSELLATED_STEP_TRANSFER_FAILED")
                step_transfer_seconds = time.perf_counter() - phase_start
                phase_start = time.perf_counter()
                if writer.Write(str(staged_path)) != IFSelect_RetDone:
                    raise TessellatedStepError("TESSELLATED_STEP_WRITE_FAILED")
                step_file_write_seconds = time.perf_counter() - phase_start
                phase_start = time.perf_counter()
                text = staged_path.read_text(encoding="ascii", errors="replace")
                if (
                    "TESSELLATED_SHAPE_REPRESENTATION" not in text
                    or "TRIANGULATED_SURFACE_SET" not in text
                ):
                    raise TessellatedStepError("STEP_TESSELLATED_ENTITIES_MISSING")
                imported_vertices, imported_faces = _read_tessellation(
                    staged_path, text=text
                )
                step_roundtrip_read_seconds = time.perf_counter() - phase_start
            finally:
                Interface_Static.SetCVal_s("write.step.schema", old_schema)
                Interface_Static.SetIVal_s(
                    "write.step.tessellated", old_write_tessellated
                )
                Interface_Static.SetIVal_s(
                    "read.step.tessellated", old_read_tessellated
                )
        validation_start = time.perf_counter()
        if len(imported_vertices) != len(points) or len(imported_faces) != len(
            triangles
        ):
            raise TessellatedStepError("TESSELLATED_STEP_MESH_COUNT_MISMATCH")

        from scipy.spatial import cKDTree

        diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
        tolerance = max(1e-7, diagonal * 1e-9)
        deviations, nearest = cKDTree(points).query(imported_vertices, k=1)
        if float(np.max(deviations, initial=0.0)) > tolerance or len(
            np.unique(nearest)
        ) != len(points):
            raise TessellatedStepError("TESSELLATED_STEP_VERTEX_MISMATCH")
        mapped_faces = nearest[imported_faces]
        if not _oriented_triangles_match(triangles, mapped_faces):
            raise TessellatedStepError("TESSELLATED_STEP_TRIANGLE_MISMATCH")
        try:
            os.link(staged_path, output_path)
        except FileExistsError as exc:
            raise TessellatedStepError("OUTPUT_ALREADY_EXISTS") from exc
        except OSError as exc:
            raise TessellatedStepError("TESSELLATED_STEP_PUBLISH_FAILED") from exc
        stage_timings_seconds = {
            "triangulation_build": triangulation_build_seconds,
            "step_transfer": step_transfer_seconds,
            "step_file_write": step_file_write_seconds,
            "step_roundtrip_read": step_roundtrip_read_seconds,
            "roundtrip_validation": time.perf_counter() - validation_start,
            "total": time.perf_counter() - pipeline_start,
        }
        report: TessellatedStepReport = {
            "matches": True,
            "representation": "TESSELLATED_AP242",
            "triangle_count": int(len(triangles)),
            "vertex_count": int(len(points)),
            "solid_count": 0,
            "max_roundtrip_deviation_mm": float(np.max(deviations, initial=0.0)),
            "certified": False,
            "note": "AP242 trojúhelníková plocha; nejde o parametrický B-Rep ani uzavřené těleso.",
            "writer_backend": "ocp_fallback" if direct_fallback_reason else "ocp",
            "stage_timings_seconds": stage_timings_seconds,
        }
        if direct_fallback_reason:
            report["direct_fallback_reason"] = direct_fallback_reason
        return report
    finally:
        staged_path.unlink(missing_ok=True)
