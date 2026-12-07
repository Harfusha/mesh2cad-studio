"""Validated photo-space annotations; never imply 3D projection."""

from __future__ import annotations

import math
import json
from typing import Any

from .store import Conflict, Store, ident, utc


_REGION_TYPES = {"target_part", "fixture", "intentional_feature", "unknown"}
_MAX_POLYGON_POINTS = 128
_MIN_SCAN_CORRESPONDENCES = 6
_MAX_SCAN_CORRESPONDENCES = 64
_MAX_NOTE_LENGTH = 500
_EPSILON = 1e-10
Point2 = tuple[float, float]


def _orientation(a: Point2, b: Point2, c: Point2) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: Point2, b: Point2, point: Point2) -> bool:
    return (
        min(a[0], b[0]) - _EPSILON <= point[0] <= max(a[0], b[0]) + _EPSILON
        and min(a[1], b[1]) - _EPSILON <= point[1] <= max(a[1], b[1]) + _EPSILON
    )


def _segments_intersect(a: Point2, b: Point2, c: Point2, d: Point2) -> bool:
    ab_c = _orientation(a, b, c)
    ab_d = _orientation(a, b, d)
    cd_a = _orientation(c, d, a)
    cd_b = _orientation(c, d, b)

    if (
        (ab_c > _EPSILON and ab_d < -_EPSILON) or (ab_c < -_EPSILON and ab_d > _EPSILON)
    ) and (
        (cd_a > _EPSILON and cd_b < -_EPSILON) or (cd_a < -_EPSILON and cd_b > _EPSILON)
    ):
        return True
    return (
        (abs(ab_c) <= _EPSILON and _on_segment(a, b, c))
        or (abs(ab_d) <= _EPSILON and _on_segment(a, b, d))
        or (abs(cd_a) <= _EPSILON and _on_segment(c, d, a))
        or (abs(cd_b) <= _EPSILON and _on_segment(c, d, b))
    )


def _validate_polygon(polygon: object) -> list[Point2]:
    if (
        not isinstance(polygon, (list, tuple))
        or not 3 <= len(polygon) <= _MAX_POLYGON_POINTS
    ):
        raise ValueError("INVALID_PHOTO_ANNOTATION_POLYGON")

    points: list[Point2] = []
    for point in polygon:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("INVALID_PHOTO_ANNOTATION_POINT")
        x, y = point
        if (
            isinstance(x, bool)
            or isinstance(y, bool)
            or not isinstance(x, (int, float))
            or not isinstance(y, (int, float))
        ):
            raise ValueError("INVALID_PHOTO_ANNOTATION_POINT")
        x, y = float(x), float(y)
        if (
            not math.isfinite(x)
            or not math.isfinite(y)
            or not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0)
        ):
            raise ValueError("PHOTO_ANNOTATION_COORDINATE_OUT_OF_RANGE")
        points.append((x, y))

    if len(set(points)) != len(points):
        raise ValueError("DEGENERATE_PHOTO_ANNOTATION_POLYGON")

    count = len(points)
    for first in range(count):
        a, b = points[first], points[(first + 1) % count]
        for second in range(first + 1, count):
            # Adjacent edges share one endpoint by definition.
            if second == first + 1 or (first == 0 and second == count - 1):
                continue
            c, d = points[second], points[(second + 1) % count]
            if _segments_intersect(a, b, c, d):
                raise ValueError("SELF_INTERSECTING_PHOTO_ANNOTATION_POLYGON")

    twice_area = sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    )
    if abs(twice_area) <= _EPSILON:
        raise ValueError("DEGENERATE_PHOTO_ANNOTATION_POLYGON")

    return points


def _validate_scan_correspondences(
    correspondences: object,
) -> list[dict[str, list[float]]]:
    if correspondences is None:
        return []
    if not isinstance(correspondences, (list, tuple)):
        raise ValueError("INVALID_PHOTO_CORRESPONDENCES")
    if len(correspondences) < _MIN_SCAN_CORRESPONDENCES:
        raise ValueError("PHOTO_CORRESPONDENCES_INSUFFICIENT")
    if len(correspondences) > _MAX_SCAN_CORRESPONDENCES:
        raise ValueError("PHOTO_CORRESPONDENCES_TOO_MANY")

    normalized: list[dict[str, list[float]]] = []
    image_points = set()
    scan_points = set()
    for item in correspondences:
        if not isinstance(item, dict) or set(item) != {"image_point", "scan_point_mm"}:
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        image_point = item["image_point"]
        scan_point = item["scan_point_mm"]
        if not isinstance(image_point, (list, tuple)) or len(image_point) != 2:
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        if not isinstance(scan_point, (list, tuple)) or len(scan_point) != 3:
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        values = (*image_point, *scan_point)
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            for value in values
        ):
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        image_x, image_y, scan_x, scan_y, scan_z = map(float, values)
        if not all(
            math.isfinite(value) for value in (image_x, image_y, scan_x, scan_y, scan_z)
        ):
            raise ValueError("INVALID_PHOTO_CORRESPONDENCE")
        if not (0.0 <= image_x <= 1.0 and 0.0 <= image_y <= 1.0):
            raise ValueError("PHOTO_CORRESPONDENCE_COORDINATE_OUT_OF_RANGE")
        image_key = (image_x, image_y)
        scan_key = (scan_x, scan_y, scan_z)
        if image_key in image_points or scan_key in scan_points:
            raise ValueError("DUPLICATE_PHOTO_CORRESPONDENCE")
        image_points.add(image_key)
        scan_points.add(scan_key)
        normalized.append(
            {"image_point": list(image_key), "scan_point_mm": list(scan_key)}
        )
    return normalized


def validate_photo_annotation(
    region_type: object,
    polygon: object,
    note: object = "",
    scan_correspondences: object = None,
) -> dict[str, Any]:
    """Normalize an image region and optional explicit 2D-to-scan tie points."""
    if not isinstance(region_type, str) or region_type not in _REGION_TYPES:
        raise ValueError("INVALID_PHOTO_REGION_TYPE")
    if not isinstance(note, str):
        raise ValueError("INVALID_PHOTO_ANNOTATION_NOTE")
    note = note.strip()
    if len(note) > _MAX_NOTE_LENGTH:
        raise ValueError("PHOTO_ANNOTATION_NOTE_TOO_LONG")

    points = _validate_polygon(polygon)
    correspondences = _validate_scan_correspondences(scan_correspondences)
    return {
        "region_type": region_type,
        "polygon": [{"x": x, "y": y} for x, y in points],
        "note": note,
        "coordinate_space": "NORMALIZED_IMAGE",
        "image_only": True,
        "projection_status": "NOT_REGISTERED",
        "scan_correspondences": correspondences,
        "geometry_link_status": "PENDING_CAMERA_POSE"
        if correspondences
        else "NOT_LINKED",
    }


def create_photo_annotation(
    store: Store,
    project_id: str,
    photo_id: str,
    expected_revision: int,
    region_type: object,
    polygon: object,
    note: object = "",
    *,
    scan_correspondences: object = None,
    asset_id: str | None = None,
) -> dict[str, Any]:
    """Persist one immutable annotation after project and revision checks."""
    if (
        isinstance(expected_revision, bool)
        or not isinstance(expected_revision, int)
        or expected_revision < 0
    ):
        raise ValueError("INVALID_PROJECT_REVISION")
    normalized = validate_photo_annotation(
        region_type, polygon, note, scan_correspondences
    )
    if normalized["scan_correspondences"] and (
        not isinstance(asset_id, str) or not asset_id.strip()
    ):
        raise ValueError("PHOTO_ASSET_REQUIRED_FOR_CORRESPONDENCES")
    if not normalized["scan_correspondences"] and asset_id is not None:
        raise ValueError("PHOTO_ASSET_WITHOUT_CORRESPONDENCES")
    annotation_id = ident("pann")
    created_at = utc()
    with store.transaction() as connection:
        store.check(connection, project_id, expected_revision)
        photo = connection.execute(
            "SELECT id FROM reference_photos WHERE id=? AND project_id=?",
            (photo_id, project_id),
        ).fetchone()
        if photo is None:
            raise KeyError("REFERENCE_PHOTO_NOT_FOUND")
        if asset_id is not None:
            asset = connection.execute(
                "SELECT id,sha256 FROM assets WHERE id=? AND project_id=?",
                (asset_id, project_id),
            ).fetchone()
            if asset is None:
                raise KeyError("PHOTO_ASSET_NOT_FOUND")
            calibration = connection.execute(
                "SELECT scale,reference_id,created_at FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, project_id),
            ).fetchone()
            if calibration is None:
                raise ValueError("PHOTO_ASSET_SCALE_UNVERIFIED")
        revision = expected_revision + 1
        if asset_id is not None:
            normalized["geometry_link"] = {
                "asset_id": asset_id,
                "asset_sha256": asset["sha256"],
                "scale_mm_per_source_unit": float(calibration["scale"]),
                "calibration_reference": calibration["reference_id"],
                "calibration_created_at": calibration["created_at"],
                "status": "PENDING_CAMERA_POSE",
                "projection_status": "NOT_REGISTERED",
            }
        document = {
            "annotation_id": annotation_id,
            "project_id": project_id,
            "photo_id": photo_id,
            **normalized,
            "created_at": created_at,
            "revision": revision,
        }
        connection.execute(
            "INSERT INTO photo_annotations(id,project_id,photo_id,revision,document,created_at) VALUES(?,?,?,?,?,?)",
            (
                annotation_id,
                project_id,
                photo_id,
                revision,
                json.dumps(
                    document, sort_keys=True, separators=(",", ":"), allow_nan=False
                ),
                created_at,
            ),
        )
        revision = store.bump(connection, project_id, expected_revision)
        store.event(
            connection,
            project_id,
            "REFERENCE_PHOTO_REGION_ANNOTATED",
            {
                "annotation_id": annotation_id,
                "photo_id": photo_id,
                "region_type": region_type,
                "asset_id": asset_id,
                "correspondence_count": len(normalized["scan_correspondences"]),
                "revision": revision,
                "projection_status": "NOT_REGISTERED",
            },
        )
    return {**document, "revision": revision}


def list_photo_annotations(
    store: Store, project_id: str, photo_id: str
) -> list[dict[str, Any]]:
    """Return immutable annotations for a photo bound to the named project."""
    with store.connect() as connection:
        store.project(connection, project_id)
        photo = connection.execute(
            "SELECT id FROM reference_photos WHERE id=? AND project_id=?",
            (photo_id, project_id),
        ).fetchone()
        if photo is None:
            raise KeyError("REFERENCE_PHOTO_NOT_FOUND")
        rows = connection.execute(
            "SELECT document FROM photo_annotations WHERE project_id=? AND photo_id=? ORDER BY revision,id",
            (project_id, photo_id),
        ).fetchall()
    return [json.loads(row["document"]) for row in rows]
