"""Cheap upload-boundary checks that run before mesh parsers or decoders."""

from __future__ import annotations

from pathlib import Path


MAX_SCAN_UPLOAD_BYTES = 128 * 1024 * 1024
MAX_SCAN_VERTICES = 500_000
MAX_SCAN_TRIANGLES = 2_000_000


class UploadRejected(ValueError):
    pass


_NEUTRAL_MEDIA_TYPES = {"application/octet-stream", "binary/octet-stream"}
_MEDIA_TYPE_KINDS = {
    "application/ply": "ply",
    "application/x-ply": "ply",
    "model/ply": "ply",
    "application/x-wavefront-obj": "obj",
    "model/obj": "obj",
    "model/stl": "stl",
    "application/sla": "stl",
}
_COMPRESSED_SIGNATURES = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"PK\x07\x08",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ\x00",
    b"\x28\xb5\x2f\xfd",
    b"7z\xbc\xaf'\x1c",
    b"Rar!\x1a\x07",
)


def validate_scan_media_type(
    kind: str, content_type: str | None, *, content_encoding: str | None = None
) -> None:
    kind = kind.lower().lstrip(".")
    if kind not in {"ply", "obj", "stl"}:
        raise UploadRejected("UNSUPPORTED_SCAN_TYPE")
    encoding = (content_encoding or "identity").strip().lower()
    if encoding not in {"", "identity"}:
        raise UploadRejected("UNSUPPORTED_CONTENT_ENCODING")
    media_type = (
        (content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    )
    if media_type in _NEUTRAL_MEDIA_TYPES or media_type == "text/plain":
        return
    if _MEDIA_TYPE_KINDS.get(media_type) != kind:
        raise UploadRejected("MIME_EXTENSION_MISMATCH")


def validate_scan_signature(
    path: str | Path, kind: str, *, max_bytes: int = MAX_SCAN_UPLOAD_BYTES
) -> None:
    kind = kind.lower().lstrip(".")
    source = Path(path)
    try:
        size = source.stat().st_size
        with source.open("rb") as stream:
            prefix = stream.read(16)
    except OSError as exc:
        raise UploadRejected("INVALID_SCAN_FILE") from exc
    if size <= 0:
        raise UploadRejected("EMPTY_SCAN")
    if size > max_bytes:
        raise UploadRejected("FILE_SIZE_LIMIT")
    if any(prefix.startswith(signature) for signature in _COMPRESSED_SIGNATURES):
        raise UploadRejected("COMPRESSED_OR_ARCHIVE_INPUT")
    if kind == "ply" and not prefix.startswith((b"ply\n", b"ply\r\n")):
        raise UploadRejected("INVALID_PLY_MAGIC")
    if kind not in {"ply", "obj", "stl"}:
        raise UploadRejected("UNSUPPORTED_SCAN_TYPE")
    if kind == "ply":
        preflight_ply_face_count(source)
    elif kind == "obj":
        _preflight_obj_counts(source)
    else:
        _preflight_stl_count(source, size)


def preflight_ply_face_count(path: Path) -> int:
    elements: dict[str, int] = {}
    try:
        with path.open("rb") as stream:
            if stream.readline(6) not in (b"ply\n", b"ply\r\n"):
                raise UploadRejected("INVALID_PLY_MAGIC")
            for _ in range(16_384):
                line = stream.readline(1025)
                if not line or len(line) > 1024:
                    raise UploadRejected("INVALID_PLY_HEADER")
                if line.rstrip(b"\r\n") == b"end_header":
                    break
                try:
                    fields = line.decode("ascii", errors="strict").split()
                except UnicodeError as exc:
                    raise UploadRejected("INVALID_PLY_HEADER") from exc
                if fields and fields[0] == "element":
                    if len(fields) != 3 or fields[1] in elements:
                        raise UploadRejected("INVALID_PLY_HEADER")
                    try:
                        count = int(fields[2], 10)
                    except ValueError as exc:
                        raise UploadRejected("INVALID_PLY_ELEMENT_COUNT") from exc
                    if count < 0:
                        raise UploadRejected("INVALID_PLY_ELEMENT_COUNT")
                    elements[fields[1]] = count
            else:
                raise UploadRejected("INVALID_PLY_HEADER")
    except OSError as exc:
        raise UploadRejected("INVALID_SCAN_FILE") from exc
    if "vertex" not in elements:
        raise UploadRejected("MISSING_VERTEX_ELEMENT")
    if elements["vertex"] > MAX_SCAN_VERTICES:
        raise UploadRejected("VERTEX_COUNT_LIMIT")
    faces = elements.get("face", 0)
    if faces > MAX_SCAN_TRIANGLES:
        raise UploadRejected("TRIANGLE_COUNT_LIMIT")
    return faces


def _preflight_obj_counts(path: Path) -> None:
    vertices = triangles = 0
    try:
        with path.open("r", encoding="utf-8-sig", errors="strict") as stream:
            while True:
                line = stream.readline(4097)
                if not line:
                    break
                if len(line) > 4096:
                    raise UploadRejected("OBJ_LINE_LIMIT")
                fields = line.split("#", 1)[0].split()
                if not fields:
                    continue
                if fields[0] == "v":
                    vertices += 1
                    if vertices > MAX_SCAN_VERTICES:
                        raise UploadRejected("VERTEX_COUNT_LIMIT")
                elif fields[0] == "f":
                    if len(fields) < 4:
                        raise UploadRejected("INVALID_FACE")
                    triangles += len(fields) - 3
                    if triangles > MAX_SCAN_TRIANGLES:
                        raise UploadRejected("TRIANGLE_COUNT_LIMIT")
    except UnicodeError as exc:
        raise UploadRejected("INVALID_OBJ_ENCODING") from exc
    except OSError as exc:
        raise UploadRejected("INVALID_SCAN_FILE") from exc
    if vertices == 0:
        raise UploadRejected("MISSING_VERTEX_ELEMENT")
    if vertices < 3:
        raise UploadRejected("POINT_COUNT_LIMIT")
    if triangles == 0:
        raise UploadRejected("MISSING_FACE_ELEMENT")


def _preflight_stl_count(path: Path, size: int) -> None:
    try:
        with path.open("rb") as stream:
            header = stream.read(84)
        if len(header) < 84:
            raise UploadRejected("INVALID_STL_HEADER")
        count = int.from_bytes(header[80:84], "little")
        if size == 84 + count * 50:
            if count == 0:
                raise UploadRejected("DEGENERATE_MESH")
            if count > MAX_SCAN_TRIANGLES:
                raise UploadRejected("TRIANGLE_COUNT_LIMIT")
            return
        if header[:5].lower() != b"solid":
            raise UploadRejected("INVALID_STL_SIZE")
        facets = 0
        with path.open("rb") as stream:
            while True:
                line = stream.readline(4097)
                if not line:
                    break
                if len(line) > 4096:
                    raise UploadRejected("STL_LINE_LIMIT")
                if line.lstrip().lower().startswith(b"facet normal"):
                    facets += 1
                    if facets > MAX_SCAN_TRIANGLES:
                        raise UploadRejected("TRIANGLE_COUNT_LIMIT")
        if facets == 0:
            raise UploadRejected("INVALID_STL_HEADER")
    except OSError as exc:
        raise UploadRejected("INVALID_SCAN_FILE") from exc
