"""Read-only bounded 3D viewer sample, isolated from HTTP process [D].

This preview is deliberately NOT surface observability, registration, or
metrology. For mesh bounding coordinates the exact vertex extrema are used.
"""

from __future__ import annotations
import argparse
import json
import math
import os
from pathlib import Path
import tempfile
from collections.abc import Sequence
from typing import Any, cast
import numpy as np
from .importers import load_scan, load_ply_for_preview, ScanError, MAX_BYTES
from .frame_registration import transform_points, verify_document, RegistrationError
from .path_policy import open_confined, resolve_approved_path, verify_open_handle
from .upload_guard import validate_scan_signature

MAX_PREVIEW_MESH_VERTICES = 1_000_000


def _preview_boundary_edges(faces: np.ndarray, vertex_count: int) -> np.ndarray | None:
    if faces.ndim != 2 or faces.shape[1] != 3 or len(faces) == 0:
        return None

    boundary = None
    if len(faces) >= 10_000:
        from .rust_geometry import preview_boundary_keys_rust

        boundary = preview_boundary_keys_rust(faces, vertex_count)
    if boundary is None:
        if faces.min() < 0 or faces.max() >= vertex_count:
            return None
        keys = np.empty(faces.shape, dtype=np.int64)
        for column, (left, right) in enumerate(((0, 1), (1, 2), (2, 0))):
            a, b = faces[:, left], faces[:, right]
            keys[:, column] = np.minimum(a, b) | (np.maximum(a, b) << 32)
        unique, counts = np.unique(keys, return_counts=True)
        boundary = unique[counts == 1]

    # Match the order of Trimesh's packed rows before the viewer samples edges.
    return np.column_stack((boundary & 0xFFFFFFFF, boundary >> 32)).astype(np.int64, copy=False)


def preview(
    path: Path,
    kind: str,
    scale: float,
    max_points: int,
    registration: dict[str, Any] | None = None,
    roi: dict[str, Any] | None = None,
    max_mesh_faces: int = 0,
) -> dict[str, Any]:
    if not math.isfinite(scale) or not 0 < scale <= 1e6:
        raise ValueError("INVALID_CALIBRATION")
    if not 100 <= max_points <= 500_000:
        raise ValueError("INVALID_PREVIEW_BUDGET")
    if type(max_mesh_faces) is not int or not 0 <= max_mesh_faces <= 500_000:
        raise ValueError("INVALID_VR_MESH_BUDGET")
    if kind == "ply" and max_mesh_faces:
        source_points, preview_faces = load_ply_for_preview(path)
    else:
        source_points, preview_faces = load_scan(path, kind), None
    pts = transform_points(source_points * scale, registration)
    lower = pts.min(axis=0)
    upper = pts.max(axis=0)
    source = "ALL_RAW_PLY_POINTS"
    open_boundary = None
    sampled_mesh = None
    load_ply_mesh = (
        kind == "ply" and max_mesh_faces > 0
        and (preview_faces is None or preview_faces.size > 0)
    )
    if kind in ("obj", "stl") or load_ply_mesh:
        import trimesh

        # Binary STL stores three independent vertex records per triangle.
        # Welding duplicates first keeps large real-world scans below the
        # preview vertex budget while preserving their exact mesh envelope.
        mesh: Any | None
        if preview_faces is not None:
            mesh = trimesh.Trimesh(vertices=source_points, faces=preview_faces, process=True)
        else:
            mesh = cast(
                Any,
                trimesh.load(
                    path,
                    file_type=kind,
                    force="mesh" if kind in ("obj", "stl") else None,
                    process=True,
                ),
            )
        # PLY can contain only points; do not force an invented triangle mesh.
        if kind == "ply" and (not hasattr(mesh, "faces") or len(mesh.faces) == 0):
            mesh = None
        if mesh is not None:
            vertices = np.asarray(mesh.vertices, dtype=np.float64)
        else:
            vertices = np.empty((0, 3), dtype=np.float64)
        if mesh is not None and (
            vertices.ndim != 2
            or vertices.shape[1] != 3
            or not 3 <= len(vertices) <= MAX_PREVIEW_MESH_VERTICES
            or not np.isfinite(vertices).all()
        ):
            raise ScanError("INVALID_MESH_VERTICES")
        if mesh is not None:
            exact = transform_points(vertices * scale, registration)
            lower = np.minimum(lower, exact.min(axis=0))
            upper = np.maximum(upper, exact.max(axis=0))
            source = "EXACT_MESH_VERTEX_ENVELOPE"
        if mesh is not None and hasattr(mesh, "faces") and len(mesh.faces):
            mesh_faces = np.asarray(mesh.faces, dtype=np.int64)
            edges = _preview_boundary_edges(mesh_faces, len(vertices))
            if edges is None:
                counts = np.bincount(mesh.edges_unique_inverse)
                edges = mesh.edges_unique[counts == 1]
            edge_count = len(edges)
            if edge_count > 256:
                edges = edges[np.linspace(0, edge_count - 1, 256, dtype=np.int64)]
            midpoints = vertices[edges].mean(axis=1)
            shown = (
                transform_points(midpoints * scale, registration)
                if len(midpoints)
                else midpoints
            )
            open_boundary = {
                "edge_count": int(edge_count),
                "display_points": shown.round(5).tolist(),
            }
            if max_mesh_faces:
                from .viewer_preview import sample_mesh_for_viewer

                # Keep the interactive view conversion bounded even when
                # an imported scan has millions of triangles. These are
                # existing faces, not synthetic hole-filling.
                vr_faces = mesh_faces
                source_faces = int(len(vr_faces))
                if source_faces > 500_000:
                    vr_faces = vr_faces[
                        np.linspace(0, source_faces - 1, 500_000, dtype=np.int64)
                    ]
                mesh_result = sample_mesh_for_viewer(
                    exact,
                    vr_faces,
                    seed=42,
                    max_display_faces=max_mesh_faces,
                    max_display_points=max_points,
                    _round_vertices=True,
                )
                sampled_mesh = {
                    "display_vertices": mesh_result["display_vertices"],
                    "display_faces": mesh_result["display_faces"],
                    "display_triangle_count": len(mesh_result["display_faces"]),
                    "display_mesh_source_face_count": source_faces,
                    "display_mesh_lod": "REAL_SOURCE_TRIANGLES_SAMPLED_NOT_COMPLETE",
                }
    if len(pts) <= max_points and roi is None:
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0:
            raise ValueError("POINTS_MUST_BE_NONEMPTY_NX3")
        if not np.isfinite(pts).all():
            raise ValueError("POINTS_CONTAIN_NONFINITE_VALUES")
        sample_res = {"sampling_method": "IDENTITY_WITHIN_BUDGET"}
        sampled = pts.round(5)
    else:
        from .viewer_preview import sample_point_cloud_feature_aware

        sample_res = sample_point_cloud_feature_aware(
            pts, max_points=max_points, roi_box=roi
        )
        sampled = np.asarray(sample_res["display_points"], dtype=np.float64)
    return {
        **(sampled_mesh or {}),
        "status": "PREVIEW_ONLY",
        "source_kind": kind,
        "total_sampled_surface_points": int(len(pts)),
        "display_point_count": len(sampled),
        "display_points": sampled.round(5).tolist(),
        "open_boundary": open_boundary,
        "bounds": {
            "min": lower.round(7).tolist(),
            "max": upper.round(7).tolist(),
            "extents": (upper - lower).round(7).tolist(),
            "source": source,
        },
        "feature_points_preserved": sample_res.get("feature_points_preserved", 0),
        "roi_points_preserved": sample_res.get("roi_points_preserved", 0),
        "sampling_method": sample_res.get("sampling_method", "FEATURE_AWARE_LOD"),
        "warnings": ["NOT_METROLOGY", "NOT_SURFACE_OBSERVABILITY"]
        + ([] if registration else ["NOT_A_CONFIRMED_PART_LOCAL_FRAME"]),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--kind", choices=["ply", "obj", "stl"], required=True)
    ap.add_argument("--scale", type=float, required=True)
    ap.add_argument("--max-points", type=int, required=True)
    ap.add_argument("--mesh-faces", type=int, default=0)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--registration", type=Path)
    ap.add_argument("--roi", type=Path)
    ap.add_argument("--workspace-root", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        workspace = args.workspace_root.resolve(strict=True)
        if (
            not workspace.is_dir()
            or resolve_approved_path(workspace, [workspace], must_exist=True) is None
        ):
            raise ValueError("UNAPPROVED_WORKER_WORKSPACE")
        if resolve_approved_path(args.source, [workspace], must_exist=True) is None:
            raise ValueError("UNAPPROVED_WORKER_SOURCE")
        if (
            args.registration
            and resolve_approved_path(args.registration, [workspace], must_exist=True)
            is None
        ):
            raise ValueError("UNAPPROVED_WORKER_REGISTRATION")
        if (
            args.roi
            and resolve_approved_path(args.roi, [workspace], must_exist=True) is None
        ):
            raise ValueError("UNAPPROVED_WORKER_ROI")
        if resolve_approved_path(args.output, [workspace], must_exist=False) is None:
            raise ValueError("UNAPPROVED_WORKER_OUTPUT")
        if args.registration:
            fd = open_confined(args.registration, workspace, os.O_RDONLY)
            with os.fdopen(fd, "rb") as registration_file:
                if os.fstat(registration_file.fileno()).st_size > 1_000_000:
                    raise ValueError("REGISTRATION_SIZE_LIMIT")
                registration = json.loads(
                    registration_file.read(1_000_001).decode("utf-8")
                )
        else:
            registration = None
        if args.roi:
            roi_fd = open_confined(args.roi, workspace, os.O_RDONLY)
            with os.fdopen(roi_fd, "rb") as roi_file:
                if os.fstat(roi_file.fileno()).st_size > 100_000:
                    raise ValueError("ROI_SIZE_LIMIT")
                roi_data = json.loads(roi_file.read(100_001).decode("utf-8"))
        else:
            roi_data = None
        source_fd = open_confined(args.source, workspace, os.O_RDONLY)
        staged_source = None
        try:
            with os.fdopen(source_fd, "rb") as source_stream:
                if os.fstat(source_stream.fileno()).st_size > MAX_BYTES:
                    raise ScanError("FILE_SIZE_LIMIT")
                staged_fd, staged_name = tempfile.mkstemp(
                    prefix=".worker-preview-", suffix="." + args.kind, dir=workspace
                )
                staged_source = Path(staged_name)
                try:
                    verify_open_handle(staged_fd, workspace)
                    with os.fdopen(staged_fd, "wb") as staged_stream:
                        copied = 0
                        while True:
                            chunk = source_stream.read(1024 * 1024)
                            if not chunk:
                                break
                            copied += len(chunk)
                            if copied > MAX_BYTES:
                                raise ScanError("FILE_SIZE_LIMIT")
                            staged_stream.write(chunk)
                except Exception:
                    try:
                        os.close(staged_fd)
                    except OSError:
                        pass
                    raise
            validate_scan_signature(staged_source, args.kind)
            result = preview(
                staged_source,
                args.kind,
                args.scale,
                args.max_points,
                registration,
                roi=roi_data,
                max_mesh_faces=args.mesh_faces,
            )
        finally:
            if staged_source is not None:
                staged_source.unlink(missing_ok=True)
    except (ValueError, ScanError, TypeError, OSError, RegistrationError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}))
        return 2
    try:
        output_fd = open_confined(
            args.output, workspace, os.O_WRONLY | os.O_CREAT | os.O_EXCL
        )
        with os.fdopen(output_fd, "w", encoding="utf-8", newline="\n") as output_stream:
            output_stream.write(
                json.dumps(
                    result, sort_keys=True, allow_nan=False, separators=(",", ":")
                )
                + "\n"
            )
    except OSError as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}))
        return 2
    print(
        json.dumps({"status": "PREVIEW_ONLY", "points": result["display_point_count"]})
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
