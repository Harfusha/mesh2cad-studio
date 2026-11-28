"""Never-promoted partial point cloud from unverified PCVR stereopairs.

Point coordinates are generated in aligned Unity object-local metres; output is
a *provisional* right-handed millimetre PLY. Requires a calibrated source scan,
but it is not an independently validated geometric registration.
"""

from __future__ import annotations

import numpy as np

from .quest_capture import CaptureError

MAX_REVIEW_POINTS = 25_000


def provisional_ply(flat_unity_mm: list[float] | np.ndarray) -> tuple[bytes, int]:
    a = np.asarray(flat_unity_mm, dtype=np.float64)
    if a.ndim != 1 or a.size == 0 or a.size % 3 or a.size > MAX_REVIEW_POINTS * 12:
        raise CaptureError("QUEST_OBSERVATION_POINT_LIMIT")
    points = a.reshape((-1, 3))
    if not np.isfinite(points).all() or np.max(np.abs(points)) > 400:
        raise CaptureError("QUEST_OBSERVATION_BOUNDS_INVALID")
    # Deduplicate 2mm voxels without hallucinating a continuous surface.
    voxels = np.floor(points / 2.0).astype(np.int64)
    _, indices = np.unique(voxels, axis=0, return_index=True)
    subset = points[np.sort(indices)[:MAX_REVIEW_POINTS]]
    # Unity left-handed coordinates -> Scan2CAD right-handed, each in mm.
    subset = subset * np.asarray([1.0, 1.0, -1.0])
    header = (
        "ply\nformat ascii 1.0\n"
        "comment scan2cad_quest_status REVIEW_ONLY_UNCALIBRATED_CAMERA_POSES\n"
        "comment scan2cad_quest_provenance EXPERIMENTAL_STEREO_TRIANGULATION\n"
        f"element vertex {len(subset)}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "element face 0\nproperty list uchar int vertex_indices\n"
        "end_header\n"
    )
    vertices = "".join(f"{x:.3f} {y:.3f} {z:.3f}\n" for x, y, z in subset)
    return (header + vertices).encode("ascii"), int(len(subset))


def parse_provisional_ply(raw: bytes) -> np.ndarray:
    """Parse ONLY our own bounded ASCII review format, without CAD promotion.

    Never accept arbitrary PLY semantics or face meshes from the client.
    Geometry returned here is still unverified camera evidence (millimetres).
    """
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 12_000_000:
        raise CaptureError("QUEST_OBSERVATION_FORMAT_INVALID")
    marker = b"end_header\n"
    end = raw.find(marker)
    if end < 0 or end > 1024:
        raise CaptureError("QUEST_OBSERVATION_FORMAT_INVALID")
    try:
        header = raw[: end + len(marker)].decode("ascii")
        if (
            not header.startswith("ply\nformat ascii 1.0\n")
            or "comment scan2cad_quest_status REVIEW_ONLY_UNCALIBRATED_CAMERA_POSES\n"
            not in header
            or "element face 0\n" not in header
            or "property float x\nproperty float y\nproperty float z\n" not in header
        ):
            raise CaptureError("QUEST_OBSERVATION_PROVENANCE_INVALID")
        vertex_lines = [
            line for line in header.splitlines() if line.startswith("element vertex ")
        ]
        if len(vertex_lines) != 1:
            raise CaptureError("QUEST_OBSERVATION_HEADER_INVALID")
        count = int(vertex_lines[0].split()[-1])
        if not 1 <= count <= MAX_REVIEW_POINTS:
            raise CaptureError("QUEST_OBSERVATION_POINT_LIMIT")
        lines = raw[end + len(marker) :].decode("ascii").splitlines()
        if len(lines) != count:
            raise CaptureError("QUEST_OBSERVATION_COUNT_MISMATCH")
        coords = []
        for line in lines:
            parts = line.split()
            if len(parts) != 3:
                raise CaptureError("QUEST_OBSERVATION_VERTEX_INVALID")
            coords.append([float(x) for x in parts])
        vertices = np.asarray(coords, dtype=np.float64)
    except (UnicodeError, ValueError, OverflowError) as exc:
        raise CaptureError("QUEST_OBSERVATION_FORMAT_INVALID") from exc
    if (
        vertices.shape != (count, 3)
        or not np.isfinite(vertices).all()
        or np.max(np.abs(vertices)) > 400
    ):
        raise CaptureError("QUEST_OBSERVATION_BOUNDS_INVALID")
    return vertices
