from __future__ import annotations

import math
from typing import Any, cast

import numpy as np
import trimesh

from ..geometry import GeometryError, circle_feature_evidence
from ..geometry_evidence import stable_geometry_feature_id
from ..mesh_components import connected_face_components
from ..planar_patches import group_coplanar_triangle_patches
from ..rust_geometry import pocket_pair_candidates_rust, rust_library_loaded, weighted_face_pairs_rust
from .errors import GeneralReconstructionError
from .mesh_conditioning import _automatic_planar_patch_tolerance


def detect_geometric_primitives(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    _planar_fit_tolerance_mm: float | None = None,
    _planar_patch_cache: list[dict[str, Any]] | None = None,
    _minimum_planar_reduction_ratio: float = 0.0,
) -> dict[str, Any]:
    """Detect connected planes and cylindrical patches with sampled fit error."""
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not np.isfinite(points).all()
        or triangles.ndim != 2
        or triangles.shape[1:] != (3,)
        or not len(triangles)
        or np.any(triangles < 0)
        or np.any(triangles >= len(points))
    ):
        raise GeneralReconstructionError("INVALID_MESH_TOPOLOGY")

    fit_tolerance = (
        _automatic_planar_patch_tolerance(points, triangles)
        if _planar_fit_tolerance_mm is None
        else float(_planar_fit_tolerance_mm)
    )
    if not math.isfinite(fit_tolerance) or fit_tolerance <= 0:
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_TOLERANCE")
    triangle_points = points[triangles]
    areas = 0.5 * np.linalg.norm(
        np.cross(
            triangle_points[:, 1] - triangle_points[:, 0],
            triangle_points[:, 2] - triangle_points[:, 0],
        ),
        axis=1,
    )
    planar_patches = group_coplanar_triangle_patches(
        points,
        triangles,
        tolerance=fit_tolerance,
        angular_tolerance_degrees=1.0,
        minimum_faces=3 if _planar_patch_cache is not None else 2,
        minimum_export_reduction_ratio=_minimum_planar_reduction_ratio,
    )
    if _planar_patch_cache is not None:
        _planar_patch_cache.extend(planar_patches)
    planar_features = []
    for index, patch in enumerate(planar_patches):
        normal = np.asarray(patch["normal"], dtype=np.float64)
        dominant_axis = int(np.argmax(np.abs(normal)))
        if normal[dominant_axis] < 0:
            normal = -normal
        origin = np.asarray(patch["origin"], dtype=np.float64)
        face_indices = np.asarray(patch["face_indices"], dtype=np.int64)
        max_deviation = float(patch["max_deviation"])
        rms_deviation = float(patch["rms_deviation"])
        fit_error_ratio = min(1.0, max_deviation / fit_tolerance)
        fit_confidence = max(0.0, min(1.0, 1.0 - rms_deviation / fit_tolerance))
        support_points = points[np.unique(triangles[face_indices])]
        feature_id = stable_geometry_feature_id(
            "plane",
            {
                "normal": np.round(normal, 6).tolist(),
                "distance_mm": round(float(np.dot(origin, normal)), 6),
                "centroid_mm": np.round(np.mean(support_points, axis=0), 6).tolist(),
                "area_mm2": round(float(np.sum(areas[face_indices])), 3),
            },
        )
        planar_features.append(
            {
                "plane_id": f"plane_{index}",
                "feature_id": feature_id,
                "normal": normal.tolist(),
                "distance_mm": round(float(np.dot(origin, normal)), 3),
                "cumulative_area_mm2": round(float(np.sum(areas[face_indices])), 3),
                "face_count": int(len(face_indices)),
                "max_deviation_mm": round(max_deviation, 6),
                "fit_residual_mm": round(max_deviation, 6),
                "fit_residual_rms_mm": round(rms_deviation, 6),
                "fit_error_ratio": round(fit_error_ratio, 6),
                "confidence": round(fit_confidence, 4),
                "confidence_basis": "ONE_MINUS_RMS_RESIDUAL_OVER_FIT_TOLERANCE",
                "fit_tolerance_mm": fit_tolerance,
                "support_face_indices": [
                    int(face_index) for face_index in face_indices
                ],
                "fit_kind": "SAMPLED_ESTIMATE",
            }
        )

    cylinder_features: list[dict[str, Any]] = []
    circular_features = []
    hole_features = []
    face_adjacency = np.empty((0, 2), dtype=np.int64)
    normals = np.empty((0, 3), dtype=np.float64)
    orientation_sign = 0.0
    if len(triangles) >= 8:
        mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
        adjacency = np.asarray(mesh.face_adjacency, dtype=np.int64)
        face_adjacency = adjacency
        normals = np.asarray(mesh.face_normals, dtype=np.float64)
        face_areas = areas
        single_watertight_body = bool(
            mesh.is_watertight and mesh.is_winding_consistent and mesh.body_count == 1
        )
        # Trimesh divides by signed volume when calculating center of mass. An
        # open/planar scan has zero volume, so querying mesh.volume emits an
        # invalid-value warning even though orientation is irrelevant there.
        mesh_volume = float(mesh.volume) if single_watertight_body else 0.0
        if (
            single_watertight_body
            and math.isfinite(mesh_volume)
            and abs(mesh_volume) > 1e-12
        ):
            orientation_sign = math.copysign(1.0, mesh_volume)
        oriented_single_body = bool(
            single_watertight_body and math.isfinite(mesh_volume) and mesh_volume > 0.0
        )
        smooth_dot = math.cos(math.radians(35.0))
        if len(adjacency):
            smooth_pairs = adjacency[
                np.einsum(
                    "ij,ij->i", normals[adjacency[:, 0]], normals[adjacency[:, 1]]
                )
                >= smooth_dot
            ]
        else:
            smooth_pairs = np.empty((0, 2), dtype=np.int64)
        _, component_labels = connected_face_components(len(triangles), smooth_pairs)
        face_order = np.argsort(component_labels, kind="stable")
        ordered_labels = component_labels[face_order]
        group_starts = np.r_[
            0, np.flatnonzero(ordered_labels[1:] != ordered_labels[:-1]) + 1
        ]
        group_ends = np.r_[group_starts[1:], len(face_order)]

        reference = np.eye(3, dtype=np.float64)
        for group_start, group_end in zip(group_starts, group_ends):
            if group_end - group_start < 8:
                continue
            face_index = face_order[group_start:group_end]
            weights = face_areas[face_index]
            if not np.isfinite(weights).all() or float(weights.sum()) <= 0:
                continue
            unit_normals = normals[face_index]
            normal_covariance = (
                (unit_normals * weights[:, None]).T @ unit_normals / weights.sum()
            )
            eigenvalues, eigenvectors = np.linalg.eigh(normal_covariance)
            if (
                eigenvalues[1] <= 1e-8
                or eigenvalues[0] > eigenvalues[1] * 0.15
                or eigenvalues[1] < eigenvalues[2] * 0.08
            ):
                continue
            axis = eigenvectors[:, 0]
            dominant = int(np.argmax(np.abs(axis)))
            if axis[dominant] < 0:
                axis = -axis
            helper_axis = reference[int(np.argmin(np.abs(reference @ axis)))]
            basis_u = np.cross(axis, helper_axis)
            basis_u /= np.linalg.norm(basis_u)
            basis_v = np.cross(axis, basis_u)
            vertex_ids = np.unique(triangles[face_index].reshape(-1))
            patch_points = points[vertex_ids]
            axial = patch_points @ axis
            planar = np.column_stack((patch_points @ basis_u, patch_points @ basis_v))
            try:
                circle_fit = circle_feature_evidence(
                    planar,
                    support_face_indices=[int(value) for value in face_index],
                    fit_tolerance_mm=fit_tolerance,
                )
            except (GeometryError, np.linalg.LinAlgError):
                continue
            center_2d = np.asarray(circle_fit["center_mm"], dtype=np.float64)
            radius = float(circle_fit["radius_mm"])
            radial = np.linalg.norm(planar - center_2d, axis=1)
            residual = float(np.max(np.abs(radial - radius)))
            if not math.isfinite(residual):
                continue
            angles = np.mod(
                np.arctan2(planar[:, 1] - center_2d[1], planar[:, 0] - center_2d[0]),
                2.0 * math.pi,
            )
            sorted_angles = np.sort(angles)
            gaps = np.diff(
                np.concatenate((sorted_angles, sorted_angles[:1] + 2.0 * math.pi))
            )
            coverage = max(0.0, 2.0 * math.pi - float(np.max(gaps)))
            axis_origin = (
                basis_u * center_2d[0]
                + basis_v * center_2d[1]
                + axis * float(np.mean(axial))
            )
            circle_feature = dict(circle_fit)
            circle_feature["feature_id"] = stable_geometry_feature_id(
                "circle_section",
                {
                    "axis_direction": np.round(axis, 6).tolist(),
                    "plane_origin_mm": np.round(axis_origin, 6).tolist(),
                    "basis_u": np.round(basis_u, 6).tolist(),
                    "basis_v": np.round(basis_v, 6).tolist(),
                    "center_mm": np.round(center_2d, 6).tolist(),
                    "radius_mm": round(radius, 6),
                },
            )
            circle_feature.update(
                {
                    "axis_direction": axis.tolist(),
                    "plane_origin_mm": axis_origin.tolist(),
                    "basis_u": basis_u.tolist(),
                    "basis_v": basis_v.tolist(),
                    "fit_basis": "SEGMENTED_CYLINDRICAL_MESH_PATCH_CROSS_SECTION",
                }
            )
            circular_features.append(circle_feature)
            feature_id = stable_geometry_feature_id(
                "cylinder",
                {
                    "axis_direction": np.round(axis, 6).tolist(),
                    "axis_origin_mm": np.round(axis_origin, 6).tolist(),
                    "radius_mm": round(radius, 6),
                    "axial_extent_mm": [
                        round(float(np.min(axial)), 6),
                        round(float(np.max(axial)), 6),
                    ],
                },
            )
            residual_ratio = residual / max(radius, 1e-9)
            coverage_ratio = coverage / (2.0 * math.pi)
            residual_confidence = max(0.0, 1.0 - residual_ratio / 0.03)
            coverage_confidence = min(1.0, coverage_ratio / 0.5)
            axis_confidence = max(
                0.0, 1.0 - float(eigenvalues[0] / eigenvalues[1]) / 0.15
            )
            confidence = max(
                0.0,
                min(1.0, residual_confidence * coverage_confidence * axis_confidence),
            )
            residual_limit = min(fit_tolerance, max(1e-3, radius * 0.02))
            status = (
                "PROPOSED"
                if confidence >= 0.65 and residual <= residual_limit
                else "UNCERTAIN"
            )
            face_centers = triangle_points[face_index].mean(axis=1)
            face_radial = face_centers - axis_origin
            face_radial -= np.outer(face_radial @ axis, axis)
            radial_lengths = np.linalg.norm(face_radial, axis=1)
            valid_radial = radial_lengths > 1e-12
            if valid_radial.all():
                radial_directions = face_radial / radial_lengths[:, None]
                radial_normal_alignment = float(
                    np.average(
                        np.einsum("ij,ij->i", unit_normals, radial_directions),
                        weights=weights,
                    )
                )
            else:
                radial_normal_alignment = 0.0
            cylinder_features.append(
                {
                    "surface_id": f"cylinder_{len(cylinder_features)}",
                    "feature_id": feature_id,
                    "status": status,
                    "axis_direction": axis.tolist(),
                    "axis_origin_mm": axis_origin.tolist(),
                    "radius_mm": round(radius, 6),
                    "fit_tolerance_mm": fit_tolerance,
                    "fit_residual_mm": round(residual, 6),
                    "angular_coverage_degrees": round(math.degrees(coverage), 3),
                    "max_angular_gap_degrees": round(
                        math.degrees(float(np.max(gaps))), 3
                    ),
                    "axis_fit_confidence": round(axis_confidence, 4),
                    "confidence_basis": "RESIDUAL_COVERAGE_AND_AXIS_EIGENVALUE_HEURISTIC",
                    "face_count": int(len(face_index)),
                    "confidence": round(confidence, 4),
                    "support_face_indices": [int(face_id) for face_id in face_index],
                    "fit_kind": "SAMPLED_ESTIMATE",
                }
            )
            if (
                oriented_single_body
                and status == "PROPOSED"
                and radial_normal_alignment <= -0.8
                and math.degrees(coverage) >= 270.0
            ):
                hole_features.append(
                    {
                        "feature_id": stable_geometry_feature_id(
                            "hole_candidate",
                            {
                                "axis_direction": np.round(axis, 6).tolist(),
                                "axis_origin_mm": np.round(axis_origin, 6).tolist(),
                                "radius_mm": round(radius, 6),
                                "axial_extent_mm": [
                                    round(float(np.min(axial)), 6),
                                    round(float(np.max(axial)), 6),
                                ],
                                "inward_radial_normal_alignment": round(
                                    radial_normal_alignment, 6
                                ),
                            },
                        ),
                        "status": "PROPOSED",
                        "radius_mm": round(radius, 6),
                        "axis_direction": axis.tolist(),
                        "axis_origin_mm": axis_origin.tolist(),
                        "fit_basis": "CLOSED_ORIENTED_SINGLE_BODY_INWARD_CYLINDRICAL_PATCH",
                        "confidence": round(
                            confidence * min(1.0, abs(radial_normal_alignment)), 4
                        ),
                        "confidence_basis": "CLOSED_MESH_ORIENTATION_AND_CYLINDER_FIT_HEURISTIC",
                        "fit_residual_mm": round(residual, 6),
                        "fit_residual_rms_mm": circle_fit["fit_residual_rms_mm"],
                        "fit_error_ratio": round(min(1.0, residual / fit_tolerance), 6),
                        "fit_tolerance_mm": fit_tolerance,
                        "angular_coverage_degrees": round(math.degrees(coverage), 3),
                        "uncertainty_mm": circle_fit["fit_residual_mm"],
                        "support_face_indices": [
                            int(face_id) for face_id in face_index
                        ],
                    }
                )
    else:
        mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
        normals = np.asarray(mesh.face_normals, dtype=np.float64)
        face_adjacency = np.asarray(mesh.face_adjacency, dtype=np.int64)

    # Re-segment original facets with a strict normal-change threshold; the
    # export-oriented planar grouping intentionally tolerates scan noise and
    # can absorb shallow rounded transitions into their planar supports.
    fillets, grooves = _detect_mesh_transition_evidence(
        points,
        triangles,
        areas,
        face_adjacency,
        normals,
        orientation_sign,
        fit_tolerance,
    )
    pockets = _detect_pockets_evidence(planar_features, normals)
    hole_fillet_combos = _detect_hole_fillet_combos(hole_features, fillets)

    face_to_features: dict[int, set[str]] = {}
    for feature_group in (
        planar_features,
        cylinder_features,
        pockets,
        hole_fillet_combos,
    ):
        for feature in feature_group:
            for face_index in feature["support_face_indices"]:
                face_to_features.setdefault(face_index, set()).add(
                    feature["feature_id"]
                )
    adjacent_features = set()
    for left_face, right_face in face_adjacency:
        for left_feature in face_to_features.get(int(left_face), ()):
            for right_feature in face_to_features.get(int(right_face), ()):
                if left_feature != right_feature:
                    adjacent_features.add(tuple(sorted((left_feature, right_feature))))

    return {
        "planar_faces": planar_features,
        "cylindrical_patches": cylinder_features,
        "circular_patches": circular_features,
        "holes": hole_features,
        "fillets": fillets,
        "grooves": grooves,
        "pockets": pockets,
        "hole_fillet_combos": hole_fillet_combos,
        "feature_adjacency": [
            {"source": source, "target": target, "relation": "ADJACENT_ON_SCAN"}
            for source, target in sorted(adjacent_features)
        ],
        "total_surface_area_mm2": round(float(np.sum(areas)), 3),
    }


def _detect_pockets_evidence(
    planar_features: list[dict[str, Any]], normals: np.ndarray | None = None
) -> list[dict[str, Any]]:
    """Detect recessed pocket features from planar face pairs (§24, S2C-051/053)."""
    pockets: list[dict[str, Any]] = []
    if len(planar_features) < 2:
        return pockets
    prepared = [
        (
            feature,
            np.asarray(feature.get("normal", [0, 0, 1]), dtype=np.float64),
            list(feature.get("support_face_indices", [])),
            float(feature.get("distance_mm", 0.0)),
        )
        for feature in planar_features
    ]
    facet_normals: list[np.ndarray | None] = [None] * len(prepared)
    facet_normals_ready = [False] * len(prepared)
    def make_pocket(idx: int, jdx: int, depth: float) -> dict[str, Any]:
        f_floor, n_floor, floor_faces, dist_floor = prepared[idx]
        f_top = prepared[jdx][0]
        return {
            "feature_id": f"pocket_{f_floor['feature_id'].removeprefix('plane_')}",
            "kind": "POCKET",
            "status": "PROPOSED",
            "depth_mm": round(depth, 4),
            "floor_plane_id": f_floor["feature_id"],
            "reference_plane_id": f_top["feature_id"],
            "normal": n_floor.tolist(),
            "distance_mm": dist_floor,
            "confidence": 0.9,
            "fit_residual_mm": f_floor.get("fit_residual_mm", 0.05),
            "uncertainty_mm": 0.05,
            "support_face_indices": floor_faces,
        }

    if len(prepared) >= 32 and sum(bool(row[2]) for row in prepared) >= 6:
        try:
            feature_normals = np.stack([row[1] for row in prepared])
            feature_distances = np.asarray([row[3] for row in prepared])
            has_faces = np.asarray([bool(row[2]) for row in prepared], dtype=np.uint8)
            facet_vectors = np.zeros((len(prepared), 3), dtype=np.float64)
            facet_valid = np.zeros(len(prepared), dtype=np.uint8)
            top_bounds = np.zeros(len(prepared), dtype=np.uint8)
            rust_compatible = all(
                all(
                    isinstance(face, (int, np.integer)) and face >= 0 for face in row[2]
                )
                for row in prepared
            )
            if normals is not None and len(normals) > 0 and rust_compatible:
                for index, (_, _, faces, _) in enumerate(prepared):
                    if faces and max(faces) < len(normals):
                        top_bounds[index] = 1
                        avg = np.mean(normals[faces], axis=0)
                        magnitude = float(np.linalg.norm(avg))
                        if magnitude > 1e-6:
                            facet_vectors[index] = avg / magnitude
                            facet_valid[index] = 1
            if rust_compatible:
                pairs = pocket_pair_candidates_rust(
                    feature_normals,
                    feature_distances,
                    has_faces,
                    facet_vectors,
                    facet_valid,
                    top_bounds,
                )
                if pairs is not None:
                    return [
                        make_pocket(floor, top, depth) for floor, top, depth in pairs
                    ]
        except (TypeError, ValueError, IndexError, OverflowError):
            pass

    def facet_normal(index: int) -> np.ndarray | None:
        if not facet_normals_ready[index]:
            faces = prepared[index][2]
            if normals is not None and len(normals) > 0 and faces and max(faces) < len(normals):
                avg = np.mean(normals[faces], axis=0)
                magnitude = float(np.linalg.norm(avg))
                if magnitude > 1e-6:
                    facet_normals[index] = avg / magnitude
            facet_normals_ready[index] = True
        return facet_normals[index]

    for idx, (f_floor, n_floor, floor_faces, dist_floor) in enumerate(prepared):
        if not floor_faces:
            continue
        n_floor_facets = facet_normal(idx)

        for jdx, (f_top, n_top, top_faces, dist_top) in enumerate(prepared):
            if idx == jdx:
                continue
            if not top_faces:
                continue

            # If mesh facet normals are available, verify floor and top outward normals align (both pointing out of pocket)
            if (
                n_floor_facets is not None
                and normals is not None
                and len(normals) > 0
                and max(top_faces) < len(normals)
            ):
                n_top_facets = facet_normal(jdx)
                if (
                    n_top_facets is not None
                    and float(np.dot(n_floor_facets, n_top_facets)) < 0.7
                ):
                    # Opposing faces (e.g. opposite sides of a box) have dot ~ -1.0; reject them
                    continue

            if float(np.dot(n_floor, n_top)) > 0.98:
                # Compute signed depth along outward normal
                if n_floor_facets is not None:
                    facet_dir = np.sign(np.dot(n_floor_facets, n_floor))
                    depth = (dist_top - dist_floor) * facet_dir
                else:
                    depth = dist_top - dist_floor

                if depth > 0.8:
                    pockets.append(make_pocket(idx, jdx, depth))
                    break
    return pockets


def _detect_hole_fillet_combos(
    hole_features: list[dict[str, Any]], fillets: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Detect hole + fillet transition combinations (§24, S2C-051/053)."""
    combos: list[dict[str, Any]] = []
    for h in hole_features:
        h_orig = np.asarray(h.get("axis_origin_mm", [0, 0, 0]), dtype=np.float64)
        h_faces = set(h.get("support_face_indices", []))
        for f in fillets:
            f_orig = np.asarray(f.get("axis_origin_mm", [0, 0, 0]), dtype=np.float64)
            f_faces = set(f.get("support_face_indices", []))
            dist = float(np.linalg.norm(h_orig - f_orig))
            if dist < 8.0 or (f_faces and h_faces and bool(f_faces & h_faces)):
                combo_id = f"combo_{h['feature_id']}_{f['feature_id']}"
                combos.append(
                    {
                        "feature_id": combo_id,
                        "kind": "HOLE_WITH_FILLET",
                        "status": "PROPOSED",
                        "hole_feature_id": h["feature_id"],
                        "fillet_feature_id": f["feature_id"],
                        "hole_radius_mm": h.get("radius_mm"),
                        "fillet_radius_mm": f.get("radius_mm"),
                        "confidence": 0.95,
                        "fit_residual_mm": max(
                            float(h.get("fit_residual_mm", 0.05)),
                            float(f.get("fit_residual_mm", 0.05)),
                        ),
                        "uncertainty_mm": 0.05,
                        "support_face_indices": sorted(list(h_faces | f_faces)),
                    }
                )
    return combos


def _weighted_transition_average(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    dtype = (
        np.result_type(values.dtype, weights.dtype, "f8")
        if values.dtype.kind in "biu"
        else np.result_type(values.dtype, weights.dtype)
    )
    expanded = weights[:, None]
    total = expanded.sum(axis=0, dtype=dtype)
    if np.any(total == 0.0):
        raise ZeroDivisionError("Weights sum to zero, can't be normalized")
    result = np.multiply(values, expanded, dtype=dtype).sum(axis=0) / total
    return cast(np.ndarray, result)


def _two_face_transition_averages(
    face_order: np.ndarray,
    starts: np.ndarray,
    areas: np.ndarray,
    canonical: np.ndarray,
    centroids: np.ndarray,
    normals: np.ndarray,
    orientation_sign: float,
) -> dict[int, np.ndarray]:
    modes = np.geterr()
    if (
        not rust_library_loaded()
        or modes["under"] != "ignore"
        or "raise" in modes.values()
        or orientation_sign not in (-1.0, 0.0, 1.0)
        or any(array.dtype != np.float64 for array in (areas, canonical, centroids, normals))
    ):
        return {}
    try:
        two_starts = starts[:-1][np.diff(starts) == 2]
        if len(two_starts) < 128:
            return {}
        indices = face_order[two_starts[:, None] + np.array([0, 1])]
        weights = areas[indices]
        with np.errstate(all="ignore"):
            values = np.stack((canonical[indices], centroids[indices], normals[indices] * orientation_sign), axis=1)
            totals = weights.sum(axis=1)
            valid = (
                np.isfinite(weights).all(axis=1) & (weights >= 0).all(axis=1)
                & (weights <= 1e100).all(axis=1) & np.isfinite(totals) & (totals > 0)
                & np.isfinite(values).all(axis=(1, 2, 3))
                & (np.abs(values) <= 1e100).all(axis=(1, 2, 3))
            )
        indices = indices[valid]
        if not len(indices):
            return {}
        result = weighted_face_pairs_rust(values[valid], weights[valid])
        if result is None:
            return {}
        return {int(index[0]): value for index, value in zip(indices, result)}
    except (MemoryError, TypeError, ValueError, OverflowError):
        return {}


def _transition_patch_pairs(
    face_count: int,
    face_adjacency: np.ndarray,
    face_angles: np.ndarray,
    strict_supports: list[dict[str, Any]],
) -> np.ndarray:
    support_map = np.full(face_count, -1, dtype=np.int64)
    for support_index, support in enumerate(strict_supports):
        support_map[support["face_indices"]] = support_index
    eligible = face_adjacency[(face_angles >= 1.0) & (face_angles <= 35.0)]
    eligible = eligible[((eligible >= 0) & (eligible < face_count)).all(axis=1)]
    mapped = support_map[eligible]
    mapped = mapped[(mapped[:, 0] >= 0) & (mapped[:, 1] >= 0) & (mapped[:, 0] != mapped[:, 1])]
    if not len(mapped):
        return cast(np.ndarray, mapped)
    return np.unique(np.sort(mapped, axis=1), axis=0)


def _transition_contact_index(
    face_count: int,
    face_adjacency: np.ndarray,
    face_to_support: dict[int, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    valid = ((face_adjacency >= 0) & (face_adjacency < face_count)).all(axis=1)
    left, right = face_adjacency[valid].T
    support_map = np.full(face_count, -1, dtype=np.int64)
    for face, support in face_to_support.items():
        support_map[face] = support
    return left, right, support_map[left], support_map[right]


def _indexed_transition_contacts(
    face_count: int,
    transition_faces: set[int],
    index: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
) -> dict[int, int]:
    left, right, left_support, right_support = index
    membership = np.zeros(face_count, dtype=bool)
    membership[np.fromiter(transition_faces, dtype=np.int64)] = True
    choose_right = membership[left] & (right_support >= 0)
    choose_left = ~choose_right & membership[right] & (left_support >= 0)
    selected = np.where(choose_right, right_support, left_support)[choose_right | choose_left]
    contacts: dict[int, int] = {}
    for support in selected:
        support = int(support)
        contacts[support] = contacts.get(support, 0) + 1
    return contacts


def _detect_mesh_transition_evidence(
    points: np.ndarray,
    triangles: np.ndarray,
    areas: np.ndarray,
    face_adjacency: np.ndarray,
    normals: np.ndarray,
    orientation_sign: float,
    fit_tolerance: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(face_adjacency) < 8:
        return [], []
    triangle_points = points[triangles]
    centroids = triangle_points.mean(axis=1)
    face_left, face_right = face_adjacency.T
    angle_alignments = np.abs(
        np.einsum("ij,ij->i", normals[face_left], normals[face_right])
    )
    face_angles = np.degrees(np.arccos(np.clip(angle_alignments, -1.0, 1.0)))
    flat_pairs = face_adjacency[face_angles <= 0.1]
    _, flat_labels = connected_face_components(len(triangles), flat_pairs)
    canonical_normals = normals.copy()
    dominant_axes = np.argmax(np.abs(canonical_normals), axis=1)
    signs = np.sign(canonical_normals[np.arange(len(normals)), dominant_axes])
    canonical_normals *= np.where(signs < 0.0, -1.0, 1.0)[:, None]
    strict_supports: list[dict[str, Any]] = []
    if len(flat_labels) < 4096:
        face_groups = (np.flatnonzero(flat_labels == label) for label in np.unique(flat_labels))
        precomputed = {}
    else:
        face_order = np.argsort(flat_labels, kind="stable")
        sorted_labels = flat_labels[face_order]
        starts = np.concatenate(
            ([0], np.flatnonzero(sorted_labels[1:] != sorted_labels[:-1]) + 1, [len(face_order)])
        )
        face_groups = (face_order[start:end] for start, end in zip(starts[:-1], starts[1:]))
        precomputed = _two_face_transition_averages(
            face_order, starts, areas, canonical_normals, centroids, normals, orientation_sign
        )
    for face_indices in face_groups:
        if len(face_indices) < 2:
            continue
        cached = precomputed.get(int(face_indices[0])) if len(face_indices) == 2 else None
        weights = areas[face_indices]
        if not np.isfinite(weights).all() or float(weights.sum()) <= 0.0:
            continue
        normal = cached[0].copy() if cached is not None else _weighted_transition_average(canonical_normals[face_indices], weights)
        normal_length = float(np.linalg.norm(normal))
        if normal_length <= 1e-8:
            continue
        normal /= normal_length
        normal_spread = np.degrees(
            np.arccos(
                np.clip(np.abs(canonical_normals[face_indices] @ normal), -1.0, 1.0)
            )
        )
        if float(np.max(normal_spread)) > 0.1:
            continue
        origin = cached[1] if cached is not None else _weighted_transition_average(centroids[face_indices], weights)
        if (
            float(np.max(np.abs((centroids[face_indices] - origin) @ normal)))
            > fit_tolerance
        ):
            continue
        outward_normal = None
        if orientation_sign:
            outward_normal = cached[2].copy() if cached is not None else _weighted_transition_average(
                normals[face_indices] * orientation_sign, weights
            )
            outward_length = float(np.linalg.norm(outward_normal))
            if outward_length <= 1e-8:
                continue
            outward_normal /= outward_length
        strict_supports.append(
            {
                "face_indices": face_indices,
                "normal": normal,
                "outward_normal": outward_normal,
                "origin": origin,
                "area_mm2": float(np.sum(weights)),
            }
        )
    face_to_support: dict[int, int] = {}
    patch_normals: list[np.ndarray] = []
    patch_centroids: list[np.ndarray] = []
    patch_areas: list[float] = []
    for support_index, support in enumerate(strict_supports):
        face_indices = support["face_indices"]
        for face_index in face_indices:
            face_to_support[int(face_index)] = support_index
        patch_normals.append(support["normal"])
        patch_centroids.append(support["origin"])
        patch_areas.append(support["area_mm2"])
    if len(strict_supports) < 4:
        return [], []
    patch_normal_array = np.asarray(patch_normals, dtype=np.float64)
    patch_centroid_array = np.asarray(patch_centroids, dtype=np.float64)
    patch_area_array = np.asarray(patch_areas, dtype=np.float64)
    if len(face_adjacency) >= 10_000:
        patch_pairs = _transition_patch_pairs(
            len(triangles), face_adjacency, face_angles, strict_supports
        )
        if not len(patch_pairs):
            return [], []
    else:
        patch_pair_set: set[tuple[int, int]] = set()
        for (left_face, right_face), angle in zip(face_adjacency, face_angles):
            left_patch = face_to_support.get(int(left_face))
            right_patch = face_to_support.get(int(right_face))
            if left_patch is None or right_patch is None or left_patch == right_patch:
                continue
            if 1.0 <= angle <= 35.0:
                patch_pair_set.add(
                    (min(left_patch, right_patch), max(left_patch, right_patch))
                )
        if not patch_pair_set:
            return [], []
        patch_pairs = np.asarray(sorted(patch_pair_set), dtype=np.int64)
    _, labels = connected_face_components(len(strict_supports), patch_pairs)
    patch_neighbors: list[set[int]] = [set() for _ in strict_supports]
    for left_patch, right_patch in patch_pairs:
        patch_neighbors[int(left_patch)].add(int(right_patch))
        patch_neighbors[int(right_patch)].add(int(left_patch))

    reference = np.eye(3, dtype=np.float64)
    candidates: dict[str, dict[str, Any]] = {}
    for label in np.unique(labels):
        patch_component = np.flatnonzero(labels == label)
        if len(patch_component) < 4:
            continue
        median_area = float(np.median(patch_area_array[patch_component]))
        transition_patches = np.asarray(
            [
                patch_index
                for patch_index in patch_component
                if not (
                    len(patch_neighbors[patch_index]) <= 1
                    and patch_area_array[patch_index] > median_area * 4.0
                )
            ],
            dtype=np.int64,
        )
        if len(transition_patches) < 4:
            continue
        component = transition_patches
        weights = patch_area_array[component]
        if not np.isfinite(weights).all() or float(weights.sum()) <= 0.0:
            continue
        component_normals = patch_normal_array[component]
        covariance = (
            (component_normals * weights[:, None]).T @ component_normals / weights.sum()
        )
        eigenvalues, eigenvectors = np.linalg.eigh(covariance)
        if eigenvalues[1] <= 1e-8 or eigenvalues[0] > eigenvalues[1] * 0.15:
            continue
        axis = eigenvectors[:, 0]
        dominant = int(np.argmax(np.abs(axis)))
        if axis[dominant] < 0.0:
            axis = -axis
        helper_axis = reference[int(np.argmin(np.abs(reference @ axis)))]
        basis_u = np.cross(axis, helper_axis)
        basis_u /= np.linalg.norm(basis_u)
        basis_v = np.cross(axis, basis_u)
        basis = np.column_stack((basis_u, basis_v))
        face_centers_2d = patch_centroid_array[component] @ basis
        face_normals_2d = component_normals @ basis
        normal_lengths = np.linalg.norm(face_normals_2d, axis=1)
        valid = normal_lengths > 1e-8
        face_normals_2d[valid] /= normal_lengths[valid, None]
        component = component[valid]
        face_centers_2d = face_centers_2d[valid]
        face_normals_2d = face_normals_2d[valid]
        if len(component) < 4:
            continue

        pair_positions = np.arange(len(component))
        if len(pair_positions) > 64:
            pair_positions = np.linspace(0, len(pair_positions) - 1, 64, dtype=int)
        best_center = None
        best_inliers = None
        best_score = (-1, math.inf)
        for first_position in range(len(pair_positions)):
            first = pair_positions[first_position]
            for second in pair_positions[first_position + 1 :]:
                first_normal = face_normals_2d[first]
                second_normal = face_normals_2d[second]
                matrix = np.column_stack((first_normal, -second_normal))
                if abs(float(np.linalg.det(matrix))) < math.sin(math.radians(2.0)):
                    continue
                try:
                    along_normals = np.linalg.solve(
                        matrix, face_centers_2d[second] - face_centers_2d[first]
                    )
                except np.linalg.LinAlgError:
                    continue
                center = face_centers_2d[first] + first_normal * along_normals[0]
                line_residuals = np.abs(
                    (face_centers_2d - center)[:, 0] * face_normals_2d[:, 1]
                    - (face_centers_2d - center)[:, 1] * face_normals_2d[:, 0]
                )
                inliers = line_residuals <= fit_tolerance
                count = int(np.count_nonzero(inliers))
                rms = (
                    float(np.sqrt(np.mean(np.square(line_residuals[inliers]))))
                    if count
                    else math.inf
                )
                score = (count, rms)
                if score[0] > best_score[0] or (
                    score[0] == best_score[0] and score[1] < best_score[1]
                ):
                    best_center, best_inliers, best_score = center, inliers, score
        if (
            best_center is None
            or best_inliers is None
            or best_score[0] < max(4, math.ceil(len(component) * 0.6))
        ):
            continue

        radial = np.linalg.norm(face_centers_2d - best_center, axis=1)
        radius = float(np.median(radial[best_inliers]))
        if not math.isfinite(radius) or radius <= fit_tolerance:
            continue
        profile_mask = best_inliers & (np.abs(radial - radius) <= fit_tolerance)
        profile_patches = component[profile_mask]
        profile_faces = np.asarray(
            [
                face_index
                for patch_index in profile_patches
                for face_index in strict_supports[int(patch_index)]["face_indices"]
            ],
            dtype=np.int64,
        )
        if len(profile_faces) < 8:
            continue
        profile_vertex_ids = np.unique(triangles[profile_faces].reshape(-1))
        profile_points_2d = points[profile_vertex_ids] @ basis
        vertex_radial = np.linalg.norm(profile_points_2d - best_center, axis=1)
        residual = float(np.max(np.abs(vertex_radial - radius)))
        if not math.isfinite(residual) or residual > fit_tolerance:
            continue
        profile_angles = np.mod(
            np.arctan2(
                profile_points_2d[:, 1] - best_center[1],
                profile_points_2d[:, 0] - best_center[0],
            ),
            2.0 * math.pi,
        )
        sorted_angles = np.sort(profile_angles)
        gaps = np.diff(np.r_[sorted_angles, sorted_angles[0] + 2.0 * math.pi])
        coverage = math.degrees(2.0 * math.pi - float(np.max(gaps)))
        if coverage < 90.0 - 1e-3 or coverage > 240.0:
            continue

        inlier_residuals = radial[profile_mask] - radius
        jacobian = np.column_stack(
            (
                (best_center[0] - face_centers_2d[profile_mask, 0])
                / radial[profile_mask],
                (best_center[1] - face_centers_2d[profile_mask, 1])
                / radial[profile_mask],
                -np.ones(len(inlier_residuals)),
            )
        )
        variance = float(
            np.dot(inlier_residuals, inlier_residuals)
            / max(1, len(inlier_residuals) - 3)
        )
        parameter_covariance = variance * np.linalg.pinv(jacobian.T @ jacobian)
        uncertainty = float(math.sqrt(max(0.0, parameter_covariance[2, 2])))
        axial = centroids[profile_faces] @ axis
        axis_origin = basis @ best_center + axis * float(np.mean(axial))
        feature_id = stable_geometry_feature_id(
            "mesh_transition_profile",
            {
                "axis_direction": np.round(axis, 6).tolist(),
                "axis_origin_mm": np.round(axis_origin, 6).tolist(),
                "radius_mm": round(radius, 6),
            },
        )
        candidates[feature_id] = {
            "feature_id": feature_id,
            "axis_direction": axis.tolist(),
            "axis_origin_mm": axis_origin.tolist(),
            "radius_mm": radius,
            "angular_coverage_degrees": coverage,
            "fit_residual_mm": residual,
            "fit_tolerance_mm": fit_tolerance,
            "uncertainty_mm": uncertainty,
            "support_face_indices": sorted(int(value) for value in profile_faces),
        }

    fillets: list[dict[str, Any]] = []
    grooves: list[dict[str, Any]] = []
    contact_index: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None
    if len(candidates) >= 4:
        try:
            contact_index = _transition_contact_index(len(triangles), face_adjacency, face_to_support)
        except MemoryError:
            pass
    for candidate in candidates.values():
        transition_faces = set(candidate["support_face_indices"])
        axis = np.asarray(candidate["axis_direction"], dtype=np.float64)
        axis_origin = np.asarray(candidate["axis_origin_mm"], dtype=np.float64)
        contacts: dict[int, int] | None = None
        if contact_index is not None:
            try:
                contacts = _indexed_transition_contacts(len(triangles), transition_faces, contact_index)
            except MemoryError:
                pass
        if contacts is None:
            contacts = {}
            for left_face, right_face in face_adjacency:
                left_face, right_face = int(left_face), int(right_face)
                if left_face in transition_faces and right_face in face_to_support:
                    support_index = face_to_support[right_face]
                elif right_face in transition_faces and left_face in face_to_support:
                    support_index = face_to_support[left_face]
                else:
                    continue
                contacts[support_index] = contacts.get(support_index, 0) + 1
        supports = []
        for support_index, contact_count in contacts.items():
            support = strict_supports[support_index]
            if transition_faces.intersection(
                int(value) for value in support["face_indices"]
            ):
                continue
            normal = np.asarray(support["normal"], dtype=np.float64)
            if abs(float(np.dot(axis, normal))) > 0.15:
                continue
            origin = np.asarray(support["origin"], dtype=np.float64)
            outward_normal = support["outward_normal"]
            if outward_normal is None:
                continue
            signed_distance = float(np.dot(axis_origin - origin, outward_normal))
            supports.append(
                (normal, signed_distance, contact_count, outward_normal, origin)
            )
        radius = candidate["radius_mm"]
        tolerance = candidate["fit_tolerance_mm"]
        fillet_supports = [
            support
            for support in supports
            if support[1] < 0.0
            and abs(abs(support[1]) - radius) <= max(tolerance * 2.0, radius * 0.15)
        ]
        groove_supports = [
            support
            for support in supports
            if abs(support[1]) <= max(tolerance * 2.0, radius * 0.1)
        ]
        is_fillet = any(
            abs(float(np.dot(left[0], right[0]))) <= math.cos(math.radians(45.0))
            for index, left in enumerate(fillet_supports)
            for right in fillet_supports[index + 1 :]
        )
        is_groove = candidate["angular_coverage_degrees"] >= 110.0 and any(
            abs(float(np.dot(left[0], right[0]))) >= math.cos(math.radians(5.0))
            and float(
                np.median(
                    (
                        points[np.unique(triangles[list(transition_faces)].reshape(-1))]
                        - left[4]
                    )
                    @ left[3]
                )
            )
            < -tolerance
            for index, left in enumerate(groove_supports)
            for right in groove_supports[index + 1 :]
        )
        if is_fillet == is_groove:
            continue
        profile_confidence = max(0.0, 1.0 - candidate["fit_residual_mm"] / tolerance)
        coverage_confidence = min(1.0, candidate["angular_coverage_degrees"] / 70.0)
        candidate.update(
            {
                "kind": "FILLET" if is_fillet else "GROOVE",
                "status": "PROPOSED"
                if profile_confidence * coverage_confidence >= 0.65
                else "UNCERTAIN",
                "confidence": round(profile_confidence * coverage_confidence, 4),
                "confidence_basis": "RADIAL_PROFILE_RESIDUAL_AND_SUPPORT_COVERAGE_HEURISTIC",
                "uncertainty_basis": "MESH_PROFILE_RADIUS_COVARIANCE_HEURISTIC_NOT_METROLOGY",
                "fit_basis": "ORIGINAL_MESH_TRANSITION_FACETS_AND_NEIGHBORING_PLANAR_SUPPORTS",
            }
        )
        (fillets if is_fillet else grooves).append(candidate)
    return fillets, grooves
