"""Persistent, conservative workflow for aligning independent scans."""

from __future__ import annotations

import json
import math
import sqlite3
import tempfile
from collections.abc import Sequence
from enum import Enum
from pathlib import Path
from typing import Any, cast

import numpy as np

from .importers import (
    MAX_BYTES,
    MAX_POINTS,
    MAX_TRIANGLES,
    ScanError,
    _ply_intake_counts,
    load_scan,
    write_binary_ply,
)
from .multiscan_state import AlignmentViewState, alignment_view_records
from .multiscan_registration import (
    INITIAL_SEARCH_GATE_FRACTION,
    MAX_ACCEPTED_RMS_FRACTION,
    MAX_REGISTRATION_POINTS,
    MIN_ACCEPTED_OVERLAP_FRACTION,
    MIN_REGISTRATION_POINTS,
    MUTUAL_CORRESPONDENCE_TOLERANCE_FRACTION,
    optimize_pose_graph,
    propose_pairwise_alignment,
)
from .scan_units import normalize_scan_points
from .store import Conflict, Corrupt, Store, ident, utc
from .rust_geometry import rust_library_loaded, voxel_downsample_rust


MAX_MULTISCAN_ASSETS = 8
MAX_MULTISCAN_FACES = MAX_TRIANGLES
MAX_MULTISCAN_VERTICES = MAX_POINTS
JsonObject = dict[str, Any]


class _MeshMergeFallback(ValueError):
    """A valid observed point artifact can replace a mesh that exceeds intake limits."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _checked_merged_face_count(face_counts: Sequence[int | np.ndarray]) -> int:
    """Keep merged assets within the same face ceiling accepted on re-import."""
    face_count = sum(
        item if isinstance(item, int) else len(item) for item in face_counts
    )
    if face_count > MAX_MULTISCAN_FACES:
        raise _MeshMergeFallback("MULTISCAN_FACE_COUNT_LIMIT")
    return face_count


def _checked_merged_vertex_count(vertex_counts: Sequence[int | np.ndarray]) -> int:
    """Bound merged mesh vertices by the importer point-count contract."""
    vertex_count = sum(
        item if isinstance(item, int) else len(item) for item in vertex_counts
    )
    if vertex_count > MAX_MULTISCAN_VERTICES:
        raise _MeshMergeFallback("MULTISCAN_VERTEX_COUNT_LIMIT")
    return vertex_count


def _validate_staged_multiscan_ply(path: Path) -> dict[str, int]:
    """Read the staged artifact through the same parser and limits as re-import."""
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES:
        raise ScanError("INVALID_SCAN_FILE_OR_SIZE")
    points = load_scan(path, "ply")
    vertex_count, face_count = _ply_intake_counts(path)
    if vertex_count is None or vertex_count != len(points):
        raise ScanError("PLY_COUNTS_UNAVAILABLE")
    return {"point_count": int(len(points)), "face_count": int(face_count or 0)}


def _load_surface_mesh(path: Path, kind: str) -> JsonObject | None:
    """Read original triangles when available; point-only scans stay point-only."""
    import trimesh

    try:
        mesh = trimesh.load(path, file_type=kind, force="mesh", process=False)
    except Exception:
        return None
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        return None
    if len(mesh.faces) > MAX_MULTISCAN_FACES:
        raise ValueError("MULTISCAN_SURFACE_TOO_LARGE")
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if (
        vertices.ndim != 2
        or vertices.shape[1] != 3
        or faces.ndim != 2
        or faces.shape[1] != 3
        or not np.isfinite(vertices).all()
        or faces.min() < 0
        or faces.max() >= len(vertices)
    ):
        raise ValueError("MULTISCAN_SURFACE_INVALID")
    return {"vertices": vertices, "faces": faces}


def _surface_summary(rows: list[JsonObject]) -> JsonObject:
    face_counts = [
        len(row["surface_mesh"]["faces"]) if row["surface_mesh"] is not None else 0
        for row in rows
    ]
    with_surface = sum(count > 0 for count in face_counts)
    if with_surface == len(rows):
        status = "READY"
    elif with_surface == 0:
        status = "POINTS_ONLY"
    else:
        status = "MIXED_INPUTS"
    return {
        "status": status,
        "source_mesh_count": with_surface,
        "source_scan_count": len(rows),
        "source_face_count": int(sum(face_counts)),
    }


def _multiscan_preview(
    rows: list[JsonObject], transforms: list[list[list[float]] | None]
) -> JsonObject:
    if not rows or len(transforms) != len(rows):
        raise Corrupt("MULTISCAN_TRANSFORM_SOURCE_MISMATCH")
    preview_clouds = []
    aligned_asset_ids = []
    unresolved_asset_ids = []
    alignment_views = []
    for row, matrix_doc in zip(rows, transforms):
        if matrix_doc is None:
            unresolved_asset_ids.append(row["asset_id"])
            alignment_views.append(
                AlignmentViewState(
                    row["asset_id"],
                    "UNRESOLVED",
                    None,
                    reason="ALIGNMENT_NOT_AVAILABLE",
                ).to_document()
            )
            continue
        matrix = _rigid_matrix(matrix_doc)
        if matrix is None:
            raise Corrupt("MULTISCAN_TRANSFORM_INVALID")
        cloud = row["points"] @ matrix[:3, :3].T + matrix[:3, 3]
        take = min(len(cloud), max(1, 5000 // len(rows)))
        indices = np.linspace(0, len(cloud) - 1, take, dtype=np.int64)
        preview_clouds.append(cloud[indices])
        aligned_asset_ids.append(row["asset_id"])
        alignment_views.append(
            AlignmentViewState(
                row["asset_id"], "ALIGNED", matrix.tolist()
            ).to_document()
        )
    if not preview_clouds:
        raise Corrupt("MULTISCAN_PREVIEW_HAS_NO_ALIGNED_SOURCES")
    points = np.concatenate(preview_clouds, axis=0)
    bounds_min, bounds_max = points.min(axis=0), points.max(axis=0)
    return {
        "status": "PREVIEW_ONLY",
        "alignment_state": "PARTIAL" if unresolved_asset_ids else "ALIGNED",
        "aligned_asset_ids": aligned_asset_ids,
        "unresolved_asset_ids": unresolved_asset_ids,
        "alignment_views": alignment_views,
        "display_points": points.tolist(),
        "display_point_count": int(len(points)),
        "total_sampled_surface_points": int(sum(len(row["points"]) for row in rows)),
        "bounds": {
            "min": bounds_min.tolist(),
            "max": bounds_max.tolist(),
            "center": ((bounds_max + bounds_min) / 2).tolist(),
            "extents": (bounds_max - bounds_min).tolist(),
        },
        "units": "mm"
        if all(row["scale"] is not None for row in rows)
        else "source_units",
    }


class _SurfaceEquivalence(str, Enum):
    EQUIVALENT = "EQUIVALENT"
    DIFFERENT = "DIFFERENT"
    UNCERTAIN = "UNCERTAIN"


def _equivalent_tessellated_surface(
    left_vertices: np.ndarray,
    left_faces: np.ndarray,
    right_vertices: np.ndarray,
    right_faces: np.ndarray,
    tolerance: float,
) -> _SurfaceEquivalence:
    """Classify same-surface meshes; only a positive proof permits omission."""
    from scipy.spatial import cKDTree  # type: ignore[import-untyped]

    if (
        not len(left_faces)
        or not len(right_faces)
        or tolerance <= 0
        or not np.isfinite(tolerance)
    ):
        return _SurfaceEquivalence.UNCERTAIN
    try:
        left_vertices = np.asarray(left_vertices, dtype=np.float64)
        right_vertices = np.asarray(right_vertices, dtype=np.float64)
        left_faces = np.asarray(left_faces, dtype=np.int64)
        right_faces = np.asarray(right_faces, dtype=np.int64)
        if (
            left_vertices.ndim != 2
            or right_vertices.ndim != 2
            or left_vertices.shape[1:] != (3,)
            or right_vertices.shape[1:] != (3,)
            or left_faces.ndim != 2
            or right_faces.ndim != 2
            or left_faces.shape[1:] != (3,)
            or right_faces.shape[1:] != (3,)
            or not np.isfinite(left_vertices).all()
            or not np.isfinite(right_vertices).all()
            or left_faces.min() < 0
            or right_faces.min() < 0
            or left_faces.max() >= len(left_vertices)
            or right_faces.max() >= len(right_vertices)
        ):
            return _SurfaceEquivalence.UNCERTAIN
        if (
            not np.isfinite(left_vertices).all()
            or not np.isfinite(right_vertices).all()
        ):
            return _SurfaceEquivalence.UNCERTAIN
    except (TypeError, ValueError, OverflowError):
        return _SurfaceEquivalence.UNCERTAIN

    left_min, left_max = left_vertices.min(axis=0), left_vertices.max(axis=0)
    right_min, right_max = right_vertices.min(axis=0), right_vertices.max(axis=0)
    if (
        max(
            float(np.max(np.abs(left_min - right_min))),
            float(np.max(np.abs(left_max - right_max))),
        )
        > tolerance
    ):
        return _SurfaceEquivalence.DIFFERENT

    def face_data(
        vertices: np.ndarray, faces: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, tuple[int, int], np.ndarray] | None:
        triangles = vertices[faces]
        normals = np.cross(
            triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
        )
        lengths = np.linalg.norm(normals, axis=1)
        scale = max(float(np.ptp(vertices, axis=0).max()), 1.0)
        if not np.isfinite(lengths).all() or np.any(
            lengths <= np.finfo(np.float64).eps * scale * scale * 16
        ):
            return None
        areas = lengths * 0.5
        centroids = triangles.mean(axis=1)
        # Edge incidence detects boundary and non-manifold differences without
        # depending on triangle order or the number of triangles in a tessellation.
        edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        edges.sort(axis=1)
        _, incidence = np.unique(edges, axis=0, return_counts=True)
        topology = (
            int(np.count_nonzero(incidence == 1)),
            int(np.count_nonzero(incidence > 2)),
        )
        return areas, centroids, topology, normals / lengths[:, None]

    left_data = face_data(left_vertices, left_faces)
    right_data = face_data(right_vertices, right_faces)
    if left_data is None or right_data is None:
        return _SurfaceEquivalence.UNCERTAIN
    left_areas, left_centroids, left_topology, left_normals = left_data
    right_areas, right_centroids, right_topology, right_normals = right_data
    area_left, area_right = float(left_areas.sum()), float(right_areas.sum())
    area_tolerance = max(
        tolerance * tolerance * 16.0, max(area_left, area_right) * 1e-10
    )
    if abs(area_left - area_right) > area_tolerance:
        return _SurfaceEquivalence.DIFFERENT
    if left_topology != right_topology:
        return _SurfaceEquivalence.UNCERTAIN

    try:
        left_triangles = left_vertices[left_faces]
        right_triangles = right_vertices[right_faces]
        if len(left_faces) == len(right_faces):
            target_tree = cKDTree(right_centroids)
            used = set()
            exact_tessellation = True
            cyclic_orders = ((0, 1, 2), (1, 2, 0), (2, 0, 1))
            for triangle, center in zip(left_triangles, left_centroids):
                candidates = target_tree.query_ball_point(center, r=tolerance)
                matches = []
                for candidate in candidates:
                    target = right_triangles[candidate]
                    if any(
                        np.all(
                            np.linalg.norm(triangle - target[list(order)], axis=1)
                            <= tolerance
                        )
                        for order in cyclic_orders
                    ):
                        matches.append(int(candidate))
                if len(matches) != 1 or matches[0] in used:
                    exact_tessellation = False
                    break
                used.add(matches[0])
            if exact_tessellation and len(used) == len(right_faces):
                return _SurfaceEquivalence.EQUIVALENT

        # Different tessellations need a geometric coverage proof. Finite
        # point samples can miss a small changed patch, so compare clipped
        # triangle areas in each source face's plane, in both directions.
        def signed_area(polygon: np.ndarray) -> float:
            if len(polygon) < 3:
                return 0.0
            x, y = polygon[:, 0], polygon[:, 1]
            return float(0.5 * np.sum(x * np.roll(y, -1) - y * np.roll(x, -1)))

        def clipped_area(subject: np.ndarray, clip: np.ndarray, epsilon: float) -> float:
            orientation = 1.0 if signed_area(clip) >= 0.0 else -1.0
            polygon = [point for point in subject]
            for start, end in zip(clip, np.roll(clip, -1, axis=0)):
                if not polygon:
                    return 0.0
                edge = end - start

                def side(point: np.ndarray) -> float:
                    delta = point - start
                    return float(
                        orientation * (edge[0] * delta[1] - edge[1] * delta[0])
                    )

                output = []
                previous = polygon[-1]
                previous_side = side(previous)
                for current in polygon:
                    current_side = side(current)
                    previous_inside = previous_side >= -epsilon
                    current_inside = current_side >= -epsilon
                    if previous_inside != current_inside:
                        denominator = previous_side - current_side
                        if abs(denominator) > np.finfo(np.float64).eps:
                            fraction = previous_side / denominator
                            output.append(previous + fraction * (current - previous))
                    if current_inside:
                        output.append(current)
                    previous, previous_side = current, current_side
                polygon = output
            return abs(signed_area(np.asarray(polygon))) if len(polygon) >= 3 else 0.0

        def covered(
            source_triangles: np.ndarray,
            source_normals: np.ndarray,
            target_triangles: np.ndarray,
            target_centroids: np.ndarray,
            target_normals: np.ndarray,
        ) -> bool:
            if len(source_triangles) + len(target_triangles) > 100_000:
                return False
            tree = cKDTree(target_centroids)
            target_radii = np.linalg.norm(
                target_triangles - target_centroids[:, None, :],
                axis=2,
            ).max(axis=1)
            max_target_radius = float(target_radii.max())
            candidate_pairs = 0
            for triangle, normal in zip(source_triangles, source_normals):
                center = triangle.mean(axis=0)
                source_radius = float(np.linalg.norm(triangle - center, axis=1).max())
                candidates = tree.query_ball_point(
                    center, source_radius + max_target_radius + tolerance
                )
                candidate_pairs += len(candidates)
                if not candidates or candidate_pairs > 1_000_000:
                    return False

                edge = triangle[1] - triangle[0]
                edge_length = float(np.linalg.norm(edge))
                if edge_length <= np.finfo(np.float64).eps:
                    return False
                axis_u = edge / edge_length
                axis_v = np.cross(normal, axis_u)
                source_2d_3d = triangle - center
                source_2d = np.column_stack(
                    (source_2d_3d @ axis_u, source_2d_3d @ axis_v)
                )
                source_area = abs(signed_area(source_2d))
                if not math.isfinite(source_area) or source_area <= 0.0:
                    return False

                perimeter = float(
                    sum(
                        np.linalg.norm(triangle[(index + 1) % 3] - triangle[index])
                        for index in range(3)
                    )
                )
                area_slack = max(
                    tolerance * perimeter * 2.0 + tolerance * tolerance * 16.0,
                    source_area * 1e-12,
                )
                numeric_epsilon = (
                    np.finfo(np.float64).eps * max(perimeter, 1.0) ** 2 * 32.0
                )
                covered_area = 0.0
                for candidate in candidates:
                    target_normal = target_normals[candidate]
                    if float(np.dot(normal, target_normal)) < 1.0 - 1e-8:
                        continue
                    target = target_triangles[candidate]
                    if float(np.max(np.abs((target - center) @ normal))) > tolerance:
                        continue
                    target_delta = target - center
                    target_2d = np.column_stack(
                        (target_delta @ axis_u, target_delta @ axis_v)
                    )
                    covered_area += clipped_area(source_2d, target_2d, numeric_epsilon)
                    if covered_area > source_area + area_slack:
                        return False
                if abs(source_area - covered_area) > area_slack:
                    return False
            return True

        if not covered(
            left_triangles,
            left_normals,
            right_triangles,
            right_centroids,
            right_normals,
        ):
            return _SurfaceEquivalence.UNCERTAIN
        if not covered(
            right_triangles, right_normals, left_triangles, left_centroids, left_normals
        ):
            return _SurfaceEquivalence.UNCERTAIN
    except (ValueError, OverflowError, ImportError):
        return _SurfaceEquivalence.UNCERTAIN
    return _SurfaceEquivalence.EQUIVALENT


def _merge_observed_meshes(
    rows: list[JsonObject], transforms: list[list[list[float]] | None]
) -> bytes:
    """Combine observed triangles; collapse only proven duplicate tessellations."""
    import trimesh
    from scipy.spatial import cKDTree

    if len(rows) != len(transforms) or not rows:
        raise Corrupt("MULTISCAN_TRANSFORM_SOURCE_MISMATCH")
    vertices = []
    faces = []
    sources = []
    for source_index, (row, matrix_doc) in enumerate(zip(rows, transforms)):
        mesh = row["surface_mesh"]
        matrix = _rigid_matrix(matrix_doc)
        if matrix is None:
            raise Corrupt("MULTISCAN_TRANSFORM_INVALID")
        source_vertices = np.asarray(mesh["vertices"], dtype=np.float64)
        source_faces = np.asarray(mesh["faces"], dtype=np.int64)
        if (
            source_vertices.ndim != 2
            or source_vertices.shape[1] != 3
            or source_faces.ndim != 2
            or source_faces.shape[1] != 3
            or not len(source_faces)
            or not np.isfinite(source_vertices).all()
            or source_faces.min() < 0
            or source_faces.max() >= len(source_vertices)
        ):
            raise Corrupt("MULTISCAN_SURFACE_INVALID")
        transformed = source_vertices @ matrix[:3, :3].T + matrix[:3, 3]
        if not np.isfinite(transformed).all() or (
            transformed.size and float(np.max(np.abs(transformed))) > 1e7
        ):
            raise Corrupt("MULTISCAN_TRANSFORMED_COORDINATE_INVALID")
        vertices.append(transformed)
        faces.append(source_faces)
        sources.append(np.full(len(transformed), source_index, dtype=np.int16))

    all_points = np.concatenate(vertices)
    diagonal = float(np.linalg.norm(np.ptp(all_points, axis=0)))
    # Registration uses float32 scan samples. This tolerance only joins
    # vertices separated by float representation noise at this model scale.
    tolerance = max(
        diagonal * 1e-7,
        float(np.max(np.abs(all_points))) * float(np.finfo(np.float32).eps) * 2,
    )

    # A coarse and a refined copy of the same surface can have different
    # triangle indices. Omit a source only when the classifier positively proves
    # equivalence; DIFFERENT and UNCERTAIN both preserve the source.
    ranked = sorted(
        range(len(vertices)),
        key=lambda index: (-len(faces[index]), -len(vertices[index]), index),
    )
    kept: list[int] = []
    for candidate in ranked:
        if any(
            _equivalent_tessellated_surface(
                vertices[candidate],
                rows[candidate]["surface_mesh"]["faces"],
                vertices[existing],
                rows[existing]["surface_mesh"]["faces"],
                float(tolerance),
            )
            is _SurfaceEquivalence.EQUIVALENT
            for existing in kept
        ):
            continue
        kept.append(candidate)
    vertices = [vertices[index] for index in kept]
    faces = [faces[index] for index in kept]
    sources = [sources[index] for index in kept]
    _checked_merged_face_count(faces)
    _checked_merged_vertex_count(vertices)
    points = np.concatenate(vertices)
    source_ids = np.concatenate(sources)
    all_faces_parts: list[np.ndarray] = []
    offset = 0
    for source_vertices, source_faces in zip(vertices, faces):
        all_faces_parts.append(source_faces + offset)
        offset += len(source_vertices)
    all_faces = np.concatenate(all_faces_parts)
    pairs = cKDTree(points).query_pairs(tolerance, output_type="ndarray")
    if len(pairs) > MAX_MULTISCAN_FACES:
        raise _MeshMergeFallback("MULTISCAN_WELD_CANDIDATE_LIMIT")
    parent = np.arange(len(points), dtype=np.int64)
    component_sources = np.left_shift(np.int16(1), source_ids.astype(np.int16))
    component_radius = np.zeros(len(points), dtype=np.float64)

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = int(parent[index])
        return index

    for left, right in pairs:
        left = int(left)
        right = int(right)
        if source_ids[left] == source_ids[right]:
            continue
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            # Keep each weld within one vertex per source and within the
            # original pair tolerance; pairwise chains must not widen it.
            if component_sources[left_root] & component_sources[right_root]:
                continue
            root_distance = float(
                np.linalg.norm(points[left_root] - points[right_root])
            )
            if (
                root_distance
                + component_radius[left_root]
                + component_radius[right_root]
                > tolerance
            ):
                continue
            parent[right_root] = left_root
            component_sources[left_root] |= component_sources[right_root]
            component_radius[left_root] = max(
                component_radius[left_root],
                root_distance + component_radius[right_root],
            )
    roots = np.asarray([find(i) for i in range(len(points))], dtype=np.int64)
    unique_roots, inverse = np.unique(roots, return_inverse=True)
    merged_vertices = np.zeros((len(unique_roots), 3), dtype=np.float64)
    counts = np.bincount(inverse)
    np.add.at(merged_vertices, inverse, points)
    merged_vertices /= counts[:, None]
    if not np.isfinite(merged_vertices).all() or (
        merged_vertices.size and float(np.max(np.abs(merged_vertices))) > 1e7
    ):
        raise Corrupt("MULTISCAN_MERGED_COORDINATE_INVALID")
    merged_faces = inverse[all_faces]
    nondegenerate = (
        (merged_faces[:, 0] != merged_faces[:, 1])
        & (merged_faces[:, 1] != merged_faces[:, 2])
        & (merged_faces[:, 0] != merged_faces[:, 2])
    )
    merged_faces = merged_faces[nondegenerate]
    # Sort only a copy for unoriented duplicate keys. Sorting actual triangle
    # indices destroys winding and can turn a closed surface into zero volume.
    _, unique_face_indices = np.unique(
        np.sort(merged_faces, axis=1), axis=0, return_index=True
    )
    merged_faces = merged_faces[np.sort(unique_face_indices)]
    if not len(merged_faces):
        raise _MeshMergeFallback("MULTISCAN_MESH_HAS_NO_VALID_FACES")
    if len(merged_faces) > MAX_MULTISCAN_FACES:
        raise _MeshMergeFallback("MULTISCAN_FACE_COUNT_LIMIT")
    combined = trimesh.Trimesh(
        vertices=merged_vertices, faces=merged_faces, process=False
    )
    output = trimesh.exchange.ply.export_ply(combined, encoding="binary_little_endian")
    if len(output) > MAX_BYTES:
        raise _MeshMergeFallback("MULTISCAN_FILE_SIZE_LIMIT")
    return cast(bytes, output)


def _pose_residual(left: np.ndarray, right: np.ndarray) -> tuple[float, float]:
    relative = left[:3, :3] @ right[:3, :3].T
    angle = np.degrees(np.arccos(np.clip((np.trace(relative) - 1.0) / 2.0, -1.0, 1.0)))
    translation = np.linalg.norm(left[:3, 3] - right[:3, 3])
    return float(angle), float(translation)


def _assets(
    store: Store, project_id: str, asset_ids: list[str]
) -> tuple[list[JsonObject], JsonObject | None]:
    if not 2 <= len(asset_ids) <= MAX_MULTISCAN_ASSETS or len(set(asset_ids)) != len(
        asset_ids
    ):
        raise ValueError("MULTISCAN_REQUIRES_2_TO_8_UNIQUE_SCANS")
    with store.connect() as c:
        rows = []
        for asset_id in asset_ids:
            asset = store.row(c, "assets", asset_id, project_id)
            if asset["kind"] not in ("ply", "obj", "stl"):
                raise ValueError("UNSUPPORTED_SCAN_TYPE")
            raw = store.read_checked(
                project_id, asset["relative_path"], asset["sha256"]
            )
            with tempfile.TemporaryDirectory(prefix="scan2cad-verified-source-") as tmp:
                path = Path(tmp) / ("source." + asset["kind"])
                path.write_bytes(raw)
                points = load_scan(path, asset["kind"])
                surface_mesh = _load_surface_mesh(path, asset["kind"])
            cal = c.execute(
                "SELECT scale,reference_id,created_at,evidence_json FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, project_id),
            ).fetchone()
            scale = float(cal["scale"]) if cal else None
            evidence = {}
            if cal:
                try:
                    evidence = json.loads(cal["evidence_json"] or "{}")
                except (TypeError, ValueError):
                    raise Corrupt("CALIBRATION_EVIDENCE_INVALID")
                if (
                    not isinstance(evidence, dict)
                    or not isinstance(evidence.get("method"), str)
                    or not evidence["method"]
                    or not isinstance(evidence.get("source_coordinate_unit"), str)
                    or not isinstance(evidence.get("status"), str)
                ):
                    raise Corrupt("CALIBRATION_EVIDENCE_INVALID")
            uncertainty = evidence.get("calibration_uncertainty_mm")
            normalized = normalize_scan_points(
                points,
                scale_mm_per_source_unit=scale,
                source_coordinate_unit=evidence.get("source_coordinate_unit"),
                calibration_provenance={
                    "reference_id": cal["reference_id"],
                    "method": evidence["method"],
                    "evidence_status": evidence["status"],
                }
                if cal
                else None,
                calibration_uncertainty_mm=uncertainty,
                calibration_uncertainty=evidence.get("uncertainty") if cal else None,
            )
            points = (
                normalized.canonical_mm_points
                if normalized.canonical_mm_points is not None
                else np.asarray(points, dtype=np.float64)
            )
            if surface_mesh is not None and normalized.canonical_mm_points is not None:
                if normalized.calibrated_scale is None:
                    raise Corrupt("MULTISCAN_CALIBRATED_SCALE_MISSING")
                surface_mesh = {
                    **surface_mesh,
                    "vertices": np.asarray(surface_mesh["vertices"], dtype=np.float64)
                    * normalized.calibrated_scale,
                }
            rows.append(
                {
                    "asset_id": asset_id,
                    "sha256": asset["sha256"],
                    "original_name": asset["original_name"],
                    "points": points,
                    "canonical_mm_points": normalized.canonical_mm_points,
                    "surface_mesh": surface_mesh,
                    "scale": normalized.calibrated_scale,
                    "source_coordinate_unit": normalized.source_coordinate_unit,
                    "canonical_coordinate_unit": "mm"
                    if normalized.canonical_mm_points is not None
                    else None,
                    "calibration_created_at": cal["created_at"] if cal else None,
                    "calibration_provenance": normalized.calibration_provenance,
                    "calibration_uncertainty_mm": normalized.calibration_uncertainty_mm,
                    "calibration_uncertainty": normalized.calibration_uncertainty,
                    "calibration_status": normalized.status,
                    "calibration_reason": normalized.reason,
                    "byte_count": len(raw),
                }
            )
    if any(
        row["scale"] is not None
        and (not math.isfinite(row["scale"]) or row["scale"] <= 0)
        for row in rows
    ):
        return rows, {
            "status": "NEEDS_REVIEW",
            "reason": "INVALID_CALIBRATION",
            "candidate_created": False,
        }
    known = [row["scale"] for row in rows if row["scale"] is not None]
    if len(known) != len(rows):
        return rows, {
            "status": "NEEDS_REVIEW",
            "reason": "CALIBRATION_MISSING",
            "candidate_created": False,
            "needs_user_input": True,
            "next_action": "PROVIDE_PHYSICAL_SCALE",
            "next_question": (
                "Změřte a zadejte konkrétní fyzický rozměr pro každý sken "
                "(např. vzdálenost mezi dvěma označenými body), aby bylo možné "
                "určit měřítko v mm."
            ),
        }
    # A calibration scale converts source units to millimeters. Different
    # conversion factors are valid when the canonical physical coordinates agree.
    return rows, None


def _source_record(row: JsonObject) -> JsonObject:
    provenance = row.get("calibration_provenance") or {}
    binding = None
    if row.get("scale") is not None and provenance.get("reference_id") is not None:
        binding = {
            "scale_mm_per_source_unit": float(row["scale"]),
            "calibration_reference": provenance["reference_id"],
            "calibration_created_at": row.get("calibration_created_at"),
        }
    return {
        "asset_id": row["asset_id"],
        "sha256": row["sha256"],
        "original_name": row["original_name"],
        "calibration_binding": binding,
    }


def _source_record_matches(row: JsonObject, source: JsonObject) -> bool:
    return bool(
        _source_record(row)["calibration_binding"]
        == source.get("calibration_binding")
    )


def _rigid_matrix(value: object) -> np.ndarray | None:
    try:
        matrix = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
        return None
    rotation = matrix[:3, :3]
    if (
        not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5, rtol=0)
        or not np.isclose(np.linalg.det(rotation), 1.0, atol=1e-5, rtol=0)
        or not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=1e-8, rtol=0)
    ):
        return None
    return matrix


def multiscan_asset_provenance(
    store: Store, project_id: str, asset: JsonObject
) -> JsonObject | None:
    """Return verified registration lineage for a confirmed merged scan asset."""
    with store.connect() as c:
        workflows = c.execute(
            "SELECT id,status,payload FROM workflows WHERE project_id=? AND type='MULTISCAN_REGISTRATION'",
            (project_id,),
        ).fetchall()

    matches = []
    for workflow in workflows:
        try:
            payload = json.loads(workflow["payload"])
        except (TypeError, ValueError):
            raise Corrupt("INVALID_MULTISCAN_PROVENANCE") from None
        if isinstance(payload, dict) and payload.get("derived_asset_id") == asset["id"]:
            matches.append((workflow, payload))
    if not matches:
        return None
    if len(matches) != 1:
        raise Corrupt("AMBIGUOUS_MULTISCAN_PROVENANCE")

    workflow, payload = matches[0]
    sources = payload.get("sources")
    transforms = payload.get("transforms")
    asset_digest = asset.get("sha256")
    if (
        workflow["status"] != "CONFIRMED"
        or payload.get("status") != "CONFIRMED"
        or payload.get("derived_sha256") != asset_digest
        or not isinstance(sources, list)
        or not 2 <= len(sources) <= 8
        or not isinstance(transforms, list)
        or len(transforms) != len(sources)
    ):
        raise Corrupt("INVALID_MULTISCAN_PROVENANCE")

    source_ids = []
    verified_sources = []
    for source in sources:
        if not isinstance(source, dict):
            raise Corrupt("INVALID_MULTISCAN_PROVENANCE")
        source_id, digest, original_name = (
            source.get("asset_id"),
            source.get("sha256"),
            source.get("original_name"),
        )
        if (
            not isinstance(source_id, str)
            or not source_id
            or not isinstance(digest, str)
            or len(digest) != 64
            or any(ch not in "0123456789abcdef" for ch in digest)
            or not isinstance(original_name, str)
        ):
            raise Corrupt("INVALID_MULTISCAN_PROVENANCE")
        with store.connect() as c:
            row = store.row(c, "assets", source_id, project_id)
        if row["sha256"] != digest or row["original_name"] != original_name:
            raise Corrupt("MULTISCAN_SOURCE_CHANGED")
        store.read_checked(project_id, row["relative_path"], digest)
        source_ids.append(source_id)
        verified_sources.append(
            {"asset_id": source_id, "sha256": digest, "original_name": original_name}
        )
    if len(set(source_ids)) != len(source_ids):
        raise Corrupt("INVALID_MULTISCAN_PROVENANCE")

    verified_transforms = []
    for transform in transforms:
        matrix = _rigid_matrix(transform)
        if matrix is None:
            raise Corrupt("INVALID_MULTISCAN_TRANSFORM")
        verified_transforms.append(matrix.tolist())

    unknown_regions = payload.get("unknown_regions")
    if not isinstance(unknown_regions, (str, list)):
        raise Corrupt("INVALID_MULTISCAN_PROVENANCE")
    return {
        "workflow_id": workflow["id"],
        "status": "CONFIRMED",
        "source_asset_ids": source_ids,
        "source_scans": verified_sources,
        "source_sha256s": [source["sha256"] for source in verified_sources],
        "transforms": verified_transforms,
        "pairwise": payload.get("pairwise", []),
        "confidence_estimate": payload.get("confidence_estimate"),
        "confidence_label": payload.get(
            "confidence_label", "Orientační odhad registrace, nikoli měření."
        ),
        "unknown_regions": unknown_regions,
        "derived_asset_id": asset["id"],
        "derived_sha256": asset_digest,
    }


def confirmed_registration_for_asset(
    store: Store, project_id: str, asset_id: str
) -> JsonObject | None:
    """Return source clouds in the confirmed PART_LOCAL frame for one source asset."""
    with store.connect() as connection:
        workflows = connection.execute(
            "SELECT id,payload FROM workflows WHERE project_id=? "
            "AND type='MULTISCAN_REGISTRATION' AND status='CONFIRMED' "
            "ORDER BY updated_at DESC,id DESC",
            (project_id,),
        ).fetchall()

    for workflow in workflows:
        try:
            payload = json.loads(workflow["payload"])
        except (TypeError, ValueError) as exc:
            raise Corrupt("MULTISCAN_CONFIRMED_PAYLOAD_INVALID") from exc
        if payload.get("derived_asset_id") == asset_id:
            # This asset already contains the transformed source views.
            return {
                "workflow_id": workflow["id"],
                "already_merged": True,
                "source_ids": [
                    source.get("asset_id")
                    for source in payload.get("sources", [])
                    if isinstance(source, dict)
                ],
            }
        sources = payload.get("sources")
        transforms = payload.get("transforms")
        if not isinstance(sources, list) or asset_id not in [
            item.get("asset_id") for item in sources if isinstance(item, dict)
        ]:
            continue
        if (
            not isinstance(transforms, list)
            or len(transforms) != len(sources)
            or any(_rigid_matrix(matrix) is None for matrix in transforms)
        ):
            raise Corrupt("MULTISCAN_CONFIRMED_TRANSFORMS_INVALID")
        source_ids = [item.get("asset_id") for item in sources]
        if not all(isinstance(item, str) and item for item in source_ids) or len(
            set(source_ids)
        ) != len(source_ids):
            raise Corrupt("MULTISCAN_CONFIRMED_SOURCES_INVALID")
        rows, blocked = _assets(store, project_id, source_ids)
        if blocked:
            raise Conflict("MULTISCAN_CONFIRMED_SOURCE_UNAVAILABLE")
        for source, current in zip(sources, rows):
            if current["sha256"] != source.get("sha256"):
                raise Conflict("MULTISCAN_SOURCE_CHANGED")
            if not _source_record_matches(current, source):
                raise Conflict("MULTISCAN_CALIBRATION_CHANGED")
        return {
            "workflow_id": workflow["id"],
            "source_ids": source_ids,
            "sources": rows,
            "transforms": [_rigid_matrix(matrix) for matrix in transforms],
        }
    return None


def _save_input_required(
    store: Store,
    project_id: str,
    expected_revision: int,
    rows: list[JsonObject],
    transforms: list[np.ndarray | None],
    pairwise: list[JsonObject],
    reason: str,
    unresolved_asset_ids: list[str],
) -> JsonObject:
    if len(transforms) < len(rows):
        transforms = [*transforms, *([None] * (len(rows) - len(transforms)))]
    matrix_docs = [
        matrix.tolist() if matrix is not None else None for matrix in transforms
    ]
    preview = _multiscan_preview(rows, matrix_docs)
    surface = _surface_summary(rows)
    sources = [_source_record(row) for row in rows]
    confidence_values = [
        item["confidence"]
        for item in pairwise
        if isinstance(item.get("confidence"), (int, float)) and math.isfinite(float(item["confidence"]))
    ]
    confidence = float(np.mean(confidence_values)) if confidence_values else None
    workflow_id = ident("workflow")
    if reason == "ALIGNMENT_RESIDUAL_HIGH":
        question = (
            "Nedokážu spolehlivě sladit tyto pohledy. Jde o stejný díl ve stejném měřítku? "
            "Pokud ano, upravte zarovnání v náhledu."
        )
    else:
        question = (
            "Zachycují všechny nahrané skeny tentýž díl? Nejasné pohledy dolaďte v náhledu; "
            "pokud si nejste jistí, přidejte další překrývající se sken."
        )
    payload = {
        "sources": sources,
        "transforms": matrix_docs,
        "initial_transforms": matrix_docs,
        "alignment_views": alignment_view_records([row["asset_id"] for row in rows], matrix_docs, pairwise),
        "pairwise": pairwise,
        "source_asset_ids": [row["asset_id"] for row in rows],
        "confidence_estimate": confidence,
        "confidence_label": "Automatické zarovnání je nejisté; náhled není potvrzený.",
        "unknown_regions": "Zakryté a nenaskenované plochy zůstávají neznámé.",
        "surface_mesh": surface,
        "candidate_created": False,
        "alignment_state": "NEEDS_USER_INPUT",
        "needs_user_input": True,
        "next_action": "ADJUST_UNRESOLVED_VIEWS",
        "unresolved_asset_ids": list(dict.fromkeys(unresolved_asset_ids)),
        "initial_unresolved_asset_ids": list(dict.fromkeys(unresolved_asset_ids)),
        "initial_next_question": question,
        "next_question": question,
        "reason": reason,
    }
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                "MULTISCAN_REGISTRATION",
                "REVIEW_REQUIRED",
                "MULTISCAN_REVIEW",
                json.dumps(payload, sort_keys=True, allow_nan=False),
                utc(),
                utc(),
            ),
        )
        revision = store.bump(c, project_id, project["revision"])
        store.event(
            c,
            project_id,
            "MULTISCAN_ALIGNMENT_REQUIRES_INPUT",
            {
                "workflow_id": workflow_id,
                "asset_ids": [row["asset_id"] for row in rows],
                "reason": reason,
                "revision": revision,
            },
        )
    return {
        "status": "REVIEW_REQUIRED",
        "project_id": project_id,
        "workflow_id": workflow_id,
        "revision": revision,
        "sources": sources,
        "pairwise": pairwise,
        "confidence_estimate": confidence,
        "confidence_label": payload["confidence_label"],
        "unknown_regions": payload["unknown_regions"],
        "surface_mesh": surface,
        "candidate_created": False,
        "alignment_state": payload["alignment_state"],
        "needs_user_input": True,
        "unresolved_asset_ids": payload["unresolved_asset_ids"],
        "next_action": payload["next_action"],
        "source_asset_ids": payload["source_asset_ids"],
        "next_question": question,
        "reason": reason,
        "preview": preview,
    }


def propose_multiscan(
    store: Store, project_id: str, expected_revision: int, asset_ids: list[str]
) -> JsonObject:
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "project_id": project_id}
    # Search all pairwise overlaps before deciding which views are connected.
    # A bridge may occur after the view it connects in the user's import order.
    matrices: list[np.ndarray | None] = [np.eye(4)] + [None] * (len(rows) - 1)
    pairwise: list[JsonObject] = []
    accepted: list[tuple[int, int, np.ndarray, float, JsonObject]] = []
    suggestions: list[tuple[int, int, np.ndarray, float, JsonObject]] = []
    relative_edges: list[JsonObject] = []
    diagonal = max(float(np.linalg.norm(np.ptp(row["points"], axis=0))) for row in rows)
    translation_tolerance = max(diagonal * 0.01, 1e-4)
    for moving_index, row in enumerate(rows[1:], start=1):
        for reference_index in range(moving_index):
            reference = rows[reference_index]
            result = propose_pairwise_alignment(reference["points"], row["points"])
            detail = {
                "reference_asset_id": reference["asset_id"],
                "moving_asset_id": row["asset_id"],
                **{
                    k: (None if isinstance(v, (float, np.floating)) and not math.isfinite(float(v)) else v)
                    for k, v in result.items() if k != "matrix"
                },
                "method": "PCA_INITIALIZED_MUTUAL_NEAREST_NEIGHBOR_ICP",
                "limits": {
                    "minimum_points_per_scan": MIN_REGISTRATION_POINTS,
                    "maximum_points_per_scan": MAX_REGISTRATION_POINTS,
                    "initial_search_gate_fraction_of_pair_diagonal": INITIAL_SEARCH_GATE_FRACTION,
                    "mutual_correspondence_tolerance_fraction_of_pair_diagonal": MUTUAL_CORRESPONDENCE_TOLERANCE_FRACTION,
                    "minimum_overlap_fraction": MIN_ACCEPTED_OVERLAP_FRACTION,
                    "maximum_rms_fraction_of_pair_diagonal": MAX_ACCEPTED_RMS_FRACTION,
                },
            }
            if reference["scale"] is not None and detail.get("rms_source_units_estimate") is not None:
                detail["rms_mm_estimate"] = detail["rms_source_units_estimate"]
            pairwise.append(detail)
            matrix = _rigid_matrix(result.get("matrix"))
            raw_confidence = detail.get("confidence")
            confidence = float(raw_confidence) if isinstance(raw_confidence, (int, float)) else 0.0
            if matrix is None:
                if result.get("status") == "ALIGNED":
                    detail.update(status="NEEDS_REVIEW", reason="INVALID_PAIRWISE_TRANSFORM")
                continue
            edge = (reference_index, moving_index, matrix, confidence, detail)
            if result.get("status") == "ALIGNED" and 0.0 < confidence <= 1.0:
                accepted.append(edge)
                relative_edges.append({
                    "from_idx": reference_index, "to_idx": moving_index,
                    "relative_matrix": matrix.tolist(), "weight": confidence,
                })
            else:
                if result.get("status") == "ALIGNED":
                    detail.update(status="NEEDS_REVIEW", reason="INVALID_PAIRWISE_CONFIDENCE")
                suggestions.append(edge)

    # Maximum-confidence spanning tree anchored at the first scan.
    selected_details: dict[int, JsonObject] = {}
    while True:
        frontier = [
            edge for edge in accepted
            if (matrices[edge[0]] is None) != (matrices[edge[1]] is None)
        ]
        if not frontier:
            break
        source, target, matrix, _, detail = max(
            frontier, key=lambda e: (e[3], -e[0], -e[1])
        )
        if matrices[source] is not None:
            parent, child, relative = source, target, matrix
        else:
            parent, child, relative = target, source, np.linalg.inv(matrix)
        parent_pose = matrices[parent]
        assert parent_pose is not None
        matrices[child] = parent_pose @ relative
        detail["selected_for_asset_id"] = rows[child]["asset_id"]
        detail["registration_parent_asset_id"] = rows[parent]["asset_id"]
        selected_details[child] = detail

    # Compare every usable measured edge against the anchored solution.
    conflicts = False
    for target in range(1, len(rows)):
        incoming = [edge for edge in accepted if edge[1] == target]
        errors = []
        for source, _, matrix, _, detail in incoming:
            source_pose, target_pose = matrices[source], matrices[target]
            if source_pose is not None and target_pose is not None:
                errors.append(_pose_residual(source_pose @ matrix, target_pose))
        if not incoming:
            continue
        rotation_error = max((value[0] for value in errors), default=0.0)
        translation_error = max((value[1] for value in errors), default=0.0)
        conflict = rotation_error > 3.0 or translation_error > translation_tolerance
        conflicts = conflicts or conflict
        status = "CONFLICT" if conflict else (
            "CONSISTENT" if len(errors) >= 2 else "NOT_APPLICABLE"
        )
        selected = selected_details.get(target, incoming[0][4])
        evidence = {
            "status": status, "compared_pose_count": len(errors),
            "reference_asset_id": selected.get("registration_parent_asset_id", selected["reference_asset_id"]),
            "worst_rotation_error_degrees": rotation_error,
            "rotation_tolerance_degrees": 3.0,
            "worst_translation_error_coordinate_units": translation_error,
            "translation_tolerance_coordinate_units": translation_tolerance,
            "coordinate_unit": rows[target].get("canonical_coordinate_unit") or "UNKNOWN",
        }
        for _, _, _, _, detail in incoming:
            detail["cycle_consistency"] = dict(evidence)

    unresolved = [index for index, matrix in enumerate(matrices) if matrix is None]
    if conflicts:
        # A conflicting cycle cannot identify its bad edge without more evidence.
        for index in range(1, len(rows)):
            review_detail = selected_details.get(index)
            pose = matrices[index]
            if review_detail is not None and pose is not None:
                review_detail["suggested_transform"] = pose.tolist()
                review_detail["suggested_for_asset_id"] = rows[index]["asset_id"]
                review_detail["review_reason"] = "AMBIGUOUS_ALIGNMENT"
        matrices = [matrices[0]] + [None] * (len(rows) - 1)
        return _save_input_required(
            store, project_id, expected_revision, rows, matrices, pairwise,
            "AMBIGUOUS_ALIGNMENT", [row["asset_id"] for row in rows[1:]],
        )
    if unresolved:
        # An uncertain edge is only a suggestion when its other endpoint is anchored.
        for index in unresolved:
            options: list[tuple[float, np.ndarray, JsonObject]] = []
            for source, target, matrix, confidence, detail in suggestions:
                if target == index and matrices[source] is not None:
                    options.append((confidence, matrices[source] @ matrix, detail))
                elif source == index and matrices[target] is not None:
                    options.append((confidence, matrices[target] @ np.linalg.inv(matrix), detail))
            if options:
                _, proposed, detail = max(options, key=lambda item: item[0])
                detail["suggested_transform"] = proposed.tolist()
                detail["suggested_for_asset_id"] = rows[index]["asset_id"]
        unresolved_ids = [rows[index]["asset_id"] for index in unresolved]
        failures = [
            detail.get("reason") for detail in pairwise
            if detail.get("reference_asset_id") in unresolved_ids or detail.get("moving_asset_id") in unresolved_ids
        ]
        reason = next(
            (kind for kind in ("SCALE_CONFLICT", "AMBIGUOUS_ALIGNMENT", "LOW_CONFIDENCE", "ALIGNMENT_RESIDUAL_HIGH") if kind in failures),
            next((kind for kind in failures if kind), "LOW_OVERLAP"),
        )
        return _save_input_required(
            store, project_id, expected_revision, rows, matrices, pairwise,
            reason, unresolved_ids,
        )
    resolved_matrices = [matrix for matrix in matrices if matrix is not None]
    pose_graph = optimize_pose_graph(
        cast(list[np.ndarray | list[list[float]]], resolved_matrices), relative_edges
    )
    pose_graph_summary = {
        "status": pose_graph["status"],
        "iterations": pose_graph["iterations"],
        "initial_translation_rms_coordinate_units": pose_graph[
            "initial_translation_rms_coordinate_units"
        ],
        "final_translation_rms_coordinate_units": pose_graph[
            "final_translation_rms_coordinate_units"
        ],
        "initial_rotation_rms_degrees": pose_graph["initial_rotation_rms_degrees"],
        "final_rotation_rms_degrees": pose_graph["final_rotation_rms_degrees"],
        "translation_coordinate_unit": (
            "mm"
            if all(row["canonical_coordinate_unit"] == "mm" for row in rows)
            else "source_units"
        ),
        "applied": False,
    }
    if pose_graph["status"] == "OPTIMIZED":
        optimized = [_rigid_matrix(matrix) for matrix in pose_graph["optimized_poses"]]
        if len(optimized) == len(resolved_matrices) and all(
            matrix is not None for matrix in optimized
        ):
            optimized_poses = [matrix for matrix in optimized if matrix is not None]
            translation_tolerance = max(diagonal * 0.01, 1e-4)
            # Keep both absolute poses and every measured pair inside the reviewed bounds.
            within_reviewed_pose_bounds = all(
                _pose_residual(original, updated)[0] <= 3.0
                and _pose_residual(original, updated)[1] <= translation_tolerance
                for original, updated in zip(
                    resolved_matrices, optimized_poses, strict=True
                )
            )
            within_reviewed_edge_bounds = True
            for relative_edge in relative_edges:
                predicted = (
                    np.linalg.inv(optimized_poses[relative_edge["from_idx"]])
                    @ optimized_poses[relative_edge["to_idx"]]
                )
                rotation_error, translation_error = _pose_residual(
                    np.asarray(relative_edge["relative_matrix"], dtype=np.float64),
                    predicted,
                )
                if rotation_error > 3.0 or translation_error > translation_tolerance:
                    within_reviewed_edge_bounds = False
                    break
            if within_reviewed_pose_bounds and within_reviewed_edge_bounds:
                resolved_matrices = optimized_poses
                pose_graph_summary["applied"] = True
            else:
                unresolved_asset_ids = [row["asset_id"] for row in rows[1:]]
                for index in range(1, len(rows)):
                    review_detail = selected_details.get(index)
                    pose = resolved_matrices[index]
                    if review_detail is not None:
                        review_detail["suggested_transform"] = pose.tolist()
                        review_detail["suggested_for_asset_id"] = rows[index]["asset_id"]
                        review_detail["review_reason"] = "POSE_GRAPH_OUTSIDE_REVIEWED_BOUNDS"
                return _save_input_required(
                    store,
                    project_id,
                    expected_revision,
                    rows,
                    [resolved_matrices[0]] + [None] * (len(rows) - 1),
                    pairwise,
                    "AMBIGUOUS_ALIGNMENT",
                    unresolved_asset_ids,
                )
    preview = _multiscan_preview(
        rows, [matrix.tolist() for matrix in resolved_matrices]
    )
    surface = _surface_summary(rows)
    workflow_id = ident("workflow")
    sources = [_source_record(row) for row in rows]
    matrix_docs = [matrix.tolist() for matrix in resolved_matrices]
    mean_confidence = float(np.mean([edge[3] for edge in accepted]))
    alignment_views = alignment_view_records(asset_ids, matrix_docs, pairwise)
    payload = {
        "sources": sources,
        "transforms": matrix_docs,
        "initial_transforms": matrix_docs,
        "alignment_views": alignment_views,
        "alignment_state": "ALIGNED",
        "needs_user_input": True,
        "next_action": "REVIEW_ALIGNMENT_AND_CONFIRM",
        "initial_unresolved_asset_ids": [],
        "pairwise": pairwise,
        "confidence_estimate": mean_confidence,
        "confidence_label": "Orientační odhad registrace, nikoli měření.",
        "pose_graph_optimization": pose_graph_summary,
        "unknown_regions": "Zakryté nebo nenaskenované plochy zůstávají neznámé.",
        "surface_mesh": surface,
        "candidate_created": False,
    }
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                "MULTISCAN_REGISTRATION",
                "REVIEW_REQUIRED",
                "MULTISCAN_REVIEW",
                json.dumps(payload, sort_keys=True, allow_nan=False),
                utc(),
                utc(),
            ),
        )
        revision = store.bump(c, project_id, project["revision"])
        store.event(
            c,
            project_id,
            "MULTISCAN_ALIGNMENT_PROPOSED",
            {"workflow_id": workflow_id, "asset_ids": asset_ids, "revision": revision},
        )
    return {
        "status": "REVIEW_REQUIRED",
        "project_id": project_id,
        "workflow_id": workflow_id,
        "revision": revision,
        "sources": sources,
        "pairwise": pairwise,
        "confidence_estimate": mean_confidence,
        "confidence_label": payload["confidence_label"],
        "unknown_regions": payload["unknown_regions"],
        "surface_mesh": surface,
        "candidate_created": False,
        "alignment_views": alignment_views,
        "alignment_state": "ALIGNED",
        "needs_user_input": True,
        "preview": preview,
        "pose_graph_optimization": pose_graph_summary,
        "next_action": payload["next_action"],
    }


def _multiscan_snapshot(
    connection: sqlite3.Connection, project_id: str, workflow_id: str
) -> sqlite3.Row:
    row = connection.execute(
        "SELECT w.*,p.revision AS project_revision FROM workflows w "
        "JOIN projects p ON p.id=w.project_id "
        "WHERE w.id=? AND w.project_id=?",
        (workflow_id, project_id),
    ).fetchone()
    if row is None:
        raise KeyError("NOT_FOUND")
    return cast(sqlite3.Row, row)


def multiscan_status(store: Store, project_id: str, workflow_id: str) -> JsonObject:
    with store.connect() as c:
        row = _multiscan_snapshot(c, project_id, workflow_id)
    if row["type"] != "MULTISCAN_REGISTRATION":
        raise KeyError("MULTISCAN_WORKFLOW_NOT_FOUND")
    payload = json.loads(row["payload"])
    return {
        "project_id": project_id,
        "workflow_id": workflow_id,
        "status": row["status"],
        "revision": row["project_revision"],
        **payload,
    }


def _rotation_matrix(
    rotation_deg: list[float] | None, translation_delta: list[float] | None
) -> np.ndarray:
    if (
        not isinstance(rotation_deg, (list, tuple))
        or len(rotation_deg) != 3
        or not isinstance(translation_delta, (list, tuple))
        or len(translation_delta) != 3
        or any(
            type(value) not in (int, float) or not np.isfinite(value)
            for value in (*rotation_deg, *translation_delta)
        )
    ):
        raise ValueError("MULTISCAN_ADJUSTMENT_INVALID")
    if any(abs(value) > 360 for value in rotation_deg) or any(
        abs(value) > 100_000 for value in translation_delta
    ):
        raise ValueError("MULTISCAN_ADJUSTMENT_LIMIT")
    rx, ry, rz = np.deg2rad(rotation_deg)
    cx, sx = np.cos(rx), np.sin(rx)
    cy, sy = np.cos(ry), np.sin(ry)
    cz, sz = np.cos(rz), np.sin(rz)
    x = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    delta = np.eye(4, dtype=np.float64)
    delta[:3, :3] = z @ y @ x
    delta[:3, 3] = np.asarray(translation_delta, dtype=np.float64)
    return delta


def multiscan_adjust(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    asset_id: str,
    rotation_delta_deg: list[float] | None = None,
    translation_delta: list[float] | None = None,
    *,
    reset_to_proposal: bool = False,
) -> JsonObject:
    """Apply a user-specified rigid correction to one source in a pending alignment."""
    if type(reset_to_proposal) is not bool:
        raise ValueError("MULTISCAN_ADJUSTMENT_INVALID")
    delta_rotation = (
        None
        if reset_to_proposal
        else _rotation_matrix(rotation_delta_deg, translation_delta)
    )
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        workflow = store.row(c, "workflows", workflow_id, project_id)
        if (
            workflow["type"] != "MULTISCAN_REGISTRATION"
            or workflow["status"] != "REVIEW_REQUIRED"
        ):
            raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
        payload = json.loads(workflow["payload"])
    sources = payload.get("sources", [])
    source_ids = [item.get("asset_id") for item in sources]
    if asset_id not in source_ids or not source_ids or asset_id == source_ids[0]:
        raise ValueError("MULTISCAN_ADJUSTMENT_SOURCE_INVALID")
    rows, blocked = _assets(store, project_id, source_ids)
    if blocked:
        raise ValueError(blocked["reason"])
    if any(row["sha256"] != source.get("sha256") for row, source in zip(rows, sources)):
        raise Corrupt("MULTISCAN_SOURCE_CHANGED")
    transform_docs = payload["transforms"]
    if len(transform_docs) != len(rows):
        raise Corrupt("MULTISCAN_TRANSFORM_SOURCE_MISMATCH")
    transforms = [
        _rigid_matrix(item) if item is not None else None for item in transform_docs
    ]
    index = source_ids.index(asset_id)
    current = transforms[index]
    if reset_to_proposal:
        initial_docs = payload["initial_transforms"]
        if len(initial_docs) != len(rows):
            raise Corrupt("MULTISCAN_INITIAL_TRANSFORM_SOURCE_MISMATCH")
        initial = [
            _rigid_matrix(item) if item is not None else None for item in initial_docs
        ]
        transforms[index] = initial[index]
    else:
        assert delta_rotation is not None
        pivot_source = np.mean(rows[index]["points"], axis=0)
        if current is None:
            pivot_target = pivot_source
        else:
            pivot_target = current[:3, :3] @ pivot_source + current[:3, 3]
        delta_rotation[:3, 3] += pivot_target - delta_rotation[:3, :3] @ pivot_target
        transforms[index] = (
            delta_rotation if current is None else delta_rotation @ current
        )
    unresolved = [source for source, matrix in zip(source_ids, transforms, strict=True) if matrix is None]
    previous_views = {view["source_id"]: view for view in payload.get("alignment_views", [])}
    transform_docs = [item.tolist() if item is not None else None for item in transforms]
    payload.update(
        {
            "transforms": transform_docs,
            "alignment_views": alignment_view_records(source_ids, transform_docs, payload["pairwise"]),
            "unresolved_asset_ids": unresolved,
            "alignment_state": "NEEDS_USER_INPUT" if unresolved else "USER_ADJUSTED",
            "needs_user_input": bool(unresolved),
            "next_action": "ADJUST_UNRESOLVED_VIEWS"
            if unresolved
            else "REVIEW_ALIGNMENT_AND_CONFIRM",
            "next_question": (
                payload.get("initial_next_question")
                if reset_to_proposal
                else payload.get("next_question")
                if unresolved
                else None
            ),
            "confidence_label": (
                "Obnovena navržená poloha; ověřte ji v náhledu."
                if reset_to_proposal
                else "Uživatelsky upravené zarovnání; automatická jistota zůstává nejistá."
            ),
        }
    )
    for view in payload["alignment_views"]:
        source = view["source_id"]
        manually_adjusted = (
            not reset_to_proposal if source == asset_id
            else previous_views.get(source, {}).get("status") == "USER_ADJUSTED"
        )
        if manually_adjusted and view["transform_4x4"] is not None:
            view["status"] = "USER_ADJUSTED"
    history = payload.setdefault("adjustment_history", [])
    history.append(
        {
            "asset_id": asset_id,
            "reset_to_proposal": reset_to_proposal,
            "rotation_delta_deg": list(rotation_delta_deg or []),
            "translation_delta": list(translation_delta or []),
        }
    )
    payload["adjustment_history"] = history[-32:]
    preview = _multiscan_preview(rows, payload["transforms"])
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        current_workflow = store.row(c, "workflows", workflow_id, project_id)
        if current_workflow["status"] != "REVIEW_REQUIRED":
            raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
        c.execute(
            "UPDATE workflows SET payload=?,updated_at=? WHERE id=?",
            (json.dumps(payload, sort_keys=True, allow_nan=False), utc(), workflow_id),
        )
        revision = store.bump(c, project_id, project["revision"])
        store.event(
            c,
            project_id,
            "MULTISCAN_ALIGNMENT_ADJUSTED",
            {
                "workflow_id": workflow_id,
                "asset_id": asset_id,
                "needs_user_input": bool(unresolved),
                "reset_to_proposal": reset_to_proposal,
                "revision": revision,
            },
        )
    return {
        "status": "REVIEW_REQUIRED",
        "project_id": project_id,
        "workflow_id": workflow_id,
        "revision": revision,
        "alignment_state": payload["alignment_state"],
        "needs_user_input": bool(unresolved),
        "unresolved_asset_ids": unresolved,
        "next_action": payload["next_action"],
        "next_question": payload["next_question"],
        "confidence_estimate": payload.get("confidence_estimate"),
        "confidence_label": payload["confidence_label"],
        "candidate_created": False,
        "source_asset_ids": source_ids,
        "preview": preview,
    }


def multiscan_preview(
    store: Store, project_id: str, workflow_id: str, *, mode: str = "current"
) -> JsonObject:
    if mode not in {"current", "initial"}:
        raise ValueError("MULTISCAN_PREVIEW_MODE_INVALID")
    with store.connect() as c:
        row = _multiscan_snapshot(c, project_id, workflow_id)
    if row["type"] != "MULTISCAN_REGISTRATION" or row["status"] != "REVIEW_REQUIRED":
        raise ValueError("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
    payload = json.loads(row["payload"])
    sources = payload.get("sources", [])
    asset_ids = [source.get("asset_id") for source in sources]
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {
            **blocked,
            "workflow_id": workflow_id,
            "revision": row["project_revision"],
        }
    if any(row["sha256"] != source.get("sha256") for row, source in zip(rows, sources)):
        raise Corrupt("MULTISCAN_SOURCE_CHANGED")
    transforms = payload["initial_transforms" if mode == "initial" else "transforms"]
    return {
        "status": row["status"],
        "workflow_id": workflow_id,
        "revision": row["project_revision"],
        "mode": mode,
        "preview": _multiscan_preview(rows, transforms),
    }


def _balanced_multiscan_points(
    rows: list[JsonObject],
    transforms: list[Any],
    *,
    max_points: int = 480_000,
) -> tuple[np.ndarray, JsonObject]:
    """Transform and cap scans independently so one dense view cannot crowd out others."""
    if len(rows) != len(transforms) or not rows:
        raise Corrupt("MULTISCAN_TRANSFORM_SOURCE_MISMATCH")
    if not isinstance(max_points, int) or max_points < 1:
        raise ValueError("MULTISCAN_POINT_LIMIT_INVALID")

    clouds = []
    for row, matrix_doc in zip(rows, transforms):
        matrix = np.asarray(matrix_doc, dtype=np.float64)
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise Corrupt("MULTISCAN_TRANSFORM_INVALID")
        source_points = np.asarray(row["points"], dtype=np.float64)
        if (
            source_points.ndim != 2
            or source_points.shape[1] != 3
            or not np.isfinite(source_points).all()
        ):
            raise Corrupt("MULTISCAN_POINTS_INVALID")
        clouds.append(source_points @ matrix[:3, :3].T + matrix[:3, 3])

    input_counts = [len(cloud) for cloud in clouds]
    total = sum(input_counts)
    if total <= max_points:
        return np.concatenate(clouds, axis=0), {
            "algorithm": "PER_SCAN_BALANCED_VOXEL_SAMPLE",
            "backend": "none",
            "input_point_counts": input_counts,
            "sampled_point_counts": input_counts,
            "voxel_sizes": [0.0] * len(clouds),
        }

    quotas = [0] * len(clouds)
    remaining = max_points
    active = [index for index, count in enumerate(input_counts) if count]
    while remaining and active:
        share = max(1, remaining // len(active))
        next_active = []
        for index in active:
            allocation = min(input_counts[index] - quotas[index], share, remaining)
            quotas[index] += allocation
            remaining -= allocation
            if quotas[index] < input_counts[index]:
                next_active.append(index)
        active = next_active

    sampled = []
    voxel_sizes = []
    for source_index, (cloud, quota) in enumerate(zip(clouds, quotas)):
        if quota == 0:
            sampled.append(cloud[:0])
            voxel_sizes.append(0.0)
            continue
        if len(cloud) <= quota:
            sampled.append(cloud)
            voxel_sizes.append(0.0)
            continue

        diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))
        voxel_size = max(
            2.0 * diagonal / math.sqrt(max(quota, 1)),
            diagonal * 1e-9,
            np.finfo(np.float64).eps,
        )
        minimum_voxel = max(
            diagonal * 1e-9,
            float(np.max(np.abs(cloud))) * np.finfo(np.float64).eps * 4,
            np.finfo(np.float64).eps,
        )

        def voxel_average(size: float) -> np.ndarray:
            # shortcut: cold Rust loading loses on tiny clouds; remeasure on other hardware.
            native = voxel_downsample_rust(cloud, size) if len(cloud) >= 256 or rust_library_loaded() else None
            if native is not None:
                return native
            voxel_coordinates = np.floor(cloud / size).astype(np.int64)
            _, inverse = np.unique(voxel_coordinates, axis=0, return_inverse=True)
            counts = np.bincount(inverse)
            reduced_points = np.column_stack(
                [np.bincount(inverse, weights=cloud[:, i], minlength=len(counts)) for i in range(3)]
            ).astype(np.float64, copy=False)
            reduced_points /= counts[:, None]
            return reduced_points

        reduced = voxel_average(voxel_size)
        while len(reduced) < quota and voxel_size > minimum_voxel:
            voxel_size = max(voxel_size * 0.5, minimum_voxel)
            reduced = voxel_average(voxel_size)
        if len(reduced) > quota:
            # Randomized, source-seeded selection removes point-order bias while
            # keeping reproducible outputs for the same scan set.
            rng = np.random.default_rng(0x5C2CAD + source_index)
            selected = np.sort(rng.choice(len(reduced), size=quota, replace=False))
            reduced = reduced[selected]
        sampled.append(reduced)
        voxel_sizes.append(float(voxel_size))

    result = np.concatenate(sampled, axis=0)
    if result.ndim != 2 or result.shape[1] != 3 or not np.isfinite(result).all():
        raise Corrupt("MULTISCAN_SAMPLED_POINTS_INVALID")
    return result, {
        "algorithm": "PER_SCAN_BALANCED_VOXEL_SAMPLE",
        "backend": "cpu",
        "input_point_counts": input_counts,
        "sampled_point_counts": [len(cloud) for cloud in sampled],
        "voxel_sizes": voxel_sizes,
    }


def confirm_multiscan(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    confirmed: bool,
) -> JsonObject:
    if type(confirmed) is not bool:
        raise ValueError("MULTISCAN_CONFIRMATION_INVALID")
    if not confirmed:
        with store.transaction() as c:
            project = store.check(c, project_id, expected_revision)
            workflow = store.row(c, "workflows", workflow_id, project_id)
            if workflow["type"] != "MULTISCAN_REGISTRATION":
                raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
            if workflow["status"] == "CANCELLED":
                return {
                    "status": "CANCELLED",
                    "project_id": project_id,
                    "workflow_id": workflow_id,
                    "revision": project["revision"],
                    "candidate_created": False,
                }
            if workflow["status"] != "REVIEW_REQUIRED":
                raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
            payload = json.loads(workflow["payload"])
            payload.update(
                {"status": "CANCELLED", "candidate_created": False, "cancelled": True}
            )
            c.execute(
                "UPDATE workflows SET status='CANCELLED',current_step='CANCELLED',payload=?,updated_at=? WHERE id=? AND project_id=?",
                (
                    json.dumps(payload, sort_keys=True, allow_nan=False),
                    utc(),
                    workflow_id,
                    project_id,
                ),
            )
            revision = store.bump(c, project_id, project["revision"])
            store.event(
                c,
                project_id,
                "MULTISCAN_CANCELLED",
                {
                    "workflow_id": workflow_id,
                    "source_asset_ids": payload.get("source_asset_ids", []),
                    "revision": revision,
                },
            )
        return {
            "status": "CANCELLED",
            "project_id": project_id,
            "workflow_id": workflow_id,
            "revision": revision,
            "candidate_created": False,
        }
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        workflow = store.row(c, "workflows", workflow_id, project_id)
        if (
            workflow["type"] != "MULTISCAN_REGISTRATION"
            or workflow["status"] != "REVIEW_REQUIRED"
        ):
            raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
        payload = json.loads(workflow["payload"])
        transforms = payload.get("transforms", [])
        if (
            payload.get("unresolved_asset_ids")
            or len(transforms) != len(payload.get("sources", []))
            or any(
                matrix is None or _rigid_matrix(matrix) is None for matrix in transforms
            )
        ):
            raise Conflict("MULTISCAN_NEEDS_USER_INPUT")
    asset_ids = [source["asset_id"] for source in payload["sources"]]
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "workflow_id": workflow_id}
    if any(
        row["sha256"] != source["sha256"]
        for row, source in zip(rows, payload["sources"])
    ):
        raise Corrupt("MULTISCAN_SOURCE_CHANGED")
    if any(
        not _source_record_matches(row, source)
        for row, source in zip(rows, payload["sources"])
    ):
        raise Conflict("MULTISCAN_CALIBRATION_CHANGED")
    asset_id = ident("asset")
    relative = f"raw/{asset_id}.ply"
    mesh_representation = None
    mesh_fallback_reason = None
    point_sampling = None
    with tempfile.TemporaryDirectory(prefix="scan2cad-multiscan-") as tmp:
        staged = Path(tmp) / "merged.ply"
        surface = _surface_summary(rows)
        if surface["status"] == "READY":
            try:
                mesh_payload = _merge_observed_meshes(rows, payload["transforms"])
                if len(mesh_payload) > MAX_BYTES:
                    raise _MeshMergeFallback("MULTISCAN_FILE_SIZE_LIMIT")
                staged.write_bytes(mesh_payload)
                counts = _validate_staged_multiscan_ply(staged)
                if counts["face_count"] < 1:
                    raise _MeshMergeFallback("MULTISCAN_MESH_HAS_NO_VALID_FACES")
                mesh_representation = "OBSERVED_MESH"
            except _MeshMergeFallback as exc:
                mesh_fallback_reason = exc.reason
                staged.unlink(missing_ok=True)
        if mesh_representation is None:
            points, point_sampling = _balanced_multiscan_points(
                rows, payload["transforms"]
            )
            point_sampling["source_asset_ids"] = asset_ids
            coord_mag = float(np.max(np.abs(points))) if points.size else 0.0
            use_double = any(row["points"].dtype == np.float64 for row in rows) or (
                coord_mag >= 1e4
            )
            write_binary_ply(
                staged,
                np.asarray(points, dtype=np.float64 if use_double else np.float32),
                comments=[
                    "Scan2CAD merged observed point samples; unknown surfaces not filled.",
                    "representation=SAMPLED_POINT_CLOUD",
                    "sampling_provenance=" + json.dumps(point_sampling, sort_keys=True),
                ],
                double_precision=use_double,
            )
            counts = _validate_staged_multiscan_ply(staged)
            mesh_representation = "SAMPLED_POINT_CLOUD"
        merged_point_count = counts["point_count"]
        digest = store.publish(project_id, relative, staged)
    try:
        with store.transaction() as c:
            project = store.check(c, project_id, expected_revision)
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project_id,
                    "ply",
                    relative,
                    digest,
                    "Sloučený náhled skenů.ply",
                    utc(),
                ),
            )
            scale = 1.0 if all(row["scale"] is not None for row in rows) else None
            if scale is not None:
                evidence = {
                    "status": "DERIVED_FROM_CONFIRMED_MULTISCAN",
                    "method": "MULTISCAN_SHARED_CONFIRMED_SCALE_V1",
                    "scale_mm_per_source_unit": scale,
                    "calibration_reference": "MULTISCAN_SHARED_CONFIRMED_SCALE",
                    "source_coordinate_unit": "mm",
                    "calibration_uncertainty_mm": None,
                    "uncertainty": {"status": "UNKNOWN"},
                }
                c.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                    (
                        asset_id,
                        project_id,
                        scale,
                        "MULTISCAN_SHARED_CONFIRMED_SCALE",
                        utc(),
                        json.dumps(evidence, sort_keys=True, allow_nan=False),
                    ),
                )
            payload.update(
                {
                    "status": "CONFIRMED",
                    "derived_asset_id": asset_id,
                    "derived_sha256": digest,
                    "merged_point_count": merged_point_count,
                    "candidate_created": False,
                    "source_unchanged": True,
                    "surface_mesh": surface,
                    "mesh_representation": mesh_representation,
                    "mesh_fallback_reason": mesh_fallback_reason,
                    "merged_face_count": counts["face_count"],
                    "point_sampling": point_sampling,
                }
            )
            c.execute(
                "UPDATE workflows SET status='CONFIRMED',current_step='MERGED_SCAN_READY',payload=?,updated_at=? WHERE id=?",
                (
                    json.dumps(payload, sort_keys=True, allow_nan=False),
                    utc(),
                    workflow_id,
                ),
            )
            revision = store.bump(c, project_id, project["revision"])
            store.event(
                c,
                project_id,
                "MULTISCAN_POINT_CLOUD_CREATED",
                {
                    "workflow_id": workflow_id,
                    "asset_id": asset_id,
                    "source_asset_ids": asset_ids,
                    "revision": revision,
                },
            )
    except BaseException:
        store.path(project_id, relative).unlink(missing_ok=True)
        raise
    return {
        "status": "CONFIRMED",
        "project_id": project_id,
        "workflow_id": workflow_id,
        "derived_asset_id": asset_id,
        "derived_sha256": digest,
        "merged_point_count": merged_point_count,
        "mesh_representation": mesh_representation,
        "mesh_fallback_reason": mesh_fallback_reason,
        "merged_face_count": counts["face_count"],
        "asset": {
            "asset_id": asset_id,
            "original_name": "Sloučený náhled skenů.ply",
            "sha256": digest,
            "kind": "ply",
            "source_kind": "SCAN",
            "calibrated": scale is not None,
        },
        "source_asset_ids": asset_ids,
        "candidate_created": False,
        "revision": revision,
        "source_unchanged": True,
        "unknown_regions": payload["unknown_regions"],
        "surface_mesh": surface,
        "point_sampling": point_sampling,
        "next_action": "Use this new point cloud in the existing reconstruction flow; confirm scale if it is not calibrated.",
    }
