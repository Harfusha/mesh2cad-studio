"""Conservative bounded scan input loader; never infers scale from STL/OBJ."""

from __future__ import annotations
from pathlib import Path
import ctypes
import hashlib
import json
import re
import struct
from typing import Any, Literal, TypeAlias, TypedDict, cast, overload

import numpy as np
from .artifact_registry import RAW_SCAN_MAX_BYTES


class ScanError(ValueError):
    pass


MAX_BYTES = RAW_SCAN_MAX_BYTES
MAX_POINTS = 500_000
MAX_TRIANGLES = 2_000_000
_PlyProperty: TypeAlias = (
    tuple[Literal["scalar"], str, str]
    | tuple[Literal["list"], str, str, str]
)


class _PlyElement(TypedDict):
    name: str
    count: int
    properties: list[_PlyProperty]


_ASCII_FLOAT = re.compile(
    rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z"
)


def file_sha256(path: Path) -> bytes:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def stage_scan_file(source: Path, destination: Path) -> int:
    from .path_policy import _is_symlink_or_junction

    if not source.is_file() or _is_symlink_or_junction(source):
        raise ScanError("INVALID_SCAN_FILE_OR_SIZE")
    for parent in getattr(source, "parents", ()):
        if _is_symlink_or_junction(parent):
            raise ScanError("SYMLINK_PATH_FORBIDDEN")
    if source.stat().st_size > MAX_BYTES:
        raise ScanError("FILE_SIZE_LIMIT")
    size = 0
    created = False
    try:
        with source.open("rb") as src, destination.open("xb") as dst:
            created = True
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ScanError("FILE_SIZE_LIMIT")
                dst.write(chunk)
        if size == 0:
            raise ScanError("EMPTY_SCAN")
        return size
    except BaseException:
        if created:
            try:
                destination.unlink()
            except FileNotFoundError:
                pass
        raise


@overload
def _sample_binary_stl(
    path: Path, *, with_face_indices: Literal[False] = False
) -> np.ndarray | None: ...


@overload
def _sample_binary_stl(
    path: Path, *, with_face_indices: Literal[True]
) -> tuple[np.ndarray, np.ndarray] | None: ...


def _sample_binary_stl(
    path: Path, *, with_face_indices: bool = False
) -> np.ndarray | tuple[np.ndarray, np.ndarray] | None:
    size = path.stat().st_size
    if size < 84:
        return None
    with path.open("rb") as fh:
        header = fh.read(84)
    triangle_count = struct.unpack("<I", header[80:84])[0]
    if size != 84 + triangle_count * 50:
        return None
    if triangle_count == 0:
        raise ScanError("DEGENERATE_MESH")
    if triangle_count > MAX_TRIANGLES:
        raise ScanError("TRIANGLE_COUNT_LIMIT")

    dtype = np.dtype(
        [
            ("normal", "<f4", (3,)),
            ("vertices", "<f4", (3, 3)),
            ("attribute", "<u2"),
        ]
    )
    mesh = np.memmap(path, dtype=dtype, mode="r", offset=84, shape=(triangle_count,))
    areas = np.empty(triangle_count, dtype=np.float64)
    chunk_size = 100_000
    native_areas = None
    if triangle_count >= 100_000:
        from .rust_geometry import binary_stl_areas_rust

        native_areas = binary_stl_areas_rust
    for start in range(0, triangle_count, chunk_size):
        stop = min(start + chunk_size, triangle_count)
        if native_areas is not None:
            status = native_areas(mesh[start:stop].view(np.uint8), areas[start:stop])
            if status is not None:
                if status:
                    raise ScanError({1: "INVALID_TRIANGLES", 2: "INVALID_NORMALS", 3: "INCONSISTENT_NORMALS"}[status])
                continue
        vertices = np.asarray(mesh[start:stop]["vertices"], dtype=np.float64)
        if not np.isfinite(vertices).all():
            raise ScanError("INVALID_TRIANGLES")
        normals = np.asarray(mesh[start:stop]["normal"], dtype=np.float64)
        if not np.isfinite(normals).all():
            raise ScanError("INVALID_NORMALS")
        cross = np.cross(
            vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0]
        )
        computed_areas = np.linalg.norm(cross, axis=1) * 0.5
        norm_len = np.linalg.norm(normals, axis=1)
        nonzero_mask = (norm_len > 1e-6) & (computed_areas > 1e-9)
        if np.any(nonzero_mask):
            dots = np.sum(normals * cross, axis=1)
            if np.any((dots < -1e-6) & nonzero_mask):
                raise ScanError("INCONSISTENT_NORMALS")
        areas[start:stop] = computed_areas

    total_area = float(areas.sum(dtype=np.float64))
    if not np.isfinite(total_area) or total_area <= 0:
        raise ScanError("DEGENERATE_MESH")
    cumulative = np.cumsum(areas)
    seed = int.from_bytes(file_sha256(path)[:8], "big")
    rng = np.random.default_rng(seed)
    sample_count = min(MAX_POINTS, max(35_000, min(60_000, triangle_count * 8)))
    chosen = np.searchsorted(
        cumulative, rng.random(sample_count) * total_area, side="right"
    )
    chosen = np.minimum(chosen, triangle_count - 1)
    triangles = np.asarray(mesh["vertices"][chosen], dtype=np.float64)
    del mesh

    uv = rng.random((sample_count, 2))
    flipped = uv.sum(axis=1) > 1
    uv[flipped] = 1 - uv[flipped]
    points = (
        triangles[:, 0]
        + uv[:, 0, None] * (triangles[:, 1] - triangles[:, 0])
        + uv[:, 1, None] * (triangles[:, 2] - triangles[:, 0])
    )
    return (points, chosen) if with_face_indices else points


def _preflight_obj(path: Path) -> None:
    """Bound OBJ source counts before a general-purpose mesh parser allocates arrays."""
    vertex_count = 0
    triangle_count = 0
    with path.open("rb") as source:
        while True:
            line = source.readline(4097)
            if not line:
                break
            if len(line) > 4096:
                raise ScanError("OBJ_LINE_LIMIT")
            if line.rstrip().endswith(b"\\"):
                raise ScanError("OBJ_CONTINUATION_UNSUPPORTED")
            fields = line.split()
            if not fields or fields[0].startswith(b"#"):
                continue
            if b"#" in fields:
                fields = fields[: fields.index(b"#")]
            if not fields:
                continue
            if fields[0] == b"v":
                vertex_count += 1
                if vertex_count > MAX_POINTS:
                    raise ScanError("POINT_COUNT_LIMIT")
            elif fields[0] == b"f":
                face_vertices = len(fields) - 1
                if face_vertices < 3:
                    raise ScanError("INVALID_OBJ_FACE")
                triangle_count += face_vertices - 2
                if triangle_count > MAX_TRIANGLES:
                    raise ScanError("TRIANGLE_COUNT_LIMIT")


TYPE_MAP = {
    "float": "<f4",
    "float32": "<f4",
    "double": "<f8",
    "float64": "<f8",
    "char": "<i1",
    "int8": "<i1",
    "uchar": "<u1",
    "uint8": "<u1",
    "short": "<i2",
    "int16": "<i2",
    "ushort": "<u2",
    "uint16": "<u2",
    "int": "<i4",
    "int32": "<i4",
    "uint": "<u4",
    "uint32": "<u4",
}


def _ply_face_dtype(properties: list[_PlyProperty]) -> np.dtype[Any]:
    fields: list[Any] = []
    for index, prop in enumerate(properties):
        if prop[0] == "scalar":
            fields.append((f"scalar_{index}", TYPE_MAP[prop[1]]))
        else:
            fields.extend(
                (
                    ("count", TYPE_MAP[prop[1]]),
                    ("indices", TYPE_MAP[prop[2]], (3,)),
                )
            )
    return np.dtype(fields)


def read_ply_with_metadata(
    path: Path, *, apply_origin_offset: bool = False, _capture_preview_faces: bool = False
) -> tuple[np.ndarray, dict[str, Any]]:
    """Read ASCII or binary little-endian PLY vertices and metadata (§13)."""
    from .path_policy import _is_symlink_or_junction

    if not path.is_file() or _is_symlink_or_junction(path):
        raise ScanError("INVALID_SCAN_FILE_OR_SIZE")
    for parent in getattr(path, "parents", ()):
        if _is_symlink_or_junction(parent):
            raise ScanError("SYMLINK_PATH_FORBIDDEN")

    elements: list[_PlyElement] = []
    comments_list: list[str] = []
    origin_offset: np.ndarray | None = None
    file_size = path.stat().st_size
    if file_size > MAX_BYTES:
        raise ScanError("FILE_SIZE_LIMIT")
    with path.open("rb") as fh:
        if fh.readline() not in (b"ply\n", b"ply\r\n"):
            raise ScanError("NOT_PLY")
        fmt = fh.readline().strip()
        if fmt not in (b"format ascii 1.0", b"format binary_little_endian 1.0"):
            raise ScanError("UNSUPPORTED_PLY_FORMAT")
        binary = fmt == b"format binary_little_endian 1.0"
        current: _PlyElement | None = None
        for _ in range(100):
            line = fh.readline()
            if not line or len(line) > 1024:
                raise ScanError("INVALID_PLY_HEADER")
            try:
                fields = line.decode("ascii", errors="strict").strip().split()
            except UnicodeError as exc:
                raise ScanError("INVALID_PLY_HEADER") from exc
            if not fields or fields[0] in ("comment", "obj_info"):
                if fields and fields[0] == "comment" and len(fields) > 1:
                    comment_text = line.decode("ascii", errors="ignore").strip()
                    if comment_text.startswith("comment "):
                        comment_text = comment_text[8:].strip()
                    comments_list.append(comment_text)
                    if comment_text.startswith("origin_offset="):
                        val_str = comment_text[len("origin_offset=") :].strip()
                        try:
                            parsed_offset = json.loads(val_str)
                            if (
                                not isinstance(parsed_offset, list)
                                or len(parsed_offset) != 3
                            ):
                                raise ScanError("INVALID_ORIGIN_OFFSET")
                            arr = np.asarray(parsed_offset, dtype=np.float64)
                            if not np.isfinite(arr).all() or np.any(np.abs(arr) > 1e12):
                                raise ScanError("INVALID_ORIGIN_OFFSET")
                            origin_offset = arr
                        except ScanError:
                            raise
                        except Exception as exc:
                            raise ScanError("INVALID_ORIGIN_OFFSET") from exc
                continue
            if fields[0] == "end_header":
                if len(fields) != 1:
                    raise ScanError("INVALID_PLY_HEADER")
                break
            if fields[0] == "element":
                if len(fields) != 3 or not fields[2].isdigit():
                    raise ScanError("INVALID_PLY_ELEMENT")
                name, count = fields[1], int(fields[2])
                if count < 0 or any(item["name"] == name for item in elements):
                    raise ScanError("INVALID_PLY_ELEMENT")
                if name == "vertex" and not (3 <= count <= MAX_POINTS):
                    raise ScanError("POINT_COUNT_LIMIT")
                if name == "face" and count > MAX_TRIANGLES:
                    raise ScanError("TRIANGLE_COUNT_LIMIT")
                if count > file_size:
                    raise ScanError("PLY_ELEMENT_COUNT_LIMIT")
                current = {"name": name, "count": count, "properties": []}
                elements.append(current)
                continue
            if fields[0] != "property" or current is None:
                raise ScanError("INVALID_PLY_HEADER")
            if len(fields) == 3 and fields[1] in TYPE_MAP:
                prop: _PlyProperty = ("scalar", fields[1], fields[2])
            elif (
                len(fields) == 5
                and fields[1] == "list"
                and fields[2] in TYPE_MAP
                and fields[3] in TYPE_MAP
            ):
                prop = ("list", fields[2], fields[3], fields[4])
            else:
                raise ScanError("INVALID_PLY_PROPERTY")
            if prop[0] == "list" and np.dtype(TYPE_MAP[prop[1]]).kind not in "iu":
                raise ScanError("INVALID_PLY_LIST_COUNT_TYPE")
            if (
                current["name"] == "face"
                and prop[0] == "list"
                and prop[-1] in ("vertex_indices", "vertex_index")
            ):
                if np.dtype(TYPE_MAP[prop[2]]).kind not in "iu":
                    raise ScanError("INVALID_PLY_FACE_INDEX_TYPE")
            if any(existing[-1] == prop[-1] for existing in current["properties"]):
                raise ScanError("DUPLICATE_PLY_PROPERTY")
            if current["name"] == "vertex" and prop[0] == "list":
                raise ScanError("UNSUPPORTED_VERTEX_LIST_PROPERTY")
            current["properties"].append(prop)
        else:
            raise ScanError("PLY_HEADER_TOO_LONG")

        vertex_elements = [item for item in elements if item["name"] == "vertex"]
        for element in elements:
            if element["name"] != "face":
                continue
            index_properties = [
                prop
                for prop in element["properties"]
                if prop[-1] in ("vertex_indices", "vertex_index")
            ]
            if len(index_properties) > 1:
                raise ScanError("INVALID_PLY_FACE_PROPERTY")
        if any(item["count"] and not item["properties"] for item in elements):
            raise ScanError("INVALID_PLY_ELEMENT")
        if len(vertex_elements) != 1:
            raise ScanError("MISSING_XYZ")
        vertex = vertex_elements[0]
        prop_names = [prop[-1] for prop in vertex["properties"]]
        if not set(("x", "y", "z")) <= set(prop_names):
            raise ScanError("MISSING_XYZ")
        points = np.empty((vertex["count"], 3), dtype=np.float64)
        preview_faces = None
        capture_layout = (
            _capture_preview_faces and not binary and len(elements) == 2
            and elements[0]["name"] == "vertex" and elements[1]["name"] == "face"
            and 0 < elements[1]["count"] <= 500_000
            and len(elements[1]["properties"]) == 1
            and elements[1]["properties"][0][-1] == "vertex_indices"
            and set(prop_names) <= {"x", "y", "z", "confidence", "intensity"}
            and all(prop[0] == "scalar" and np.dtype(TYPE_MAP[prop[1]]) == np.dtype("<f4")
                    for prop in vertex["properties"])
        )
        for element in elements:
            props = element["properties"]
            if (
                not binary
                and element.get("name") == "vertex"
                and all(
                    np.dtype(TYPE_MAP[prop[1]]) == np.dtype("<f4") for prop in props
                )
            ):
                start = fh.tell()
                processed = 0
                valid = True
                indices = [prop_names.index(name) for name in ("x", "y", "z")]
                native_vertices = None
                if element["count"] >= 10_000:
                    from .rust_geometry import _get_rust_lib

                    library = _get_rust_lib()
                    native_vertices = getattr(library, "s2c_rust_validate_ascii_ply_vertices", None) if library else None
                while processed < element["count"]:
                    count = min(4096, element["count"] - processed)
                    lines: list[bytes] = []
                    for _ in range(count):
                        vertex_line = fh.readline(2049) if native_vertices is not None else fh.readline()
                        if (
                            not vertex_line
                            or len(vertex_line) > 2048
                        ):
                            valid = False
                            break
                        if native_vertices is None:
                            vertex_fields = vertex_line.split()
                            if len(vertex_fields) != len(props) or not all(_ASCII_FLOAT.fullmatch(field) for field in vertex_fields):
                                valid = False
                                break
                        lines.append(vertex_line)
                    if not valid:
                        break
                    if native_vertices is not None:
                        payload = b"".join(lines)
                        try:
                            if native_vertices(payload, len(payload), count, len(props)) != 1:
                                valid = False
                                break
                        except (OSError, TypeError, ValueError, OverflowError):
                            valid = False
                            break
                    with np.errstate(over="ignore", invalid="ignore"):
                        values = np.fromstring(
                            b" ".join(lines), dtype=np.float32, sep=" "
                        )
                    if (
                        values.size != count * len(props)
                        or not np.isfinite(values).all()
                    ):
                        valid = False
                        break
                    points[processed : processed + count] = values.reshape(
                        count, len(props)
                    )[:, indices]
                    processed += count
                if valid:
                    continue
                fh.seek(start)
            if (
                not binary
                and element.get("name") == "face"
                and len(props) == 1
                and props[0][0] == "list"
                and props[0][-1] in ("vertex_indices", "vertex_index")
            ):
                start = fh.tell()
                index_limit = min(
                    vertex["count"] - 1, np.iinfo(np.dtype(TYPE_MAP[props[0][2]])).max
                )
                native = None
                native_extract = None
                native_rejected = False
                if element["count"] >= 10_000:
                    from .rust_geometry import _get_rust_lib

                    library = _get_rust_lib()
                    native = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None) if library else None
                    native_extract = getattr(library, "s2c_rust_extract_ascii_ply_triangles", None) if library else None
                if native is not None:
                    remaining = element["count"]
                    valid_native = True
                    captured = None
                    if capture_layout:
                        try:
                            captured = np.empty((remaining, 3), dtype=np.int64)
                        except MemoryError:
                            pass
                    while remaining:
                        count = min(remaining, 4096)
                        preview_lines: list[bytes] = []
                        for _ in range(count):
                            line = fh.readline(2049)
                            if not line or len(line) > 2048:
                                valid_native = False
                                native_rejected = True
                                break
                            preview_lines.append(line)
                        if not valid_native:
                            break
                        payload = b"".join(preview_lines)
                        extracted = False
                        if captured is not None and native_extract is not None:
                            try:
                                start_row = element["count"] - remaining
                                chunk = captured[start_row:start_row + count]
                                native_status = native_extract(
                                    payload, len(payload), count, int(index_limit),
                                    chunk.ctypes.data_as(ctypes.POINTER(ctypes.c_uint64)), chunk.size,
                                )
                                extracted = True
                            except (OSError, TypeError, ValueError, OverflowError, MemoryError, ctypes.ArgumentError):
                                captured = None
                                native_extract = None
                        if not extracted:
                            try:
                                native_status = native(payload, len(payload), count, int(index_limit))
                            except (OSError, TypeError, ValueError, OverflowError):
                                valid_native = False
                                break
                        if native_status != 1:
                            valid_native = False
                            native_rejected = native_status == 0
                            break
                        if captured is not None and not extracted:
                            try:
                                values = np.fromstring(payload, dtype=np.int64, sep=" ")
                                if values.size != count * 4:
                                    captured = None
                                else:
                                    start_row = element["count"] - remaining
                                    captured[start_row:start_row + count] = values.reshape(count, 4)[:, 1:]
                            except (MemoryError, ValueError, OverflowError):
                                captured = None
                        remaining -= count
                    if valid_native:
                        preview_faces = captured
                        continue
                    fh.seek(start)
                valid = not native_rejected
                for _ in range(element["count"] if valid else 0):
                    face_line = fh.readline()
                    face_fields = face_line.split()
                    if (
                        not face_line
                        or len(face_line) > 2048
                        or len(face_fields) != 4
                        or face_fields[0] != b"3"
                        or any(
                            not part.isdigit() or len(part) > 9 for part in face_fields[1:]
                        )
                        or any(int(part) > index_limit for part in face_fields[1:])
                    ):
                        valid = False
                        break
                if valid:
                    continue
                fh.seek(start)
            if (
                binary
                and element["name"] == "face"
                and sum(prop[0] == "list" for prop in props) == 1
                and any(prop[0] == "list" and prop[-1] in ("vertex_indices", "vertex_index") for prop in props)
            ):
                dtype = _ply_face_dtype(props)
                start = fh.tell()
                remaining = element["count"]
                valid = True
                while remaining:
                    count = min(remaining, 65536)
                    raw = fh.read(count * dtype.itemsize)
                    if len(raw) != count * dtype.itemsize:
                        valid = False
                        break
                    faces = np.frombuffer(raw, dtype=dtype, count=count)
                    if (
                        np.any(faces["count"] != 3)
                        or np.any(faces["indices"] < 0)
                        or np.any(faces["indices"] >= vertex["count"])
                    ):
                        valid = False
                        break
                    remaining -= count
                if valid:
                    continue
                fh.seek(start)
            if element["name"] == "vertex" and binary:
                try:
                    dtype = np.dtype([(prop[-1], TYPE_MAP[prop[1]]) for prop in props])
                except (KeyError, TypeError) as exc:
                    raise ScanError("INVALID_PLY_VERTEX_PROPERTY") from exc
                payload_size = dtype.itemsize * element["count"]
                if payload_size > file_size - fh.tell():
                    raise ScanError("INVALID_VERTEX")
                raw = fh.read(payload_size)
                if len(raw) != payload_size:
                    raise ScanError("INVALID_VERTEX")
                values = np.frombuffer(raw, dtype=dtype, count=element["count"])
                named_values = cast(Any, values)
                for axis, name in enumerate(("x", "y", "z")):
                    points[:, axis] = named_values[name]
                if not np.isfinite(points).all():
                    raise ScanError("INVALID_VERTEX")
                normals = ("nx", "ny", "nz")
                value_names = values.dtype.names
                if value_names is not None and all(n in value_names for n in normals) and any(
                    not np.isfinite(named_values[n]).all() for n in normals
                ):
                    raise ScanError("INVALID_NORMALS")
                continue

            for _ in range(element["count"]):
                if binary:
                    row = []
                    face_indices = None
                    for prop in props:
                        if prop[0] == "scalar":
                            dtype = np.dtype(TYPE_MAP[prop[1]])
                            raw = fh.read(dtype.itemsize)
                            if len(raw) != dtype.itemsize:
                                raise ScanError("INVALID_PLY_RECORD")
                            row.append(
                                np.frombuffer(raw, dtype=dtype, count=1)[0].item()
                            )
                        else:
                            count_dtype = np.dtype(TYPE_MAP[prop[1]])
                            item_dtype = np.dtype(TYPE_MAP[prop[2]])
                            raw_count = fh.read(count_dtype.itemsize)
                            if len(raw_count) != count_dtype.itemsize:
                                raise ScanError("INVALID_PLY_RECORD")
                            count = int(
                                np.frombuffer(raw_count, dtype=count_dtype, count=1)[0]
                            )
                            if count < 0 or count > MAX_TRIANGLES * 3:
                                raise ScanError("INVALID_PLY_LIST_COUNT")
                            if (
                                element["name"] == "face"
                                and prop[-1] in ("vertex_indices", "vertex_index")
                                and count != 3
                            ):
                                raise ScanError("UNSUPPORTED_PLY_POLYGON")
                            payload_size = count * item_dtype.itemsize
                            if payload_size > file_size - fh.tell():
                                raise ScanError("INVALID_PLY_RECORD")
                            raw = fh.read(payload_size)
                            if len(raw) != payload_size:
                                raise ScanError("INVALID_PLY_RECORD")
                            values = np.frombuffer(raw, dtype=item_dtype, count=count)
                            if element["name"] == "face" and prop[-1] in (
                                "vertex_indices",
                                "vertex_index",
                            ):
                                face_indices = values
                    if element["name"] == "face":
                        if face_indices is None or len(face_indices) != 3:
                            raise ScanError("UNSUPPORTED_PLY_POLYGON")
                        if np.any(face_indices < 0) or np.any(
                            face_indices >= vertex["count"]
                        ):
                            raise ScanError("INVALID_PLY_FACE_INDEX")
                else:
                    line = fh.readline()
                    if not line or len(line) > 2048:
                        raise ScanError("INVALID_PLY_RECORD")
                    try:
                        fields = line.decode("ascii", errors="strict").split()
                        cursor = 0
                        face_indices = None
                        scalar_values = []
                        for prop in props:
                            if prop[0] == "scalar":
                                if cursor >= len(fields):
                                    raise ValueError
                                scalar_values.append(
                                    np.asarray(
                                        fields[cursor], dtype=TYPE_MAP[prop[1]]
                                    ).item()
                                )
                                cursor += 1
                            else:
                                if cursor >= len(fields):
                                    raise ValueError
                                count = int(fields[cursor])
                                cursor += 1
                                if (
                                    count < 0
                                    or count > MAX_TRIANGLES * 3
                                    or cursor + count > len(fields)
                                ):
                                    raise ValueError
                                values = np.asarray(
                                    fields[cursor : cursor + count],
                                    dtype=TYPE_MAP[prop[2]],
                                )
                                cursor += count
                                if element["name"] == "face" and prop[-1] in (
                                    "vertex_indices",
                                    "vertex_index",
                                ):
                                    face_indices = values
                        if cursor != len(fields):
                            raise ValueError
                    except (ValueError, TypeError, UnicodeError, OverflowError) as exc:
                        raise ScanError("INVALID_PLY_RECORD") from exc
                    if element["name"] == "vertex":
                        try:
                            points[_] = [
                                float(scalar_values[prop_names.index(name)])
                                for name in ("x", "y", "z")
                            ]
                        except (ValueError, IndexError) as exc:
                            raise ScanError("INVALID_VERTEX") from exc
                        if not np.isfinite(points[_]).all():
                            raise ScanError("INVALID_VERTEX")
                    if element["name"] == "face":
                        if face_indices is None or len(face_indices) != 3:
                            raise ScanError("UNSUPPORTED_PLY_POLYGON")
                        if np.any(face_indices < 0) or np.any(
                            face_indices >= vertex["count"]
                        ):
                            raise ScanError("INVALID_PLY_FACE_INDEX")

        if fh.read().strip():
            raise ScanError("UNEXPECTED_TRAILING_DATA")
        if apply_origin_offset and origin_offset is not None:
            points += origin_offset
    metadata = {
        "format": fmt.decode("ascii"),
        "comments": comments_list,
        "coordinate_frame": "PLY_COORDINATE_FRAME_V1"
        if origin_offset is not None
        else "STANDARD",
        "origin_offset": origin_offset,
    }
    if _capture_preview_faces:
        # Distinguish a validated vertex-only file from a mesh needing the fallback loader.
        if len(elements) == 1 and all(prop[0] == "scalar" for prop in vertex["properties"]):
            preview_faces = np.empty((0, 3), dtype=np.int64)
        metadata["preview_faces"] = preview_faces
    return points, metadata


def read_ply(path: Path, *, apply_origin_offset: bool = False) -> np.ndarray:
    """Read ASCII or binary little-endian PLY vertices after validating all records."""
    points, _ = read_ply_with_metadata(path, apply_origin_offset=apply_origin_offset)
    return points


def _preflight_ascii_stl(path: Path) -> None:
    """Reject non-finite ASCII STL vertices before trimesh computes face normals."""
    try:
        with path.open("rb") as source:
            for line in source:
                if len(line) > 4096:
                    raise ScanError("STL_LINE_LIMIT")
                fields = line.split()
                if not fields or fields[0].lower() != b"vertex":
                    continue
                try:
                    values = [float(value) for value in fields[1:]]
                except (ValueError, OverflowError) as exc:
                    raise ScanError("INVALID_VERTEX") from exc
                if len(values) != 3 or not np.isfinite(values).all():
                    raise ScanError("INVALID_VERTEX")
    except OSError as exc:
        raise ScanError("INVALID_SCAN_FILE_OR_SIZE") from exc


def _load_ascii_xyz(path: Path) -> np.ndarray:
    """Read bounded whitespace-delimited XYZ points from a raw .asc scan."""
    points = np.empty((MAX_POINTS, 3), dtype=np.float64)
    count = 0
    try:
        with path.open("r", encoding="ascii") as source:
            for line in source:
                fields = line.split()
                if not fields:
                    continue
                if len(fields) != 3 or count == MAX_POINTS:
                    raise ScanError("INVALID_POINT_CLOUD")
                try:
                    point = tuple(float(value) for value in fields)
                except ValueError as exc:
                    raise ScanError("INVALID_POINT_CLOUD") from exc
                if not np.isfinite(point).all():
                    raise ScanError("INVALID_POINT_CLOUD")
                if np.any(np.abs(point) > 1e7):
                    raise ScanError("COORDINATE_RANGE_LIMIT")
                points[count] = point
                count += 1
    except ScanError:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        raise ScanError("INVALID_POINT_CLOUD") from exc
    if count < 3:
        raise ScanError("INVALID_POINT_CLOUD")
    return points[:count].copy()


def _load_scan(
    path: Path,
    kind: str,
    *,
    with_face_indices: bool = False,
    _capture_preview_faces: bool = False,
) -> np.ndarray | tuple[np.ndarray, np.ndarray | None]:
    from .path_policy import _is_symlink_or_junction

    if (
        not path.is_file()
        or _is_symlink_or_junction(path)
        or path.stat().st_size > MAX_BYTES
    ):
        raise ScanError("INVALID_SCAN_FILE_OR_SIZE")
    for parent in getattr(path, "parents", ()):
        if _is_symlink_or_junction(parent):
            raise ScanError("SYMLINK_PATH_FORBIDDEN")
    chosen: np.ndarray | None = None
    preview_faces: np.ndarray | None = None
    p: np.ndarray | None = None
    if kind == "asc":
        p = _load_ascii_xyz(path)
    elif kind == "ply":
        if _capture_preview_faces:
            p, metadata = read_ply_with_metadata(path, _capture_preview_faces=True)
            preview_faces = metadata["preview_faces"]
        else:
            p = read_ply(path)
    elif kind in ("obj", "stl"):
        sampled: np.ndarray | tuple[np.ndarray, np.ndarray] | None
        if kind == "stl" and with_face_indices:
            sampled = _sample_binary_stl(path, with_face_indices=True)
        elif kind == "stl":
            sampled = _sample_binary_stl(path)
        else:
            sampled = None
        if isinstance(sampled, tuple):
            p, chosen = sampled
        else:
            p = sampled
        if p is not None:
            if (
                p.ndim != 2
                or p.shape[1] != 3
                or not (3 <= len(p) <= MAX_POINTS)
                or not np.isfinite(p).all()
            ):
                raise ScanError("INVALID_POINT_CLOUD")
            if float(np.max(np.abs(p))) > 1e7:
                raise ScanError("COORDINATE_RANGE_LIMIT")
            return (p, chosen) if with_face_indices else p
        if kind == "stl":
            _preflight_ascii_stl(path)
        if kind == "obj":
            _preflight_obj(path)
        import trimesh

        try:
            if kind == "obj":
                # OBJ material libraries can reference texture files outside the approved scan path.
                mesh = trimesh.load(
                    path, file_type=kind, force="mesh", process=False, skip_materials=True
                )
            else:
                mesh = trimesh.load(path, file_type=kind, force="mesh", process=False)
            if not isinstance(mesh, trimesh.Trimesh):
                raise ScanError("INVALID_OR_OVERSIZED_MESH")
            vertices = np.asarray(mesh.vertices, dtype=np.float64)
            if (
                vertices.ndim != 2
                or vertices.shape[1:] != (3,)
                or not (3 <= len(vertices) <= MAX_POINTS)
            ):
                raise ScanError("INVALID_OR_OVERSIZED_MESH")
            if not np.isfinite(vertices).all():
                raise ScanError("INVALID_VERTEX")
            if np.any(np.abs(vertices) > 1e7):
                raise ScanError("COORDINATE_RANGE_LIMIT")
            if len(mesh.faces) > MAX_TRIANGLES:
                raise ScanError("INVALID_OR_OVERSIZED_MESH")
            faces = np.asarray(mesh.triangles, dtype=np.float64)
            if (
                faces.ndim != 3
                or faces.shape[1:] != (3, 3)
                or not np.isfinite(faces).all()
            ):
                raise ScanError("INVALID_TRIANGLES")
            areas = np.asarray(mesh.area_faces, dtype=np.float64)
            if not np.isfinite(areas).all():
                raise ScanError("INVALID_TRIANGLES")
            if np.sum(areas) <= 0:
                raise ScanError("DEGENERATE_MESH")
            # [D] Deterministic area-weighted surface samples; never treat
            # nonuniform vertex counts as geometric measurement weights.
            seed = int.from_bytes(file_sha256(path)[:8], "big")
            rng = np.random.default_rng(seed)
            sample_count = min(MAX_POINTS, max(35_000, min(60_000, len(faces) * 8)))
            chosen = rng.choice(len(faces), size=sample_count, p=areas / np.sum(areas))
            triangles = faces[chosen]
            uv = rng.random((sample_count, 2))
            flipped = uv.sum(axis=1) > 1
            uv[flipped] = 1 - uv[flipped]
            p = (
                triangles[:, 0]
                + uv[:, 0, None] * (triangles[:, 1] - triangles[:, 0])
                + uv[:, 1, None] * (triangles[:, 2] - triangles[:, 0])
            )
        except ScanError:
            raise
        except Exception as exc:
            raise ScanError("INVALID_MESH") from exc
    else:
        raise ScanError("UNSUPPORTED_SCAN_TYPE")
    if p is None:
        raise ScanError("INVALID_POINT_CLOUD")
    if (
        p.ndim != 2
        or p.shape[1] != 3
        or not (3 <= len(p) <= MAX_POINTS)
        or not np.isfinite(p).all()
    ):
        raise ScanError("INVALID_POINT_CLOUD")
    if float(np.max(np.abs(p))) > 1e7:
        raise ScanError("COORDINATE_RANGE_LIMIT")
    if _capture_preview_faces:
        return p, preview_faces
    return (p, chosen) if with_face_indices else p


def load_scan(path: Path, kind: str) -> np.ndarray:
    return cast(np.ndarray, _load_scan(path, kind))


def load_ply_for_preview(path: Path) -> tuple[np.ndarray, np.ndarray | None]:
    """Return captured triangles, an empty array for vertex-only PLY, or None for fallback."""
    return cast(tuple[np.ndarray, np.ndarray | None], _load_scan(path, "ply", _capture_preview_faces=True))


def load_scan_with_face_indices(
    path: Path, kind: str
) -> tuple[np.ndarray, np.ndarray | None]:
    """Return legacy samples and their source face indices, or None for PLY.

    Indices refer to the unprocessed triangles read from this exact source;
    no samples, and therefore no evidence of membership, exist for many faces.
    They are not themselves a safe face-removal mask.
    """
    return cast(tuple[np.ndarray, np.ndarray | None], _load_scan(path, kind, with_face_indices=True))


def _ply_intake_counts(path: Path) -> tuple[int | None, int | None]:
    """Read source vertex and triangulated face counts for supported PLY layouts."""
    try:
        file_size = path.stat().st_size
        with path.open("rb") as source:
            if source.readline() not in (b"ply\n", b"ply\r\n"):
                return None, None
            format_line = source.readline().strip()
            if format_line not in (
                b"format ascii 1.0",
                b"format binary_little_endian 1.0",
            ):
                return None, None
            binary = format_line == b"format binary_little_endian 1.0"
            elements: list[_PlyElement] = []
            current: _PlyElement | None = None
            for _ in range(100):
                line = source.readline()
                if not line or len(line) > 1024:
                    return None, None
                fields = line.decode("ascii", errors="strict").strip().split()
                if not fields:
                    continue
                if fields[0] == "end_header":
                    break
                if fields[0] == "element" and len(fields) == 3:
                    count = int(fields[2])
                    if count < 0 or count > file_size:
                        return None, None
                    current = {"name": fields[1], "count": count, "properties": []}
                    elements.append(current)
                elif fields[0] == "property" and current is not None:
                    if len(fields) == 3:
                        current["properties"].append(("scalar", fields[1], fields[2]))
                    elif len(fields) == 5 and fields[1] == "list":
                        current["properties"].append(
                            ("list", fields[2], fields[3], fields[4])
                        )
                    else:
                        return None, None
            else:
                return None, None

            vertex_index = next(
                (i for i, item in enumerate(elements) if item["name"] == "vertex"), None
            )
            face_index = next(
                (i for i, item in enumerate(elements) if item["name"] == "face"), None
            )
            vertex_count = (
                elements[vertex_index]["count"] if vertex_index is not None else None
            )
            if vertex_count is not None and not 3 <= vertex_count <= MAX_POINTS:
                return None, None
            if face_index is None or elements[face_index]["count"] == 0:
                return vertex_count, 0
            if vertex_count is None:
                return None, None
            if elements[face_index]["count"] > MAX_TRIANGLES:
                return vertex_count, None
            if vertex_index is None or face_index < vertex_index:
                return vertex_count, None
            face_element = elements[face_index]
            list_properties = [
                prop for prop in face_element["properties"] if prop[0] == "list"
            ]
            vertex_list = next(
                (
                    prop
                    for prop in list_properties
                    if prop[3] in ("vertex_indices", "vertex_index")
                ),
                None,
            )
            if vertex_list is None:
                return vertex_count, None
            if any(
                item["name"] != "vertex" for item in elements[vertex_index:face_index]
            ):
                return vertex_count, None

            if binary:
                vertex_element = elements[vertex_index]
                try:
                    vertex_stride = sum(
                        np.dtype(TYPE_MAP[prop[1]]).itemsize
                        for prop in vertex_element["properties"]
                        if prop[0] == "scalar"
                    )
                except (KeyError, TypeError):
                    return vertex_count, None
                if len(vertex_element["properties"]) != sum(
                    prop[0] == "scalar" for prop in vertex_element["properties"]
                ):
                    return vertex_count, None
                source.seek(vertex_stride * vertex_count, 1)
                if len(list_properties) == 1:
                    start = source.tell()
                    try:
                        dtype = _ply_face_dtype(face_element["properties"])
                    except (KeyError, TypeError):
                        return vertex_count, None
                    remaining = face_element["count"]
                    valid = True
                    while remaining:
                        count = min(remaining, 65536)
                        raw = source.read(count * dtype.itemsize)
                        if len(raw) != count * dtype.itemsize or np.any(
                            np.frombuffer(raw, dtype=dtype, count=count)["count"] != 3
                        ):
                            valid = False
                            break
                        remaining -= count
                    if valid:
                        return vertex_count, face_element["count"]
                    source.seek(start)
                triangles = 0
                for _ in range(face_element["count"]):
                    face_vertices = None
                    for prop in face_element["properties"]:
                        if prop[0] == "scalar":
                            try:
                                scalar_size = np.dtype(TYPE_MAP[prop[1]]).itemsize
                            except (KeyError, TypeError):
                                return vertex_count, None
                            if scalar_size > file_size - source.tell():
                                return vertex_count, None
                            source.seek(scalar_size, 1)
                            continue
                        _, count_type, item_type, name = prop
                        try:
                            count_size = np.dtype(TYPE_MAP[count_type]).itemsize
                            item_size = np.dtype(TYPE_MAP[item_type]).itemsize
                        except (KeyError, TypeError):
                            return vertex_count, None
                        raw_count = source.read(count_size)
                        if len(raw_count) != count_size:
                            return vertex_count, None
                        count = int(
                            np.frombuffer(
                                raw_count, dtype=TYPE_MAP[count_type], count=1
                            )[0]
                        )
                        if count < 0 or count > MAX_TRIANGLES * 3:
                            return vertex_count, None
                        payload_size = count * item_size
                        if payload_size > file_size - source.tell():
                            return vertex_count, None
                        source.seek(payload_size, 1)
                        if name in ("vertex_indices", "vertex_index"):
                            face_vertices = count
                    if face_vertices is None or face_vertices < 3:
                        return vertex_count, None
                    triangles += face_vertices - 2
                    if triangles > MAX_TRIANGLES:
                        return vertex_count, None
                return vertex_count, triangles

            for _ in range(vertex_count):
                if not source.readline():
                    return vertex_count, None
            if len(face_element["properties"]) == 1 and face_element["count"] >= 10_000:
                from .rust_geometry import _get_rust_lib

                library = _get_rust_lib()
                native_counts = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None) if library else None
                if native_counts is not None:
                    start = source.tell()
                    remaining = face_element["count"]
                    valid_native = True
                    while remaining:
                        count = min(remaining, 4096)
                        lines = []
                        for _ in range(count):
                            line = source.readline(2049)
                            if not line or len(line) > 2048:
                                valid_native = False
                                break
                            lines.append(line)
                        if not valid_native:
                            break
                        payload = b"".join(lines)
                        try:
                            if native_counts(payload, len(payload), count, 2**64 - 1) != 1:
                                valid_native = False
                                break
                        except (OSError, TypeError, ValueError, OverflowError):
                            valid_native = False
                            break
                        remaining -= count
                    if valid_native:
                        return vertex_count, face_element["count"]
                    source.seek(start)
            triangles = 0
            for _ in range(face_element["count"]):
                fields = source.readline().decode("ascii", errors="strict").split()
                cursor = 0
                face_vertices = None
                for prop in face_element["properties"]:
                    if prop[0] == "scalar":
                        cursor += 1
                        continue
                    if cursor >= len(fields):
                        return vertex_count, None
                    count = int(fields[cursor])
                    cursor += 1
                    if count < 0 or cursor + count > len(fields):
                        return vertex_count, None
                    if prop[3] in ("vertex_indices", "vertex_index"):
                        face_vertices = count
                    cursor += count
                if face_vertices is None or face_vertices < 3:
                    return vertex_count, None
                triangles += face_vertices - 2
                if triangles > MAX_TRIANGLES:
                    return vertex_count, None
            return vertex_count, triangles
    except (OSError, ValueError, UnicodeError, OverflowError, KeyError):
        return None, None


def scan_intake_metadata(
    path: Path,
    kind: str,
    *,
    point_count: int | None = None,
    unit_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe file-derived intake facts and clearly mark untrusted declarations."""
    kind = kind.lower().lstrip(".")
    if kind not in {"ply", "obj", "stl"}:
        raise ScanError("UNSUPPORTED_SCAN_TYPE")
    file_size = path.stat().st_size
    source_vertex_count: int | None = None
    triangle_count: int | None = None
    point_count_basis = "AREA_WEIGHTED_SURFACE_SAMPLES"

    if kind == "ply":
        source_vertex_count, triangle_count = _ply_intake_counts(path)
        point_count_basis = "SOURCE_VERTICES"
        if point_count is None:
            point_count = source_vertex_count
    elif kind == "obj":
        vertices = 0
        triangles = 0
        try:
            with path.open("r", encoding="utf-8-sig", errors="strict") as source:
                for line in source:
                    fields = line.split("#", 1)[0].split()
                    if not fields:
                        continue
                    if fields[0] == "v" and len(fields) >= 4:
                        vertices += 1
                    elif fields[0] == "f":
                        if len(fields) < 4:
                            return {
                                "file_type": kind.upper(),
                                "file_size_bytes": file_size,
                                "point_count": point_count,
                                "point_count_basis": point_count_basis,
                                "source_vertex_count": vertices,
                                "triangle_count": None,
                                "triangle_count_status": "UNAVAILABLE",
                                "units": "UNKNOWN",
                                "unit_metadata": None,
                                "warnings": ["INVALID_OR_UNREADABLE_FACE_METADATA"],
                            }
                        triangles += len(fields) - 3
            source_vertex_count = vertices
            triangle_count = triangles
        except (OSError, UnicodeError):
            source_vertex_count, triangle_count = None, None
        if point_count is None:
            point_count = source_vertex_count
            point_count_basis = "SOURCE_VERTICES"
        if triangle_count == 0:
            point_count_basis = "SOURCE_VERTICES"
    else:
        if file_size >= 84:
            try:
                with path.open("rb") as source:
                    header = source.read(84)
                binary_count = int.from_bytes(header[80:84], "little")
                if file_size == 84 + binary_count * 50:
                    triangle_count = binary_count
            except OSError:
                pass
        if triangle_count is None:
            try:
                facets = 0
                with path.open("r", encoding="ascii", errors="strict") as source:
                    for line in source:
                        if line.lstrip().lower().startswith("facet normal "):
                            facets += 1
                triangle_count = facets if facets > 0 else None
            except (OSError, UnicodeError):
                triangle_count = None

    warnings = ["FILE_DERIVED_METADATA_NOT_INDEPENDENTLY_VERIFIED"]
    if unit_metadata is None:
        warnings.append("UNITS_NOT_DECLARED_OR_AMBIGUOUS")
    else:
        warnings.append("UNIT_DECLARATION_NOT_INDEPENDENTLY_VERIFIED")
    if source_vertex_count is None:
        warnings.append("SOURCE_VERTEX_COUNT_UNAVAILABLE")
    if triangle_count is None:
        warnings.append("TRIANGLE_COUNT_UNAVAILABLE")
    return {
        "file_type": kind.upper(),
        "file_size_bytes": file_size,
        "point_count": point_count,
        "point_count_basis": point_count_basis,
        "source_vertex_count": source_vertex_count,
        "triangle_count": triangle_count,
        "triangle_count_status": "AVAILABLE"
        if triangle_count is not None
        else "UNAVAILABLE",
        "units": unit_metadata["unit"] if unit_metadata else "UNKNOWN",
        "unit_metadata": unit_metadata,
        "warnings": warnings,
    }


def sampling_provenance(
    path: Path, kind: str, sample_count: int
) -> dict[str, Any]:
    if kind == "ply":
        return {"method": "PLY_INPUT_POINTS", "count": sample_count}
    digest = file_sha256(path)
    return {
        "method": "AREA_WEIGHTED_BARYCENTRIC",
        "count": sample_count,
        "random_seed": int.from_bytes(digest[:8], "big"),
        "source_mesh_sha256": digest.hex(),
    }


def write_binary_ply(
    path: Path,
    points: np.ndarray,
    comments: list[str] | None = None,
    *,
    double_precision: bool = False,
    origin_offset: np.ndarray | None = None,
    subtract_origin_offset: bool = False,
) -> None:
    """Export point cloud (N, 3) to compact binary little-endian PLY format (§13, S2C-419)."""
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ScanError("INVALID_POINT_CLOUD_FOR_EXPORT")

    offset_arr = None
    export_points = points
    if origin_offset is not None:
        offset_arr = np.asarray(origin_offset, dtype=np.float64).ravel()
        if (
            offset_arr.size != 3
            or not np.isfinite(offset_arr).all()
            or np.any(np.abs(offset_arr) > 1e12)
        ):
            raise ScanError("INVALID_ORIGIN_OFFSET")
        if subtract_origin_offset:
            export_points = points - offset_arr

    coordinate_magnitude = (
        float(np.max(np.abs(export_points))) if export_points.size else 0.0
    )
    coordinate_type = np.float64 if double_precision else np.float32
    dtype = np.dtype("<f8" if double_precision else "<f4")
    maximum = np.finfo(coordinate_type).max
    if not double_precision and coordinate_magnitude > float(maximum):
        raise ScanError("PLY_FLOAT32_COORDINATE_OVERFLOW")
    magnitude = coordinate_type(coordinate_magnitude)
    if magnitude == maximum:
        # At the finite endpoint only the neighboring value towards zero exists.
        ulp_mm = float(magnitude - np.nextafter(magnitude, coordinate_type(0)))
    else:
        ulp_mm = float(np.spacing(magnitude)) if coordinate_magnitude else 0.0
    precision_bound_mm = ulp_mm * np.sqrt(3.0) / 2.0
    prop_type = "double" if double_precision else "float"
    data = export_points.astype(dtype, order="C")

    n = len(points)
    header = [
        "ply",
        "format binary_little_endian 1.0",
        "comment generated by Scan2CAD Studio binary exporter",
        f"comment coordinate_dtype={dtype.name}",
        f"comment coordinate_precision_bound_mm={precision_bound_mm:.17g}",
    ]
    if offset_arr is not None:
        header.append("comment coordinate_frame=PLY_COORDINATE_FRAME_V1")
        header.append(
            f"comment origin_offset=[{offset_arr[0]:.17g}, {offset_arr[1]:.17g}, {offset_arr[2]:.17g}]"
        )
    if comments:
        for c in comments:
            header.append(f"comment {c}")
    header.extend(
        [
            f"element vertex {n}",
            f"property {prop_type} x",
            f"property {prop_type} y",
            f"property {prop_type} z",
            "end_header",
        ]
    )
    header_bytes = ("\n".join(header) + "\n").encode("ascii")
    with path.open("wb") as stream:
        stream.write(header_bytes)
        if data.size:
            stream.write(memoryview(cast(Any, data)).cast("B"))
