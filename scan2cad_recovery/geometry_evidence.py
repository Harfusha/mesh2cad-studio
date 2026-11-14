"""Evidence labels for reconstructed mesh geometry."""

from __future__ import annotations

import math
import hashlib
import json
from numbers import Real
from typing import Any


def stable_geometry_feature_id(kind: str, measurements: dict[str, Any]) -> str:
    """Return a deterministic ID for one normalized geometric fit signature."""
    if not isinstance(kind, str) or not kind.strip() or not isinstance(measurements, dict) or not measurements:
        raise ValueError("INVALID_GEOMETRY_FEATURE_SIGNATURE")

    def normalize(value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("INVALID_GEOMETRY_FEATURE_SIGNATURE")
        if isinstance(value, Real):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("INVALID_GEOMETRY_FEATURE_SIGNATURE")
            return 0.0 if number == 0.0 else number
        if isinstance(value, (list, tuple)):
            return [normalize(item) for item in value]
        if isinstance(value, dict) and all(isinstance(key, str) for key in value):
            return {key: normalize(item) for key, item in value.items()}
        raise ValueError("INVALID_GEOMETRY_FEATURE_SIGNATURE")

    try:
        payload = json.dumps(
            {"kind": kind.strip().upper(), "measurements": normalize(measurements)},
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("INVALID_GEOMETRY_FEATURE_SIGNATURE") from exc
    digest = hashlib.sha256(payload).hexdigest()[:20]
    return f"{kind.strip().lower()}_{digest}"


def classify_geometry_family(
    *,
    source_geometry_kind: str,
    face_count: int,
    boundary_edge_count: int,
    primitives: dict[str, Any],
) -> dict[str, Any]:
    """Classify only supported primitive candidates; leave organic as unassessed."""
    if (source_geometry_kind not in {"MESH", "POINT_CLOUD"}
            or type(face_count) is not int or face_count < 0
            or type(boundary_edge_count) is not int or boundary_edge_count < 0
            or not isinstance(primitives, dict)):
        raise ValueError("INVALID_GEOMETRY_FAMILY_EVIDENCE")

    if source_geometry_kind == "POINT_CLOUD":
        return {
            "classification": "POINT_CLOUD",
            "organic_classification": "NOT_ASSESSED",
            "supported_primitive_fit_count": 0,
        }

    fits = []
    for key in ("planar_faces", "cylindrical_patches"):
        patches = primitives.get(key, [])
        if not isinstance(patches, list):
            raise ValueError("INVALID_GEOMETRY_FAMILY_EVIDENCE")
        for patch in patches:
            if not isinstance(patch, dict):
                raise ValueError("INVALID_GEOMETRY_FAMILY_EVIDENCE")
            status = patch.get("status", "PROPOSED")
            confidence = patch.get("confidence")
            residual = patch.get("fit_residual_mm")
            indices = patch.get("support_face_indices")
            if (status not in {"PROPOSED", "SUPPORTED"}
                    or isinstance(confidence, bool)
                    or not isinstance(confidence, Real)
                    or not math.isfinite(float(confidence))
                    or float(confidence) < 0.65
                    or isinstance(residual, bool)
                    or not isinstance(residual, Real)
                    or not math.isfinite(float(residual))
                    or float(residual) < 0
                    or not isinstance(indices, list) or not indices
                    or any(type(index) is not int or not 0 <= index < face_count for index in indices)
                    or len(set(indices)) != len(indices)):
                continue
            fits.append((key, frozenset(indices)))

    # Multiple supported analytic patches are a review candidate, not proof of
    # a mechanical family. No primitive fit alone establishes organic shape.
    independent_fits = []
    seen = set()
    for kind, indices in fits:
        signature = (kind, indices)
        if signature not in seen:
            independent_fits.append(signature)
            seen.add(signature)
    if len(independent_fits) >= 2:
        classification = "MECHANICAL_PRIMITIVE_CANDIDATE"
    elif boundary_edge_count:
        classification = "GENERAL_SURFACE_UNCLASSIFIED"
    else:
        classification = "GENERAL_SHAPE_UNCLASSIFIED"
    return {
        "classification": classification,
        "organic_classification": "NOT_ASSESSED",
        "supported_primitive_fit_count": len(independent_fits),
    }


def select_reconstruction_strategy(
    *,
    source_geometry_kind: str,
    face_count: int,
    boundary_edge_count: int,
    nonmanifold_edge_count: int,
    primitive_patch_count: int = 0,
    primitive_evidence: dict[str, Any] | None = None,
    tessellated_face_threshold: int = 20_000,
    analytic_fit_requested: bool = False,
) -> dict[str, Any]:
    """Select the preservation route from input topology and fit evidence."""
    counts = (face_count, boundary_edge_count, nonmanifold_edge_count,
              primitive_patch_count, tessellated_face_threshold)
    if any(type(value) is not int or value < 0 for value in counts):
        raise ValueError("INVALID_RECONSTRUCTION_ROUTE_COUNTS")
    if type(analytic_fit_requested) is not bool:
        raise ValueError("INVALID_RECONSTRUCTION_ROUTE_OPTIONS")
    if source_geometry_kind not in {"MESH", "POINT_CLOUD"}:
        raise ValueError("INVALID_SOURCE_GEOMETRY_KIND")
    if primitive_evidence is None:
        primitive_evidence = {}
    family = classify_geometry_family(
        source_geometry_kind=source_geometry_kind,
        face_count=face_count,
        boundary_edge_count=boundary_edge_count,
        primitives=primitive_evidence,
    )
    if nonmanifold_edge_count:
        raise ValueError("NONMANIFOLD_MESH")

    if source_geometry_kind == "POINT_CLOUD":
        strategy = "POINT_CLOUD_BALL_PIVOTING"
        classification = "POINT_CLOUD"
    elif boundary_edge_count:
        if face_count >= tessellated_face_threshold and (
            not analytic_fit_requested or primitive_patch_count == 0
        ):
            strategy = "OPEN_MESH_AP242_TESSELLATED_PRESERVE"
        elif primitive_patch_count:
            strategy = "OPEN_MESH_PRIMITIVE_AWARE_SURFACE"
        else:
            strategy = "OPEN_MESH_INDEXED_EDGE_SHELL"
        classification = "PRIMITIVE_PATCH_CANDIDATE" if primitive_patch_count else "GENERAL_SURFACE_UNCLASSIFIED"
    else:
        strategy = "CLOSED_MESH_BREP_CANDIDATE"
        classification = "PRIMITIVE_PATCH_CANDIDATE" if primitive_patch_count else "GENERAL_SHAPE_UNCLASSIFIED"

    return {
        "strategy": strategy,
        "geometry_classification": classification,
        "source_geometry_kind": source_geometry_kind,
        "face_count": face_count,
        "boundary_edge_count": boundary_edge_count,
        "nonmanifold_edge_count": nonmanifold_edge_count,
        "primitive_patch_count": primitive_patch_count,
        "analytic_fit_requested": analytic_fit_requested,
        "family_classification": family,
    }


def build_geometry_evidence(
    *,
    triangle_count: int,
    surface_representation: str,
    unknown_regions: list[dict[str, Any]],
    primitives: dict[str, Any] | None = None,
    source_geometry_kind: str = "MESH",
    observed_point_count: int | None = None,
    surface_reconstruction: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe what a mesh reconstruction observed, inferred, or cannot know."""
    if type(triangle_count) is not int or triangle_count < 0:
        raise ValueError("INVALID_GEOMETRY_EVIDENCE_COUNTS")
    if source_geometry_kind not in {"MESH", "POINT_CLOUD"}:
        raise ValueError("INVALID_SOURCE_GEOMETRY_KIND")
    if not isinstance(surface_representation, str) or not surface_representation.strip():
        raise ValueError("INVALID_SURFACE_REPRESENTATION")
    if not isinstance(unknown_regions, list):
        raise ValueError("INVALID_UNKNOWN_REGION_EVIDENCE")
    for region in unknown_regions:
        if (
            not isinstance(region, dict)
            or region.get("status") != "UNKNOWN"
            or not isinstance(region.get("reason"), str)
            or not region["reason"].strip()
        ):
            raise ValueError("INVALID_UNKNOWN_REGION_EVIDENCE")

    if primitives is None:
        primitives = {}
    elif not isinstance(primitives, dict):
        raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
    inferred: list[dict[str, Any]] = []
    point_cloud_surface_faces = False
    if source_geometry_kind == "POINT_CLOUD":
        if type(observed_point_count) is not int or observed_point_count < 1:
            raise ValueError("INVALID_GEOMETRY_EVIDENCE_COUNTS")
        if not isinstance(surface_reconstruction, dict):
            raise ValueError("MISSING_POINT_CLOUD_SURFACE_EVIDENCE")
        reconstructed_face_count = surface_reconstruction.get("face_count", triangle_count)
        if type(reconstructed_face_count) is not int or reconstructed_face_count != triangle_count:
            raise ValueError("INVALID_GEOMETRY_EVIDENCE_COUNTS")
        point_cloud_surface_faces = True
        inferred.append({
            "kind": "POINT_CLOUD_SURFACE",
            "status": "REVIEW_REQUIRED",
            "basis": surface_reconstruction.get("algorithm", "POINT_CLOUD_SURFACE_RECONSTRUCTION"),
            "confidence": surface_reconstruction.get("confidence"),
            "confidence_basis": surface_reconstruction.get("confidence_basis"),
            "face_count": surface_reconstruction.get("face_count", triangle_count),
            "boundary_edge_count": surface_reconstruction.get("boundary_edge_count"),
        })
    for key, kind in (
        ("planar_faces", "PLANE_PATCH"),
        ("cylindrical_patches", "CYLINDRICAL_PATCH"),
        ("circular_patches", "CIRCULAR_PATCH"),
        ("holes", "HOLE_FEATURE"),
        ("fillets", "FILLET_FEATURE"),
        ("grooves", "GROOVE_FEATURE"),
    ):
        patches = primitives.get(key, [])
        if not isinstance(patches, list):
            raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
        for patch in patches:
            if not isinstance(patch, dict):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            status = patch.get("status", "UNCERTAIN")
            if not isinstance(status, str) or not status.strip():
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            confidence = patch.get("confidence")
            if confidence is not None and (
                isinstance(confidence, bool)
                or not isinstance(confidence, Real)
                or not math.isfinite(float(confidence))
                or not 0.0 <= float(confidence) <= 1.0
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            confidence_basis = patch.get("confidence_basis")
            if confidence_basis is not None and (
                not isinstance(confidence_basis, str) or not confidence_basis.strip()
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            feature_id = patch.get("feature_id")
            if feature_id is not None and (
                not isinstance(feature_id, str) or not feature_id.strip()
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            support_face_indices = patch.get("support_face_indices")
            if support_face_indices is not None and (
                (source_geometry_kind != "MESH" and not point_cloud_surface_faces)
                or not isinstance(support_face_indices, list)
                or not support_face_indices
                or any(
                    type(index) is not int or not 0 <= index < triangle_count
                    for index in support_face_indices
                )
                or len(set(support_face_indices)) != len(support_face_indices)
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            support_point_indices = patch.get("support_point_indices")
            if support_point_indices is not None and (
                source_geometry_kind != "POINT_CLOUD"
                or not isinstance(support_point_indices, list)
                or not support_point_indices
                or type(observed_point_count) is not int
                or any(
                    type(index) is not int or not 0 <= index < observed_point_count
                    for index in support_point_indices
                )
                or len(set(support_point_indices)) != len(support_point_indices)
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            if support_face_indices is not None and support_point_indices is not None:
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            uncertainty_mm = patch.get("uncertainty_mm")
            if uncertainty_mm is not None and (
                isinstance(uncertainty_mm, bool)
                or not isinstance(uncertainty_mm, Real)
                or not math.isfinite(float(uncertainty_mm))
                or float(uncertainty_mm) < 0.0
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            for field in ("fit_residual_mm", "fit_residual_rms_mm", "fit_tolerance_mm"):
                value = patch.get(field)
                if value is None and field == "fit_residual_mm":
                    value = patch.get("rms_error_mm")
                if value is not None and (
                    isinstance(value, bool)
                    or not isinstance(value, Real)
                    or not math.isfinite(float(value))
                    or float(value) < 0.0
                    or (field == "fit_tolerance_mm" and float(value) == 0.0)
                ):
                    raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            if key in {"circular_patches", "holes", "fillets", "grooves"} and (
                (support_face_indices is None and support_point_indices is None)
                or uncertainty_mm is None
                or not any(patch.get(field) is not None for field in (
                    "fit_residual_mm", "fit_residual_rms_mm", "rms_error_mm"
                ))
            ):
                raise ValueError("INCOMPLETE_FEATURE_EVIDENCE")
            ratio = patch.get("fit_error_ratio")
            if ratio is not None and (
                isinstance(ratio, bool)
                or not isinstance(ratio, Real)
                or not math.isfinite(float(ratio))
                or not 0.0 <= float(ratio) <= 1.0
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            coverage = patch.get("angular_coverage_degrees")
            if coverage is not None and (
                isinstance(coverage, bool)
                or not isinstance(coverage, Real)
                or not math.isfinite(float(coverage))
                or not 0.0 <= float(coverage) <= 360.0
            ):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            face_count = patch.get("face_count")
            if face_count is not None and (type(face_count) is not int or face_count < 0):
                raise ValueError("INVALID_PRIMITIVE_EVIDENCE")
            item = {
                "kind": kind,
                "feature_id": feature_id,
                "status": status,
                "basis": patch.get("fit_basis", "FIT_TO_OBSERVED_TRIANGLES"),
                "confidence": patch.get("confidence"),
                "confidence_basis": patch.get("confidence_basis"),
                "fit_residual_mm": patch.get("fit_residual_mm", patch.get("rms_error_mm")),
                "fit_residual_rms_mm": patch.get("fit_residual_rms_mm"),
                "fit_error_ratio": patch.get("fit_error_ratio"),
                "fit_tolerance_mm": patch.get("fit_tolerance_mm"),
                "angular_coverage_degrees": patch.get("angular_coverage_degrees"),
                "face_count": patch.get("face_count"),
                "uncertainty_mm": uncertainty_mm,
                "support_face_indices": support_face_indices,
                "support_point_indices": support_point_indices,
                "support_geometry_kind": (
                    "DERIVED_POINT_CLOUD_SURFACE"
                    if support_face_indices is not None and point_cloud_surface_faces
                    else None
                ),
            }
            inferred.append({name: value for name, value in item.items() if value is not None})
    return {
        "schema_version": 1,
        "observed_regions": ([{
            "kind": "SOURCE_POINT_CLOUD",
            "status": "OBSERVED",
            "point_count": observed_point_count,
        }] if source_geometry_kind == "POINT_CLOUD" else ([{
            "kind": "SOURCE_MESH_SURFACE",
            "status": "OBSERVED",
            "triangle_count": triangle_count,
            "surface_representation": surface_representation,
        }] if triangle_count else [])),
        "inferred_regions": inferred,
        "unknown_regions": list(unknown_regions),
        "occluded_regions": {
            "status": "NOT_ASSESSED",
            "reason": "Single-mesh input has no scanner viewpoint or visibility metadata.",
        },
        "completed_regions": [],
        "parametric_editability": "NOT_PARAMETRIC",
    }
