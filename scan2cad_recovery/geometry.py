"""Measured four-hole plate proposal; no invented holes or automatic confirmation."""

from __future__ import annotations
import numpy as np
from typing import Literal, NotRequired, TypedDict
from .geometry_evidence import stable_geometry_feature_id


class GeometryError(ValueError):
    pass


class CircleFit(TypedDict):
    center_mm: list[float]
    radius_mm: float
    fit_residual_rms_mm: float
    fit_residual_p95_mm: float
    angular_coverage_degrees: float
    sample_count: int
    feature_id: str


class CircleFeatureEvidence(TypedDict):
    feature_id: str
    status: Literal["PROPOSED", "UNCERTAIN"]
    center_mm: list[float]
    radius_mm: float
    confidence: float
    confidence_basis: Literal["FIT_RESIDUAL_AND_ANGULAR_COVERAGE_HEURISTIC"]
    fit_residual_mm: float
    fit_residual_rms_mm: float
    fit_error_ratio: float
    fit_tolerance_mm: float
    angular_coverage_degrees: float
    uncertainty_mm: float
    support_point_indices: NotRequired[list[int]]
    support_face_indices: NotRequired[list[int]]


class PointCloudCircleEvidence(CircleFeatureEvidence):
    axis_direction: list[float]
    plane_origin_mm: list[float]
    fit_basis: Literal["POINT_CLOUD_OBSERVED_CROSS_SECTION"]
    slice_tolerance_mm: float


class HoleCircle(TypedDict):
    cx: float
    cy: float
    radius: float
    rms: float
    p95: float
    angular_coverage_deg: float
    axial_coverage_mm: float
    sample_count: int
    feature_id: str


class PlateParameters(TypedDict):
    length: float
    width: float
    thickness: float
    hole_diameter: float
    pitch_x: float
    pitch_y: float


class PlateQuality(TypedDict):
    hole_circles: list[HoleCircle]
    point_count: int
    bounds_min_mm: list[float]
    bounds_max_mm: list[float]


class PlateProposal(TypedDict):
    status: Literal["REVIEW_REQUIRED"]
    frame_id: Literal["PART_LOCAL"]
    family: Literal["PLATE_FOUR_HOLES"]
    parameters: PlateParameters
    parameter_origin: dict[str, Literal["MEASURED"]]
    uncertainty: dict[str, str]
    topology: Literal["FOUR_THROUGH_HOLES_HYPOTHESIS"]
    warnings: list[str]
    quality: PlateQuality


def fit_circle_2d(points_mm: np.ndarray) -> CircleFit:
    """Fit a measured circle to planar samples; retain residual and coverage."""
    points = np.asarray(points_mm, dtype=np.float64)
    if (
        points.ndim != 2
        or points.shape[1] != 2
        or not np.isfinite(points).all()
        or len(points) < 3
        or len(points) > 500_000
    ):
        raise GeometryError("INVALID_CIRCLE_POINTS")
    x, y = points[:, 0], points[:, 1]
    design = np.column_stack((2.0 * x, 2.0 * y, np.ones(len(points))))
    try:
        solution, _, rank, _ = np.linalg.lstsq(design, x * x + y * y, rcond=None)
    except np.linalg.LinAlgError as exc:
        raise GeometryError("DEGENERATE_CIRCLE") from exc
    if rank < 3:
        raise GeometryError("DEGENERATE_CIRCLE")
    cx, cy = (float(value) for value in solution[:2])
    radius_squared = float(solution[2] + cx * cx + cy * cy)
    if not np.isfinite(radius_squared) or radius_squared <= 0:
        raise GeometryError("INVALID_RADIUS")
    radius = float(np.sqrt(radius_squared))
    radial_residual = np.hypot(x - cx, y - cy) - radius
    angles = np.sort(np.mod(np.arctan2(y - cy, x - cx), 2.0 * np.pi))
    gaps = np.diff(np.append(angles, angles[0] + 2.0 * np.pi))
    angular_coverage = float(360.0 * (1.0 - np.max(gaps) / (2.0 * np.pi)))
    center = [cx, cy]
    return {
        "center_mm": center,
        "radius_mm": radius,
        "fit_residual_rms_mm": float(np.sqrt(np.mean(radial_residual**2))),
        "fit_residual_p95_mm": float(np.percentile(np.abs(radial_residual), 95)),
        "angular_coverage_degrees": angular_coverage,
        "sample_count": int(len(points)),
        "feature_id": stable_geometry_feature_id(
            "circle",
            {
                "center_mm": np.round(center, 6).tolist(),
                "radius_mm": round(radius, 6),
            },
        ),
    }


def circle_feature_evidence(
    points_mm: np.ndarray,
    support_point_indices: list[int] | None = None,
    *,
    support_face_indices: list[int] | None = None,
    fit_tolerance_mm: float,
    minimum_angular_coverage_degrees: float = 270.0,
) -> CircleFeatureEvidence:
    """Fit a circle to caller-segmented observed points; never discover regions."""
    points = np.asarray(points_mm, dtype=np.float64)
    point_support = support_point_indices is not None
    face_support = support_face_indices is not None
    support_indices = support_point_indices if point_support else support_face_indices
    if (
        point_support == face_support
        or not isinstance(support_indices, list)
        or not support_indices
        or any(type(index) is not int or index < 0 for index in support_indices)
        or len(set(support_indices)) != len(support_indices)
        or (point_support and len(support_indices) != len(points))
    ):
        raise GeometryError("INVALID_CIRCLE_SUPPORT_POINTS")
    if (
        isinstance(fit_tolerance_mm, bool)
        or not isinstance(fit_tolerance_mm, (int, float, np.integer, np.floating))
        or not np.isfinite(fit_tolerance_mm)
        or fit_tolerance_mm <= 0
    ):
        raise GeometryError("INVALID_CIRCLE_FIT_TOLERANCE")
    if (
        isinstance(minimum_angular_coverage_degrees, bool)
        or not isinstance(
            minimum_angular_coverage_degrees, (int, float, np.integer, np.floating)
        )
        or not np.isfinite(minimum_angular_coverage_degrees)
        or not 0.0 <= minimum_angular_coverage_degrees <= 360.0
    ):
        raise GeometryError("INVALID_CIRCLE_COVERAGE_THRESHOLD")

    fit = fit_circle_2d(points)
    residual = fit["fit_residual_p95_mm"]
    rms = fit["fit_residual_rms_mm"]
    tolerance = float(fit_tolerance_mm)
    coverage = fit["angular_coverage_degrees"]
    fit_ratio = min(1.0, residual / tolerance)
    coverage_ratio = min(1.0, coverage / 360.0)
    confidence = max(0.0, 1.0 - fit_ratio) * coverage_ratio
    adequate = residual <= tolerance and coverage >= minimum_angular_coverage_degrees
    evidence: CircleFeatureEvidence = {
        "feature_id": fit["feature_id"],
        "status": "PROPOSED" if adequate else "UNCERTAIN",
        "center_mm": fit["center_mm"],
        "radius_mm": fit["radius_mm"],
        "confidence": confidence,
        "confidence_basis": "FIT_RESIDUAL_AND_ANGULAR_COVERAGE_HEURISTIC",
        "fit_residual_mm": residual,
        "fit_residual_rms_mm": rms,
        "fit_error_ratio": fit_ratio,
        "fit_tolerance_mm": tolerance,
        "angular_coverage_degrees": coverage,
        "uncertainty_mm": residual,
    }
    if point_support:
        evidence["support_point_indices"] = list(support_indices)
    else:
        evidence["support_face_indices"] = list(support_indices)
    return evidence


def fit_point_cloud_circular_section(
    points_mm: np.ndarray,
    *,
    plane_origin_mm: np.ndarray,
    plane_normal: np.ndarray,
    slice_tolerance_mm: float,
    fit_tolerance_mm: float,
    minimum_points: int = 12,
    minimum_angular_coverage_degrees: float = 270.0,
) -> PointCloudCircleEvidence:
    """Fit one observed point-cloud section selected by an explicit plane.

    Points outside the slice band are excluded. The returned support indices
    refer to the original point array; this helper does not infer holes or
    extrapolate an unobserved circle.
    """
    try:
        points = np.asarray(points_mm, dtype=np.float64)
        origin = np.asarray(plane_origin_mm, dtype=np.float64)
        normal = np.asarray(plane_normal, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise GeometryError("INVALID_POINT_CLOUD_SECTION") from exc
    if (
        points.ndim != 2
        or points.shape[1] != 3
        or not 3 <= len(points) <= 500_000
        or not np.isfinite(points).all()
        or origin.shape != (3,)
        or normal.shape != (3,)
        or not np.isfinite(origin).all()
        or not np.isfinite(normal).all()
    ):
        raise GeometryError("INVALID_POINT_CLOUD_SECTION")
    if (
        isinstance(slice_tolerance_mm, bool)
        or not isinstance(slice_tolerance_mm, (int, float, np.integer, np.floating))
        or not np.isfinite(slice_tolerance_mm)
        or slice_tolerance_mm <= 0
        or type(minimum_points) is not int
        or minimum_points < 3
    ):
        raise GeometryError("INVALID_POINT_CLOUD_SECTION_OPTIONS")
    norm = float(np.linalg.norm(normal))
    if not np.isfinite(norm) or norm <= 1e-12:
        raise GeometryError("INVALID_POINT_CLOUD_SECTION_PLANE")
    axis = normal / norm
    dominant = int(np.argmax(np.abs(axis)))
    if axis[dominant] < 0:
        axis = -axis
    helper = np.eye(3, dtype=np.float64)[int(np.argmin(np.abs(axis)))]
    basis_u = np.cross(axis, helper)
    basis_u /= np.linalg.norm(basis_u)
    basis_v = np.cross(axis, basis_u)

    signed_distances = (points - origin) @ axis
    support = np.flatnonzero(np.abs(signed_distances) <= float(slice_tolerance_mm))
    if len(support) < minimum_points:
        raise GeometryError("INSUFFICIENT_POINT_CLOUD_SECTION_SUPPORT")
    selected = points[support] - origin
    planar = np.column_stack((selected @ basis_u, selected @ basis_v))
    circle = circle_feature_evidence(
        planar,
        support_point_indices=[int(index) for index in support],
        fit_tolerance_mm=fit_tolerance_mm,
        minimum_angular_coverage_degrees=minimum_angular_coverage_degrees,
    )
    center = (
        origin + basis_u * circle["center_mm"][0] + basis_v * circle["center_mm"][1]
    )
    return {
        **circle,
        "feature_id": stable_geometry_feature_id(
            "point_cloud_circle_section",
            {
                "axis_direction": np.round(axis, 4).tolist(),
                "center_mm": np.round(center, 3).tolist(),
                "radius_mm": round(float(circle["radius_mm"]), 3),
            },
        ),
        "center_mm": center.tolist(),
        "axis_direction": axis.tolist(),
        "plane_origin_mm": origin.tolist(),
        "fit_basis": "POINT_CLOUD_OBSERVED_CROSS_SECTION",
        "slice_tolerance_mm": float(slice_tolerance_mm),
    }


def _clusters(points: np.ndarray, eps: float) -> list[np.ndarray]:
    """Bounded deterministic voxel connectivity on observed XY wall positions.

    A naive radius-neighbor-pairs query on dense scans can produce O(N^2)
    edges and exhaust memory. XY cell de-duplication bounds the degree of each
    graph node regardless of duplicate source samples.
    """
    cell_size = eps / 2
    voxel = np.floor(points[:, :2] / cell_size).astype(np.int64)
    unique, inverse = np.unique(voxel, axis=0, return_inverse=True)
    if len(unique) > 60_000:
        raise GeometryError("CYLINDER_COMPONENT_BUDGET")
    indices = {(int(x), int(y)): i for i, (x, y) in enumerate(unique)}
    parents = list(range(len(unique)))

    def root(i: int) -> int:
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for i, (x, y) in enumerate(unique):
        # All candidate neighboring cells within a 2.5*eps envelope; this is
        # a proximity *grouping* only, the circle fit remains independent.
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                j = indices.get((int(x) + dx, int(y) + dy))
                if j is not None and j < i:
                    a, b = root(i), root(j)
                    if a != b:
                        parents[max(a, b)] = min(a, b)
    grouped: dict[int, list[int]] = {}
    for point_idx, cell_idx in enumerate(inverse):
        grouped.setdefault(root(int(cell_idx)), []).append(point_idx)
    return [points[ids] for ids in grouped.values() if len(ids) >= 40]


def _circle(points: np.ndarray) -> HoleCircle:
    fit = fit_circle_2d(points[:, :2])
    return dict(
        cx=float(fit["center_mm"][0]),
        cy=float(fit["center_mm"][1]),
        radius=float(fit["radius_mm"]),
        rms=float(fit["fit_residual_rms_mm"]),
        p95=float(fit["fit_residual_p95_mm"]),
        angular_coverage_deg=float(fit["angular_coverage_degrees"]),
        axial_coverage_mm=float(np.ptp(points[:, 2])),
        sample_count=fit["sample_count"],
        feature_id=fit["feature_id"],
    )


def plate_proposal(points_mm: np.ndarray) -> PlateProposal:
    points = np.asarray(points_mm, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise GeometryError("INVALID_POINT_CLOUD")
    if len(points) < 300 or len(points) > 500_000:
        raise GeometryError("PLATE_POINT_BUDGET")
    lo = points.min(axis=0)
    hi = points.max(axis=0)
    size = hi - lo
    length, width, thickness = (float(n) for n in size)
    if not (length > width * 1.25 and width > thickness * 3 and thickness >= 0.25):
        raise GeometryError("UNSUPPORTED_PLATE_ORIENTATION")
    # We require near-boundary top and bottom samples and actual cylindrical
    # walls spanning the thickness. Hole positions are never fabricated.
    zone = (points[:, 2] > lo[2] + thickness * 0.15) & (
        points[:, 2] < hi[2] - thickness * 0.15
    )
    wall = points[zone]
    border = max(2.0, min(width, length) * 0.09)
    wall = wall[
        (wall[:, 0] > lo[0] + border)
        & (wall[:, 0] < hi[0] - border)
        & (wall[:, 1] > lo[1] + border)
        & (wall[:, 1] < hi[1] - border)
    ]
    if len(wall) < 160:
        raise GeometryError("INSUFFICIENT_CYLINDER_WALL_EVIDENCE")
    if len(wall) > 120_000:
        raise GeometryError("CYLINDER_WALL_POINT_BUDGET")
    groups = _clusters(wall, eps=max(0.5, min(width, length) * 0.015))
    if len(groups) != 4:
        raise GeometryError("FOUR_HOLE_WALLS_NOT_OBSERVED")
    circles = sorted((_circle(g) for g in groups), key=lambda c: (c["cy"], c["cx"]))
    radii = np.array([x["radius"] for x in circles])
    zs = np.array([x["axial_coverage_mm"] for x in circles])
    if (
        min(x["angular_coverage_deg"] for x in circles) < 270
        or max(x["rms"] for x in circles) > max(0.2, float(np.mean(radii)) * 0.025)
        or np.ptp(radii) > max(0.2, np.mean(radii) * 0.05)
        or min(zs) < thickness * 0.5
    ):
        raise GeometryError("HOLE_WALL_GEOMETRY_INSUFFICIENT")
    centers = np.array([[x["cx"], x["cy"]] for x in circles])
    xs = sorted(centers[:, 0])
    ys = sorted(centers[:, 1])
    xmid = np.mean(xs)
    ymid = np.mean(ys)
    pitch_x = (xs[2] + xs[3] - xs[0] - xs[1]) / 2
    pitch_y = (ys[2] + ys[3] - ys[0] - ys[1]) / 2
    if (
        pitch_x < 2 * np.mean(radii)
        or pitch_y < 2 * np.mean(radii)
        or abs(xmid - (hi[0] + lo[0]) / 2) > max(0.2, length * 0.01)
        or abs(ymid - (hi[1] + lo[1]) / 2) > max(0.2, width * 0.01)
    ):
        raise GeometryError("NON_RECTANGULAR_OR_OFFCENTER_HOLE_LAYOUT")
    expected = {(sx, sy) for sx in (-1, 1) for sy in (-1, 1)}
    actual = {(int(np.sign(x - xmid)), int(np.sign(y - ymid))) for x, y in centers}
    if actual != expected:
        raise GeometryError("NON_RECTANGULAR_HOLE_PATTERN")
    if length <= pitch_x + 2 * np.mean(radii) or width <= pitch_y + 2 * np.mean(radii):
        raise GeometryError("HOLES_OUTSIDE_PLATE")
    params: PlateParameters = {
        "length": length,
        "width": width,
        "thickness": thickness,
        "hole_diameter": float(2 * np.mean(radii)),
        "pitch_x": float(pitch_x),
        "pitch_y": float(pitch_y),
    }
    return {
        "status": "REVIEW_REQUIRED",
        "frame_id": "PART_LOCAL",
        "family": "PLATE_FOUR_HOLES",
        "parameters": params,
        "parameter_origin": {k: "MEASURED" for k in params},
        "uncertainty": {
            "status": "UNKNOWN",
            "reason": "CALIBRATION_AND_SPATIAL_BOOTSTRAP_UNAVAILABLE",
        },
        "topology": "FOUR_THROUGH_HOLES_HYPOTHESIS",
        "warnings": [
            "PATTERN_TOPOLOGY_REQUIRES_USER_CONFIRMATION",
            "NO_INDEPENDENT_VISIBILITY_MAP",
        ],
        "quality": {
            "hole_circles": circles,
            "point_count": int(len(points)),
            "bounds_min_mm": lo.tolist(),
            "bounds_max_mm": hi.tolist(),
        },
    }
