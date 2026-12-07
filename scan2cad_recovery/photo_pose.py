"""Conservative camera-pose estimation from explicit photo-to-scan ties."""

from __future__ import annotations

import math
import json
from typing import Any

import numpy as np

from .store import Store


_MIN_CORRESPONDENCES = 6
_RECOMMENDED_CORRESPONDENCES = 8
_MAX_CORRESPONDENCES = 256
_MIN_NONPLANARITY_RATIO = 1e-4
_MIN_IMAGE_COVERAGE = 0.002
_MAX_RMS_ERROR_PX = 3.0
_MAX_POINT_ERROR_PX = 10.0


def _failure(status: str, reason: str) -> dict[str, Any]:
    return {
        "status": status,
        "confidence": 0.0,
        "projection_matrix": None,
        "camera_center_mm": None,
        "review_reasons": [reason],
        "review_reason_codes": [status],
        "geometry_changed": False,
        "limitations": [
            "Odhad vychází jen z ručně spárovaných bodů.",
            "Model nepočítá zkreslení objektivu ani nezávislou kalibraci kamery.",
            "Návrh nemění geometrii skenu.",
        ],
    }


def _normalize_points_2d(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    center = points.mean(axis=0)
    mean_distance = np.linalg.norm(points - center, axis=1).mean()
    if mean_distance <= 1e-12:
        raise ValueError("DEGENERATE_IMAGE_POINTS")
    scale = math.sqrt(2.0) / mean_distance
    transform = np.asarray(
        [
            [scale, 0.0, -scale * center[0]],
            [0.0, scale, -scale * center[1]],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    homogeneous = np.column_stack((points, np.ones(len(points))))
    return (transform @ homogeneous.T).T[:, :2], transform


def _normalize_points_3d(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    center = points.mean(axis=0)
    mean_distance = np.linalg.norm(points - center, axis=1).mean()
    if mean_distance <= 1e-12:
        raise ValueError("DEGENERATE_SCAN_POINTS")
    scale = math.sqrt(3.0) / mean_distance
    transform = np.eye(4, dtype=np.float64)
    transform[:3, :3] *= scale
    transform[:3, 3] = -scale * center
    homogeneous = np.column_stack((points, np.ones(len(points))))
    return (transform @ homogeneous.T).T[:, :3], transform


def _rq(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    q, r = np.linalg.qr(np.flipud(matrix).T)
    upper = np.fliplr(np.flipud(r.T))
    rotation = np.flipud(q.T)
    signs = np.sign(np.diag(upper))
    signs[signs == 0.0] = 1.0
    correction = np.diag(signs)
    upper = upper @ correction
    rotation = correction @ rotation
    if np.linalg.det(rotation) < 0.0:
        upper = -upper
        rotation = -rotation
    return upper, rotation


def _fit_projection(
    image_points: np.ndarray, scan_points: np.ndarray
) -> tuple[np.ndarray, float, float]:
    normalized_image, image_transform = _normalize_points_2d(image_points)
    normalized_scan, scan_transform = _normalize_points_3d(scan_points)
    scan_h = np.column_stack((normalized_scan, np.ones(len(normalized_scan))))
    zeros = np.zeros(4, dtype=np.float64)
    rows = []
    for (u, v), point in zip(normalized_image, scan_h):
        rows.append(np.concatenate((point, zeros, -u * point)))
        rows.append(np.concatenate((zeros, point, -v * point)))
    design = np.asarray(rows, dtype=np.float64)
    _, singular_values, right_vectors = np.linalg.svd(design, full_matrices=False)
    if len(singular_values) < 12 or singular_values[-2] <= 1e-12:
        raise ValueError("DEGENERATE_CAMERA_CORRESPONDENCES")
    normalized_projection = right_vectors[-1].reshape(3, 4)
    projection = np.linalg.inv(image_transform) @ normalized_projection @ scan_transform
    scale = float(np.linalg.norm(projection[2, :3]))
    if not math.isfinite(scale) or scale <= 1e-12:
        raise ValueError("UNSTABLE_CAMERA_PROJECTION")
    projection /= scale
    if np.linalg.det(projection[:, :3]) < 0.0:
        projection *= -1.0
    gap = float(singular_values[-2] / max(singular_values[-1], 1e-15))
    condition = float(singular_values[0] / singular_values[-2])
    return projection, gap, condition


def undistort_points_2d(
    points_normalized: np.ndarray,
    distortion_coefficients: list[float] | np.ndarray | None,
) -> np.ndarray:
    """Apply inverse radial and tangential lens distortion compensation (S2C-426)."""
    if distortion_coefficients is None or len(distortion_coefficients) == 0:
        return points_normalized
    coeffs = np.asarray(distortion_coefficients, dtype=np.float64)
    k1 = float(coeffs[0]) if len(coeffs) > 0 else 0.0
    k2 = float(coeffs[1]) if len(coeffs) > 1 else 0.0
    p1 = float(coeffs[2]) if len(coeffs) > 2 else 0.0
    p2 = float(coeffs[3]) if len(coeffs) > 3 else 0.0

    undistorted = points_normalized.copy()
    for _ in range(5):
        r2 = undistorted[:, 0] ** 2 + undistorted[:, 1] ** 2
        radial = 1.0 + k1 * r2 + k2 * (r2**2)
        dx = 2.0 * p1 * undistorted[:, 0] * undistorted[:, 1] + p2 * (
            r2 + 2.0 * (undistorted[:, 0] ** 2)
        )
        dy = (
            p1 * (r2 + 2.0 * (undistorted[:, 1] ** 2))
            + 2.0 * p2 * undistorted[:, 0] * undistorted[:, 1]
        )
        undistorted[:, 0] = (points_normalized[:, 0] - dx) / np.maximum(radial, 1e-9)
        undistorted[:, 1] = (points_normalized[:, 1] - dy) / np.maximum(radial, 1e-9)
    return undistorted


def estimate_camera_pose(
    correspondences: object,
    *,
    image_width: int,
    image_height: int,
    lens_calibration: dict[str, Any] | None = None,
    ransac_iterations: int = 50,
) -> dict[str, Any]:
    """Estimate a review-only pinhole or calibrated PnP pose from 2D and 3D ties (S2C-426)."""
    if (
        isinstance(image_width, bool)
        or isinstance(image_height, bool)
        or not isinstance(image_width, int)
        or not isinstance(image_height, int)
        or image_width <= 0
        or image_height <= 0
    ):
        raise ValueError("INVALID_PHOTO_DIMENSIONS")
    if not isinstance(correspondences, (list, tuple)):
        raise ValueError("INVALID_PHOTO_CORRESPONDENCES")
    count = len(correspondences)
    if count < _MIN_CORRESPONDENCES:
        return _failure(
            "NEEDS_MORE_CORRESPONDENCES", "Přidejte alespoň šest odpovídajících bodů."
        )
    if count > _MAX_CORRESPONDENCES:
        return _failure(
            "TOO_MANY_CORRESPONDENCES", "Proveďte odhad nejvýše z 256 vybraných bodů."
        )

    image_point_values: list[np.ndarray] = []
    scan_point_values: list[np.ndarray] = []
    for item in correspondences:
        if not isinstance(item, dict) or set(item) != {"image_point", "scan_point_mm"}:
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        image = item["image_point"]
        scan = item["scan_point_mm"]
        if (
            not isinstance(image, (list, tuple))
            or len(image) != 2
            or not isinstance(scan, (list, tuple))
            or len(scan) != 3
        ):
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        raw_values = (*image, *scan)
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            for value in raw_values
        ):
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        numeric_values = np.asarray(raw_values, dtype=np.float64)
        if not np.isfinite(numeric_values).all():
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        if not (
            0.0 <= numeric_values[0] <= 1.0
            and 0.0 <= numeric_values[1] <= 1.0
        ):
            raise ValueError("PHOTO_CORRESPONDENCE_COORDINATE_OUT_OF_RANGE")
        image_point_values.append(numeric_values[:2])
        scan_point_values.append(numeric_values[2:])

    image_points = np.asarray(image_point_values, dtype=np.float64)
    scan_points = np.asarray(scan_point_values, dtype=np.float64)

    # Brown-Conrady coefficients operate on normalized *camera rays*, not
    # image coordinates in [0,1]. Convert pixels through K first, and convert
    # back to the image coordinate convention expected by the DLT estimator.
    dist_coeffs = None
    if lens_calibration is not None:
        if not isinstance(lens_calibration, dict):
            return _failure(
                "CALIBRATION_INCOMPLETE", "Kalibrace kamery má neplatný formát."
            )
        try:
            camera_K = np.asarray(
                lens_calibration["intrinsics_matrix"], dtype=np.float64
            )
            if (
                camera_K.shape != (3, 3)
                or not np.isfinite(camera_K).all()
                or camera_K[0, 0] <= 0
                or camera_K[1, 1] <= 0
                or abs(camera_K[2, 2] - 1.0) > 1e-9
            ):
                raise ValueError("INVALID_CAMERA_INTRINSICS")
            dist_coeffs = lens_calibration.get("distortion_coefficients")
            if dist_coeffs:
                pixels = image_points * np.asarray([image_width, image_height])
                pixel_h = np.column_stack((pixels, np.ones(len(pixels))))
                rays = np.linalg.solve(camera_K, pixel_h.T).T
                if np.any(np.abs(rays[:, 2]) < 1e-12):
                    raise ValueError("INVALID_CAMERA_INTRINSICS")
                camera_xy = rays[:, :2] / rays[:, 2, None]
                corrected = undistort_points_2d(camera_xy, dist_coeffs)
                corrected_h = np.column_stack((corrected, np.ones(len(corrected))))
                fixed_pixels = (camera_K @ corrected_h.T).T
                image_points = fixed_pixels[:, :2] / (
                    fixed_pixels[:, 2, None] * np.asarray([image_width, image_height])
                )
                if not np.isfinite(image_points).all():
                    raise ValueError("INVALID_DISTORTION")
        except (KeyError, TypeError, ValueError, np.linalg.LinAlgError) as exc:
            return _failure(
                "CALIBRATION_INCOMPLETE",
                "Kalibrace vyžaduje platnou matici K a koeficienty zkreslení.",
            )

    centered = scan_points - scan_points.mean(axis=0)
    world_singular = np.linalg.svd(centered, compute_uv=False)
    nonplanarity = float(world_singular[-1] / max(world_singular[0], 1e-15))
    if nonplanarity < _MIN_NONPLANARITY_RATIO:
        return _failure(
            "NEEDS_NONPLANAR_POINTS",
            "Vyberte body také z hloubky dílu; body téměř v jedné rovině neurčí polohu kamery spolehlivě.",
        )

    image_coverage = float(
        (image_points[:, 0].max() - image_points[:, 0].min())
        * (image_points[:, 1].max() - image_points[:, 1].min())
    )
    try:
        if count >= 7 and ransac_iterations > 0 and lens_calibration is not None:
            # RANSAC PnP for outlier-resilient fitting
            best_inliers = np.empty(0, dtype=np.int64)
            best_proj = None
            rng = np.random.default_rng(42)
            for _ in range(ransac_iterations):
                sample_idx = rng.choice(count, size=6, replace=False)
                try:
                    cand_proj, _, _ = _fit_projection(
                        image_points[sample_idx], scan_points[sample_idx]
                    )
                    cand_sh = np.column_stack((scan_points, np.ones(count)))
                    cand_ph = (cand_proj @ cand_sh.T).T
                    if np.any(np.abs(cand_ph[:, 2]) <= 1e-12):
                        continue
                    cand_pred = cand_ph[:, :2] / cand_ph[:, 2, None]
                    res_px = np.linalg.norm(
                        (cand_pred - image_points)
                        * np.asarray([image_width, image_height]),
                        axis=1,
                    )
                    inliers = np.flatnonzero(res_px < 4.0)
                    if len(inliers) > len(best_inliers):
                        best_inliers = inliers
                        best_proj = cand_proj
                except Exception:
                    continue
            if len(best_inliers) >= 6:
                projection, nullspace_gap, condition_number = _fit_projection(
                    image_points[best_inliers], scan_points[best_inliers]
                )
            else:
                projection, nullspace_gap, condition_number = _fit_projection(
                    image_points, scan_points
                )
        else:
            projection, nullspace_gap, condition_number = _fit_projection(
                image_points, scan_points
            )
    except (ValueError, np.linalg.LinAlgError) as exc:
        return _failure("LOW_CONFIDENCE", str(exc))

    scan_h = np.column_stack((scan_points, np.ones(count)))
    projected_h = (projection @ scan_h.T).T
    if np.any(np.abs(projected_h[:, 2]) <= 1e-12):
        return _failure("LOW_CONFIDENCE", "Kamera není stabilně určená z těchto bodů.")
    predicted = projected_h[:, :2] / projected_h[:, 2, None]
    residuals_px = np.linalg.norm(
        (predicted - image_points) * np.asarray([image_width, image_height]),
        axis=1,
    )
    rms = float(np.sqrt(np.mean(residuals_px**2)))
    median = float(np.median(residuals_px))
    p95 = float(np.percentile(residuals_px, 95))
    maximum = float(np.max(residuals_px))
    mad = float(np.median(np.abs(residuals_px - median)))
    outlier_threshold = max(5.0, median + 4.0 * max(mad, 0.25))
    outliers = [
        int(i) for i, value in enumerate(residuals_px) if value > outlier_threshold
    ]

    reasons = []
    reason_codes = []
    if count < _RECOMMENDED_CORRESPONDENCES:
        reasons.append("Pro jistější odhad přidejte více nezávislých bodů.")
        reason_codes.append("MORE_CORRESPONDENCES")
    if image_coverage < _MIN_IMAGE_COVERAGE:
        reasons.append("Body zabírají příliš malou část fotografie.")
        reason_codes.append("LOW_IMAGE_COVERAGE")
    if nullspace_gap < 3.0 or condition_number > 1e8:
        reasons.append("Rozložení bodů neurčuje projekci jednoznačně.")
        reason_codes.append("AMBIGUOUS_PROJECTION")
    if rms > _MAX_RMS_ERROR_PX or maximum > _MAX_POINT_ERROR_PX or outliers:
        reasons.append("Některé spárované body nesedí na odhad kamery.")
        reason_codes.append("CORRESPONDENCE_OUTLIERS")
    if lens_calibration is None:
        reasons.append(
            "Chybí kalibrace objektivu; nezkalibrovaná kamera zůstává pouze k revizi (REVIEW_ONLY)."
        )
        reason_codes.append("LENS_CALIBRATION_MISSING")

    confidence = 0.95
    confidence *= min(1.0, count / 10.0)
    confidence *= min(1.0, math.sqrt(max(image_coverage, 0.0)) / 0.1)
    confidence *= math.exp(-rms / 3.0)
    confidence *= min(1.0, max(0.0, (nullspace_gap - 1.0) / 9.0))
    confidence = float(min(0.95, max(0.0, confidence)))

    status = (
        "READY_FOR_REVIEW"
        if not [r for r in reasons if "Chybí kalibrace" not in r] and confidence >= 0.7
        else "LOW_CONFIDENCE"
    )

    pixel_projection = (
        np.diag([float(image_width), float(image_height), 1.0]) @ projection
    )
    try:
        intrinsics, rotation = _rq(pixel_projection[:, :3])
        if abs(intrinsics[2, 2]) <= 1e-12 or abs(np.linalg.det(rotation) - 1.0) > 1e-5:
            raise np.linalg.LinAlgError("UNSTABLE_CAMERA_POSE")
        translation = np.linalg.solve(intrinsics, pixel_projection[:, 3])
        intrinsics_pixels = intrinsics / intrinsics[2, 2]
        camera_center = -rotation.T @ translation
    except np.linalg.LinAlgError:
        return _failure("LOW_CONFIDENCE", "Rozklad polohy kamery není stabilní.")

    # Pixel RMS does not determine camera-center uncertainty in millimetres.
    # A calibrated covariance/3D geometry model is required; never invent one.
    uncertainty_mm = None

    return {
        "status": status,
        "review_only": lens_calibration is None,
        "calibration_status": "CALIBRATED" if lens_calibration else "REVIEW_ONLY",
        "confidence": confidence,
        "correspondence_count": count,
        "camera_model": "CALIBRATED_BROWN_CONRADY_PNP"
        if lens_calibration
        else "ESTIMATED_PINHOLE_NO_LENS_DISTORTION",
        "lens_distortion_compensated": bool(lens_calibration),
        "camera_center_uncertainty_mm": uncertainty_mm,
        "camera_center_uncertainty_status": "UNVERIFIED",
        "projection_matrix": projection.tolist(),
        "intrinsics_pixels": intrinsics_pixels.tolist(),
        "rotation_world_to_camera": rotation.tolist(),
        "translation_world_to_camera_mm": translation.tolist(),
        "camera_center_mm": camera_center.tolist(),
        "reprojection_error_px": {
            "rms": rms,
            "median": median,
            "p95": p95,
            "max": maximum,
        },
        "residual_outlier_indices": outliers,
        "image_coverage_fraction": image_coverage,
        "nonplanarity_ratio": nonplanarity,
        "nullspace_gap": nullspace_gap,
        "condition_number": condition_number,
        "review_reasons": reasons,
        "review_reason_codes": reason_codes,
        "needs_user_confirmation": True,
        "user_confirmed": False,
        "geometry_changed": False,
        "limitations": [
            "Odhad vychází jen ze spárovaných bodů a deklarované kalibrace.",
            "Poloha kamery je návrh k revizi; nemění geometrii skenu.",
        ],
    }


def _validated_rigid_transform(value: object) -> np.ndarray | None:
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


def estimate_project_photo_pose(
    store: Store,
    project_id: str,
    photo_id: str,
    *,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict[str, Any]:
    """Estimate a review-only camera pose from immutable, project-bound photo ties."""
    from .photo_annotations import list_photo_annotations
    from .store import Conflict

    if (
        isinstance(expected_revision, bool)
        or not isinstance(expected_revision, int)
        or expected_revision < 0
    ):
        raise ValueError("INVALID_PROJECT_REVISION")
    with store.connect() as connection:
        project = store.check(connection, project_id, expected_revision)
        photo = connection.execute(
            "SELECT id,relative_path,sha256,width,height FROM reference_photos "
            "WHERE id=? AND project_id=?",
            (photo_id, project_id),
        ).fetchone()
        if photo is None:
            raise KeyError("REFERENCE_PHOTO_NOT_FOUND")
    annotations = list_photo_annotations(store, project_id, photo_id)
    linked_ids = {
        annotation.get("geometry_link", {}).get("asset_id")
        for annotation in annotations
        if annotation.get("scan_correspondences")
    }
    if not linked_ids:
        return {
            "status": "NEEDS_CORRESPONDENCES",
            "question": "Označte na fotce a skenu alespoň šest stejných bodů.",
            "project_id": project_id,
            "photo_id": photo_id,
            "geometry_changed": False,
            "projection_matrix": None,
        }
    if None in linked_ids:
        return {
            "status": "NEEDS_ASSET_LINK",
            "question": "Přiřaďte body ke kalibrovanému skenu.",
            "project_id": project_id,
            "photo_id": photo_id,
            "geometry_changed": False,
            "projection_matrix": None,
        }
    registration_payload = None
    registration_payload_raw = None
    registration_sources = []
    registration_transforms = {}
    if registration_workflow_id is not None:
        if asset_id is not None:
            raise ValueError("PHOTO_ASSET_AND_REGISTRATION_ARE_MUTUALLY_EXCLUSIVE")
        if (
            not isinstance(registration_workflow_id, str)
            or not registration_workflow_id
        ):
            raise ValueError("INVALID_MULTISCAN_WORKFLOW_ID")
        with store.connect() as connection:
            workflow = connection.execute(
                "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
                (registration_workflow_id, project_id),
            ).fetchone()
        if workflow is None:
            raise KeyError("MULTISCAN_WORKFLOW_NOT_FOUND")
        if (
            workflow["type"] != "MULTISCAN_REGISTRATION"
            or workflow["status"] != "CONFIRMED"
        ):
            return {
                "status": "NEEDS_CONFIRMED_REGISTRATION",
                "question": "Nejprve zkontrolujte a potvrďte zarovnání všech scanů.",
                "project_id": project_id,
                "photo_id": photo_id,
                "registration_workflow_id": registration_workflow_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        registration_payload_raw = workflow["payload"]
        try:
            registration_payload = json.loads(registration_payload_raw)
        except (TypeError, ValueError):
            return {
                "status": "INVALID_CONFIRMED_REGISTRATION",
                "project_id": project_id,
                "photo_id": photo_id,
                "registration_workflow_id": registration_workflow_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        if not isinstance(registration_payload, dict):
            return {
                "status": "INVALID_CONFIRMED_REGISTRATION",
                "project_id": project_id,
                "photo_id": photo_id,
                "registration_workflow_id": registration_workflow_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        registration_sources = registration_payload.get("sources", [])
        transform_docs = registration_payload.get("transforms", [])
        if (
            not isinstance(registration_sources, list)
            or len(registration_sources) < 2
            or not isinstance(transform_docs, list)
            or len(transform_docs) != len(registration_sources)
        ):
            return {
                "status": "INVALID_CONFIRMED_REGISTRATION",
                "project_id": project_id,
                "photo_id": photo_id,
                "registration_workflow_id": registration_workflow_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        source_ids = [
            source.get("asset_id")
            for source in registration_sources
            if isinstance(source, dict)
        ]
        if (
            len(source_ids) != len(registration_sources)
            or any(
                not isinstance(source_id, str) or not source_id
                for source_id in source_ids
            )
            or len(set(source_ids)) != len(source_ids)
        ):
            return {
                "status": "INVALID_CONFIRMED_REGISTRATION",
                "project_id": project_id,
                "photo_id": photo_id,
                "registration_workflow_id": registration_workflow_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        for source, matrix_doc in zip(registration_sources, transform_docs):
            matrix = _validated_rigid_transform(matrix_doc)
            if matrix is None or not isinstance(source.get("sha256"), str):
                return {
                    "status": "INVALID_CONFIRMED_REGISTRATION",
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "registration_workflow_id": registration_workflow_id,
                    "geometry_changed": False,
                    "projection_matrix": None,
                }
            if not isinstance(source.get("calibration_binding"), dict):
                return {
                    "status": "REGISTRATION_CALIBRATION_UNBOUND",
                    "question": "Znovu zaregistrujte scan po ověření jeho měřítka.",
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "registration_workflow_id": registration_workflow_id,
                    "geometry_changed": False,
                    "projection_matrix": None,
                }
            registration_transforms[source["asset_id"]] = matrix
        if not linked_ids.issubset(set(source_ids)):
            return {
                "status": "PHOTO_ASSETS_OUTSIDE_REGISTRATION",
                "asset_ids": sorted(linked_ids),
                "project_id": project_id,
                "photo_id": photo_id,
                "registration_workflow_id": registration_workflow_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        selected_asset = None
        active_asset_ids = source_ids
    elif asset_id is None and len(linked_ids) != 1:
        return {
            "status": "NEEDS_ASSET_SELECTION",
            "question": "Vyberte potvrzenou registraci více scanů, nebo zvolte jeden scan.",
            "asset_ids": sorted(linked_ids),
            "project_id": project_id,
            "photo_id": photo_id,
            "geometry_changed": False,
            "projection_matrix": None,
        }
    else:
        selected_asset = asset_id or next(iter(linked_ids))
        if not isinstance(selected_asset, str) or selected_asset not in linked_ids:
            return {
                "status": "ASSET_HAS_NO_PHOTO_CORRESPONDENCES",
                "asset_ids": sorted(linked_ids),
                "project_id": project_id,
                "photo_id": photo_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        active_asset_ids = [selected_asset]

    assets = {}
    calibrations = {}
    calibration_uncertainties_mm = {}
    registration_source_by_id = {
        source["asset_id"]: source for source in registration_sources
    }
    with store.connect() as connection:
        for current_asset_id in active_asset_ids:
            asset = connection.execute(
                "SELECT id,relative_path,sha256 FROM assets WHERE id=? AND project_id=?",
                (current_asset_id, project_id),
            ).fetchone()
            calibration = connection.execute(
                "SELECT scale,reference_id,created_at,evidence_json FROM calibrations WHERE asset_id=? AND project_id=?",
                (current_asset_id, project_id),
            ).fetchone()
            if asset is None:
                raise KeyError("PHOTO_ASSET_NOT_FOUND")
            if calibration is None:
                return {
                    "status": "PHOTO_ASSET_SCALE_UNVERIFIED",
                    "question": "Ověřte měřítko všech scanů před odhadem polohy kamery.",
                    "asset_id": current_asset_id,
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "geometry_changed": False,
                    "projection_matrix": None,
                }
            assets[current_asset_id] = asset
            calibrations[current_asset_id] = calibration
            try:
                calibration_evidence = json.loads(calibration["evidence_json"] or "{}")
            except (TypeError, ValueError):
                calibration_evidence = {}
            if not isinstance(calibration_evidence, dict):
                calibration_evidence = {}
            uncertainty = calibration_evidence.get("calibration_uncertainty_mm")
            calibration_uncertainties_mm[current_asset_id] = (
                float(uncertainty)
                if isinstance(uncertainty, (int, float))
                and not isinstance(uncertainty, bool)
                and math.isfinite(float(uncertainty))
                and float(uncertainty) >= 0
                else None
            )
            if registration_payload is not None:
                source = registration_source_by_id[current_asset_id]
                binding = source["calibration_binding"]
                binding_scale = binding.get("scale_mm_per_source_unit")
                if (
                    source["sha256"] != asset["sha256"]
                    or isinstance(binding_scale, bool)
                    or not isinstance(binding_scale, (int, float))
                    or not math.isfinite(float(binding_scale))
                    or not math.isclose(
                        float(binding_scale),
                        float(calibration["scale"]),
                        rel_tol=1e-12,
                        abs_tol=1e-12,
                    )
                    or binding.get("calibration_reference")
                    != calibration["reference_id"]
                    or binding.get("calibration_created_at")
                    != calibration["created_at"]
                ):
                    return {
                        "status": "STALE_REGISTERED_SCAN_CALIBRATION",
                        "question": "Kalibrace se od registrace změnila. Zaregistrujte scany znovu.",
                        "asset_id": current_asset_id,
                        "project_id": project_id,
                        "photo_id": photo_id,
                        "registration_workflow_id": registration_workflow_id,
                        "geometry_changed": False,
                        "projection_matrix": None,
                    }

    correspondences = []
    contributing_asset_ids = set()
    image_to_scan: dict[tuple[float, ...], tuple[float, ...]] = {}
    scan_to_image: dict[tuple[float, ...], tuple[float, ...]] = {}
    for annotation in annotations:
        ties = annotation.get("scan_correspondences") or []
        linked_asset_id = annotation.get("geometry_link", {}).get("asset_id")
        if not ties or linked_asset_id not in active_asset_ids:
            continue
        link = annotation.get("geometry_link", {})
        asset = assets[linked_asset_id]
        calibration = calibrations[linked_asset_id]
        scale_matches = isinstance(
            link.get("scale_mm_per_source_unit"), (int, float)
        ) and math.isclose(
            float(link["scale_mm_per_source_unit"]),
            float(calibration["scale"]),
            rel_tol=1e-12,
            abs_tol=1e-12,
        )
        if (
            link.get("asset_sha256") != asset["sha256"]
            or not scale_matches
            or link.get("calibration_reference") != calibration["reference_id"]
            or link.get("calibration_created_at") != calibration["created_at"]
        ):
            return {
                "status": "STALE_SCAN_CALIBRATION",
                "question": "Kalibrace skenu se od označení bodů změnila. Zkontrolujte a označte body znovu.",
                "asset_id": selected_asset,
                "project_id": project_id,
                "photo_id": photo_id,
                "geometry_changed": False,
                "projection_matrix": None,
            }
        for tie in ties:
            image_key = tuple(float(value) for value in tie["image_point"])
            scan_key = tuple(float(value) for value in tie["scan_point_mm"])
            if registration_payload is not None:
                transformed = registration_transforms[linked_asset_id] @ np.asarray(
                    [*scan_key, 1.0],
                    dtype=np.float64,
                )
                scan_key = tuple(float(value) for value in transformed[:3])
            if (
                image_key in image_to_scan and image_to_scan[image_key] != scan_key
            ) or (scan_key in scan_to_image and scan_to_image[scan_key] != image_key):
                return {
                    "status": "CONFLICTING_CORRESPONDENCES",
                    "question": "Některý bod je spárovaný s více místy. Opravte označení.",
                    "asset_id": selected_asset,
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "geometry_changed": False,
                    "projection_matrix": None,
                }
            if image_key not in image_to_scan:
                image_to_scan[image_key] = scan_key
                scan_to_image[scan_key] = image_key
                correspondences.append(
                    {
                        "image_point": list(image_key),
                        "scan_point_mm": list(scan_key),
                    }
                )
                contributing_asset_ids.add(linked_asset_id)

    store.verify_checked(project_id, photo["relative_path"], photo["sha256"])
    for asset in assets.values():
        store.verify_checked(project_id, asset["relative_path"], asset["sha256"])
    result = estimate_camera_pose(
        correspondences,
        image_width=int(photo["width"]),
        image_height=int(photo["height"]),
    )
    with store.connect() as connection:
        current = store.project(connection, project_id)
        current_photo = connection.execute(
            "SELECT sha256 FROM reference_photos WHERE id=? AND project_id=?",
            (photo_id, project_id),
        ).fetchone()
        current_assets = {}
        for current_asset_id in active_asset_ids:
            current_assets[current_asset_id] = connection.execute(
                "SELECT a.sha256,c.scale,c.reference_id,c.created_at FROM assets a "
                "JOIN calibrations c ON c.asset_id=a.id AND c.project_id=a.project_id "
                "WHERE a.id=? AND a.project_id=?",
                (current_asset_id, project_id),
            ).fetchone()
        current_workflow = (
            connection.execute(
                "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
                (registration_workflow_id, project_id),
            ).fetchone()
            if registration_workflow_id is not None
            else None
        )
    if current["revision"] != expected_revision:
        raise Conflict("PROJECT_REVISION_CONFLICT")
    if current_photo is None or current_photo["sha256"] != photo["sha256"]:
        raise Conflict("PHOTO_SCAN_BINDING_CHANGED")
    for current_asset_id in active_asset_ids:
        current_asset = current_assets[current_asset_id]
        asset = assets[current_asset_id]
        calibration = calibrations[current_asset_id]
        if (
            current_asset is None
            or current_asset["sha256"] != asset["sha256"]
            or float(current_asset["scale"]) != float(calibration["scale"])
            or current_asset["reference_id"] != calibration["reference_id"]
            or current_asset["created_at"] != calibration["created_at"]
        ):
            raise Conflict("PHOTO_SCAN_BINDING_CHANGED")
    if registration_workflow_id is not None and (
        current_workflow is None
        or current_workflow["type"] != "MULTISCAN_REGISTRATION"
        or current_workflow["status"] != "CONFIRMED"
        or current_workflow["payload"] != registration_payload_raw
    ):
        raise Conflict("PHOTO_REGISTRATION_BINDING_CHANGED")
    return {
        **result,
        "project_id": project_id,
        "project_revision": expected_revision,
        "photo_id": photo_id,
        "photo_sha256": photo["sha256"],
        "asset_id": selected_asset,
        "source_asset_sha256": assets[selected_asset]["sha256"]
        if selected_asset
        else None,
        "scale_mm_per_source_unit": (
            float(calibrations[selected_asset]["scale"]) if selected_asset else None
        ),
        "coordinate_frame": "MULTISCAN_WORLD"
        if registration_workflow_id
        else "SCAN_ASSET",
        "source_asset_ids": sorted(contributing_asset_ids),
        "source_assets": [
            {
                "asset_id": source_id,
                "sha256": assets[source_id]["sha256"],
                "calibration_binding": {
                    "scale_mm_per_source_unit": float(calibrations[source_id]["scale"]),
                    "calibration_reference": calibrations[source_id]["reference_id"],
                    "calibration_created_at": calibrations[source_id]["created_at"],
                    "calibration_uncertainty_mm": calibration_uncertainties_mm[
                        source_id
                    ],
                },
                "transform_to_world_4x4": (
                    registration_transforms[source_id].tolist()
                    if registration_payload is not None
                    else None
                ),
            }
            for source_id in sorted(contributing_asset_ids)
        ],
        "registered_source_asset_ids": (
            active_asset_ids if registration_workflow_id else []
        ),
        "registration_workflow_id": registration_workflow_id,
        "registration_confidence_estimate": (
            registration_payload.get("confidence_estimate")
            if registration_payload is not None
            else None
        ),
        "source_calibration_uncertainty_mm": {
            asset_id: calibration_uncertainties_mm[asset_id]
            for asset_id in sorted(contributing_asset_ids)
        },
        "geometry_changed": False,
    }
