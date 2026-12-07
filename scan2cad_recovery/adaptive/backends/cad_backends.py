"""Parametric CAD, multi-hypothesis CSG, completion, and inverse rendering backends (§4.4)."""

from __future__ import annotations

import logging
import math
from typing import Any, cast
import numpy as np
import numpy.typing as npt
import scipy.optimize  # type: ignore[import-untyped]
import scipy.spatial  # type: ignore[import-untyped]

from ..contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
    CapabilityReport,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    Region,
    ResourceEstimate,
    compute_geometry_hash,
    sha256_of_array,
)
from ..photogrammetry import CameraParameters, PhotogrammetryEngine
from .photogrammetry_backend import _decode_image_bgr, _extract_camera
from .registry import ReconstructionBackend

logger = logging.getLogger(__name__)
_CAD_FIT_POINT_LIMIT = 2000
_CAD_EXACT_FALLBACK_FACE_LIMIT = 4096


def _cad_quality_sample(points: np.ndarray) -> np.ndarray:
    if len(points) <= _CAD_FIT_POINT_LIMIT:
        return points
    indices = np.random.default_rng(0).choice(
        len(points), size=_CAD_FIT_POINT_LIMIT, replace=False
    )
    return points[indices]


def parametric_box_cad_ir(
    extents: list[float] | tuple[float, ...] | np.ndarray,
    center: list[float] | tuple[float, ...] | np.ndarray,
    point_count: int,
) -> dict[str, Any]:
    """Describe an adaptive box hypothesis as an editable CAD feature graph."""
    size = np.asarray(extents, dtype=np.float64)
    origin = np.asarray(center, dtype=np.float64)
    if (
        size.shape != (3,)
        or origin.shape != (3,)
        or not np.isfinite(size).all()
        or not np.isfinite(origin).all()
        or np.any(size <= 0)
        or isinstance(point_count, bool)
        or not isinstance(point_count, int)
        or point_count < 0
    ):
        raise ValueError("INVALID_ADAPTIVE_BOX_PARAMETERS")
    return {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "family": "GENERAL_ARBITRARY",
        "parameters": {
            "bbox_x": float(size[0]),
            "bbox_y": float(size[1]),
            "bbox_z": float(size[2]),
            "point_count": float(point_count),
        },
        "features": [
            {
                "id": "base_box",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {
                    "length": "bbox_x",
                    "width": "bbox_y",
                    "height": "bbox_z",
                    "position": [
                        float(origin[0]),
                        float(origin[1]),
                        float(origin[2] - size[2] / 2.0),
                    ],
                },
            }
        ],
        "result_feature_id": "base_box",
    }


def parametric_holed_plate_cad_ir(
    extents: list[float] | tuple[float, ...] | np.ndarray,
    center: list[float] | tuple[float, ...] | np.ndarray,
    holes: list[tuple[float, float, float]],
    point_count: int,
    hole_depth: float | None = None,
) -> dict[str, Any]:
    """Describe an adaptive holed plate with independently editable holes."""
    if not holes:
        raise ValueError("ADAPTIVE_HOLED_PLATE_REQUIRES_HOLES")
    normalized = np.asarray(holes, dtype=np.float64)
    if (
        normalized.ndim != 2
        or normalized.shape[1] != 3
        or not np.isfinite(normalized).all()
        or np.any(normalized[:, 2] <= 0)
        or (
            hole_depth is not None
            and (not math.isfinite(hole_depth) or hole_depth <= 0)
        )
    ):
        raise ValueError("INVALID_ADAPTIVE_PLATE_HOLES")

    cad_ir = parametric_box_cad_ir(extents, center, point_count)
    cad_ir["family"] = "PLATE"
    previous = "base_box"
    for index, (x, y, radius) in enumerate(normalized, start=1):
        feature_id = f"hole_{index}"
        feature = {
            "id": feature_id,
            "operation": "HOLE_PATTERN",
            "depends_on": [previous],
            "target": previous,
            "points": [[float(x), float(y)]],
            "diameter": float(radius * 2.0),
            "depth_mode": "BLIND" if hole_depth is not None else "THROUGH",
        }
        if hole_depth is not None:
            feature["depth"] = float(hole_depth)
        cad_ir["features"].append(feature)
        previous = feature_id
    cad_ir["result_feature_id"] = previous
    return cad_ir


def parametric_cylinder_cad_ir(
    radius: float,
    height: float,
    center: list[float] | tuple[float, ...] | np.ndarray,
    point_count: int,
) -> dict[str, Any]:
    """Describe an adaptive cylinder as an editable CAD feature graph."""
    origin = np.asarray(center, dtype=np.float64)
    if (
        not math.isfinite(radius)
        or not math.isfinite(height)
        or radius <= 0
        or height <= 0
        or origin.shape != (3,)
        or not np.isfinite(origin).all()
        or isinstance(point_count, bool)
        or not isinstance(point_count, int)
        or point_count < 0
    ):
        raise ValueError("INVALID_ADAPTIVE_CYLINDER_PARAMETERS")
    return {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "family": "CYLINDER",
        "parameters": {
            "radius": float(radius),
            "height": float(height),
            "point_count": float(point_count),
        },
        "features": [
            {
                "id": "cylinder_body",
                "operation": "CYLINDER",
                "parameters": {
                    "radius": "radius",
                    "height": "height",
                    "position": [
                        float(origin[0]),
                        float(origin[1]),
                        float(origin[2] - height / 2.0),
                    ],
                },
            }
        ],
        "result_feature_id": "cylinder_body",
    }


def _box_surface_residuals(
    pts: npt.NDArray[np.float64],
    center: npt.NDArray[np.float64],
    half: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    """True unsigned point-to-AABB-surface residual vector per point (fixes F-016 shrinkage bug)."""
    d = np.abs(pts - center) - half
    outside_dist = np.linalg.norm(np.maximum(d, 0.0), axis=1)
    # Inside box: distance to nearest face is max component (which is <= 0)
    inside_mask = np.all(d < 0.0, axis=1)
    inside_dist = np.where(inside_mask, -np.max(d, axis=1), 0.0)
    return np.asarray(outside_dist + inside_dist, dtype=np.float64)


def _detect_interior_hole_evidence(
    pts: np.ndarray, min_b: np.ndarray, max_b: np.ndarray
) -> dict[str, Any]:
    """Detect whether interior XY footprint shows genuine missing-interior hole evidence (F-043)."""
    ext = np.maximum(max_b - min_b, 1e-3)
    center = (min_b + max_b) / 2.0
    rel = np.linalg.norm(pts[:, :2] - center[:2], axis=1)
    max_r = min(ext[0], ext[1]) * 0.45
    if max_r < 2.0 or len(pts) < 30:
        return {"has_hole": False, "estimated_radius": 0.0, "confidence": 0.0}

    inner_r = max_r * 0.35
    outer_r = max_r * 0.75
    inner_pts = pts[rel <= inner_r]
    ring_pts = pts[(rel > inner_r) & (rel <= outer_r)]

    inner_area = math.pi * (inner_r**2)
    ring_area = math.pi * (outer_r**2 - inner_r**2)
    inner_dens = len(inner_pts) / max(inner_area, 1e-6)
    ring_dens = len(ring_pts) / max(ring_area, 1e-6)
    expected_inner = ring_dens * inner_area

    # Only infer an opening when ring is strongly sampled (expected_inner >= 6) AND inner zone is starkly depleted
    if expected_inner >= 6.0 and len(ring_pts) >= 24 and inner_dens < 0.15 * ring_dens:
        return {
            "has_hole": True,
            "is_through": len(inner_pts) <= 1,
            "estimated_radius": float(inner_r * 0.9),
            "confidence": float(min(0.95, 1.0 - inner_dens / max(ring_dens, 1e-6))),
        }
    return {"has_hole": False, "estimated_radius": 0.0, "confidence": 0.0}


def _score_cad_shape_fit(solid: Any, pts: np.ndarray) -> tuple[float, float, float]:
    """Score deterministically sampled bidirectional tessellated-surface fit."""
    try:
        pts = _cad_quality_sample(np.asarray(pts, dtype=np.float64))
        verts_raw, tris_raw = solid.tessellate(0.5)
        if not verts_raw or not tris_raw:
            return float("inf"), float("inf"), 0.1
        import trimesh

        mesh = trimesh.Trimesh(
            vertices=np.array([(v.x, v.y, v.z) for v in verts_raw], dtype=np.float64),
            faces=np.asarray(tris_raw, dtype=np.int64),
            process=True,
        )
        samples, _ = trimesh.sample.sample_surface(
            mesh, min(2000, max(200, len(pts) * 3)), seed=0
        )
        triangles = np.asarray(mesh.triangles, dtype=np.float64)
        points = np.asarray(pts, dtype=np.float64)
        origin = triangles[0, 0].copy()
        from ...scan_cleaning import _closest_surface_distances
        from ...triangle_distance import point_triangle_distances_safe

        shifted_triangles = triangles - origin
        shifted_points = points - origin
        p_to_m, complete = _closest_surface_distances(
            shifted_points, shifted_triangles, point_batch_size=64
        )
        # shortcut: retain conservative bounds above 4096 faces; revisit with an accelerated exact search.
        if len(shifted_triangles) <= _CAD_EXACT_FALLBACK_FACE_LIMIT:
            for index in np.flatnonzero(~complete):
                point = np.broadcast_to(
                    shifted_points[index], (len(shifted_triangles), 3)
                )
                p_to_m[index] = float(
                    np.min(point_triangle_distances_safe(point, shifted_triangles))
                )
        p_tree = scipy.spatial.KDTree(pts)
        m_to_p, _ = p_tree.query(samples)
        rms = float(
            math.sqrt(0.5 * (float(np.mean(p_to_m**2)) + float(np.mean(m_to_p**2))))
        )
        p95 = float(max(np.percentile(p_to_m, 95), np.percentile(m_to_p, 95)))
        ext_diag = max(float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))), 1.0)
        conf = float(np.clip(math.exp(-rms / (ext_diag * 0.08)), 0.05, 0.96))
        return rms, p95, conf
    except Exception:
        return float("inf"), float("inf"), 0.1


def _cad_point_frame(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Use a right-handed PCA frame for thin measured parts; preserve other frames."""
    origin = np.mean(points, axis=0)
    covariance = np.cov(points - origin, rowvar=False)
    values, vectors = np.linalg.eigh(covariance)
    if values[1] < max(values[2], 1e-12) * 0.01 or values[0] >= max(
        values[1], 1e-12
    ) * 0.1:
        return points, np.eye(3), np.zeros(3)
    z_axis = vectors[:, 0]
    x_axis = vectors[:, 2]
    y_axis = np.cross(z_axis, x_axis)
    y_axis /= np.linalg.norm(y_axis)
    axes = np.column_stack((x_axis, y_axis, z_axis))
    local = (points - origin) @ axes
    return local, axes, origin


def _place_cad_shape(shape: Any, axes: np.ndarray, origin: np.ndarray) -> Any:
    """Map a part-local OCC shape back into the measured coordinate frame."""
    from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

    rotation = Rotation.from_matrix(axes)
    rotvec = rotation.as_rotvec()
    angle = float(np.linalg.norm(rotvec))
    if angle > 1e-12:
        shape = shape.rotate((0, 0, 0), tuple(rotvec / angle), math.degrees(angle))
    return shape.translate(tuple(origin))


def _cad_frame_metadata(axes: np.ndarray, origin: np.ndarray) -> dict[str, Any]:
    transform = np.eye(4, dtype=np.float64)
    transform[:3, :3] = axes
    transform[:3, 3] = origin
    return {"coordinate_frame_transform": transform.tolist()}


def _parametric_cad_ir_in_frame(
    cad_ir: dict[str, Any], axes: np.ndarray, origin: np.ndarray
) -> dict[str, Any]:
    transform = np.asarray(
        _cad_frame_metadata(axes, origin)["coordinate_frame_transform"], dtype=np.float64
    )
    if np.allclose(transform, np.eye(4), atol=1e-12, rtol=0.0):
        return cad_ir
    previous = cad_ir["result_feature_id"]
    cad_ir["features"].append(
        {
            "id": "measured_coordinate_frame",
            "operation": "TRANSFORM",
            "target": previous,
            "parameters": {"matrix": transform.tolist()},
        }
    )
    cad_ir["result_feature_id"] = "measured_coordinate_frame"
    return cad_ir


class MultiHypothesisCadBackend:
    """Multi-hypothesis CSG candidate generator using evidence-backed feature tests (F-043, A-18)."""

    def probe(self) -> CapabilityReport:
        avail = True
        reason = None
        try:
            import cadquery  # noqa: F401
        except ImportError as exc:
            avail = False
            reason = f"CADQUERY_NOT_INSTALLED: {exc}"
        return CapabilityReport(
            backend_id="multi_hypothesis_cad",
            available=avail,
            version="1.1.0",
            description="Multi-hypothesis parametric CSG candidate generator scoring box, evidence-backed bore, and cylinder.",
            supported_representations=[CandidateRepresentation.BREP_SOLID],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
                EvidenceKind.MULTIVIEW_TRIANGULATED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="LGPL-2.1",
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return "FLAT" in region.flags or region.target_family in (
            "plate",
            "cylinder",
            "sleeve",
        )

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=350.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.4,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        try:
            import cadquery as cq
        except ImportError as exc:
            return BackendResult(
                backend_id="multi_hypothesis_cad",
                status="UNAVAILABLE",
                failure_code=f"CADQUERY_MISSING: {exc}",
            )

        all_pts = [obs.samples for obs in request.observations if len(obs.samples) > 0]
        if not all_pts:
            return BackendResult(
                backend_id="multi_hypothesis_cad",
                status="FAILED",
                failure_code="NO_POINTS",
            )

        measured_pts = np.vstack(all_pts).astype(np.float64)
        if len(measured_pts) < 10:
            return BackendResult(
                backend_id="multi_hypothesis_cad",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        pts, cad_axes, cad_origin = _cad_point_frame(measured_pts)
        frame_metadata = _cad_frame_metadata(cad_axes, cad_origin)
        fit_pts = _cad_quality_sample(measured_pts)
        fit_metadata = {
            "source_fit_sample_count": len(fit_pts),
            "source_fit_measured_point_count": len(measured_pts),
        }

        min_b = pts.min(axis=0)
        max_b = pts.max(axis=0)
        extents = np.maximum(max_b - min_b, 0.2)
        center = (min_b + max_b) / 2.0
        hole_info = _detect_interior_hole_evidence(pts, min_b, max_b)

        candidates: list[Candidate] = []

        # Hypothesis 1: Solid Rectangular Plate (no unverified hole fabrication! F-043)
        try:
            solid_box = (
                cq.Workplane("XY")
                .box(float(extents[0]), float(extents[1]), float(extents[2]))
                .translate((float(center[0]), float(center[1]), float(center[2])))
                .val()
            )
            solid_box = _place_cad_shape(solid_box, cad_axes, cad_origin)
            rms, p95, conf = _score_cad_shape_fit(solid_box, fit_pts)
            ghash = compute_geometry_hash(solid_box)
            candidates.append(
                Candidate(
                    id=f"cad_hypo_solid_plate_{ghash[:10]}",
                    region_ids=[r.id for r in request.target_regions],
                    representation=CandidateRepresentation.BREP_SOLID,
                    artifact_hash=ghash,
                    geometry_hash=ghash,
                    geometry_ref=solid_box,
                    is_solid=bool(solid_box.Volume() > 0),
                    confidence=conf,
                    validation_status="UNVALIDATED",
                    metrics={
                        **fit_metadata,
                        "volume_mm3": float(solid_box.Volume()),
                        "source_fit_rms_mm": rms,
                        "source_fit_p95_mm": p95,
                    },
                    metadata={
                        **frame_metadata,
                        "family": "plate",
                        "features": ["box"],
                        "parametric_cad_ir": _parametric_cad_ir_in_frame(
                            parametric_box_cad_ir(extents, center, len(pts)),
                            cad_axes,
                            cad_origin,
                        ),
                    },
                )
            )
        except Exception as exc:
            logger.warning("Solid plate hypothesis failed: %s", exc)

        # Hypothesis 2: Plate with Bore ONLY when point evidence shows interior opening (F-043)
        if hole_info["has_hole"]:
            try:
                hole_r = float(hole_info["estimated_radius"])
                depth = float(extents[2] * (1.2 if hole_info["is_through"] else 0.75))
                plate = (
                    cq.Workplane("XY")
                    .box(float(extents[0]), float(extents[1]), float(extents[2]))
                    .translate((float(center[0]), float(center[1]), float(center[2])))
                )
                if hole_info["is_through"]:
                    plate_bored = plate.faces(">Z").workplane().hole(hole_r * 2.0).val()
                else:
                    plate_bored = (
                        plate.faces(">Z")
                        .workplane()
                        .hole(hole_r * 2.0, depth=depth)
                        .val()
                    )
                plate_bored = _place_cad_shape(plate_bored, cad_axes, cad_origin)
                rms, p95, conf = _score_cad_shape_fit(plate_bored, fit_pts)
                ghash = compute_geometry_hash(plate_bored)
                candidates.append(
                    Candidate(
                        id=f"cad_hypo_bored_plate_{ghash[:10]}",
                        region_ids=[r.id for r in request.target_regions],
                        representation=CandidateRepresentation.BREP_SOLID,
                        artifact_hash=ghash,
                        geometry_hash=ghash,
                        geometry_ref=plate_bored,
                        is_solid=bool(plate_bored.Volume() > 0),
                        confidence=conf,
                        validation_status="UNVALIDATED",
                        metrics={
                            **fit_metadata,
                            "volume_mm3": float(plate_bored.Volume()),
                            "source_fit_rms_mm": rms,
                            "source_fit_p95_mm": p95,
                        },
                        metadata={
                            **frame_metadata,
                            "family": "plate",
                            "features": ["box", "evidence_hole"],
                            "hole_info": hole_info,
                            "parametric_cad_ir": _parametric_cad_ir_in_frame(
                                parametric_holed_plate_cad_ir(
                                    extents,
                                    center,
                                    [(0.0, 0.0, hole_r)],
                                    len(pts),
                                    hole_depth=None if hole_info["is_through"] else depth,
                                ),
                                cad_axes,
                                cad_origin,
                            ),
                        },
                    )
                )
            except Exception as exc:
                logger.warning("Bored plate hypothesis failed: %s", exc)

        # Hypothesis 2b: Plate with through-holes detected via circle evidence (F-043, A-18)
        if extents[0] > extents[1] * 1.2 and extents[1] > extents[2] * 2.5:
            try:
                from scan2cad_recovery.geometry import plate_proposal

                prop = plate_proposal(pts)
                holes = prop.get("quality", {}).get("hole_circles", [])
                if holes:
                    plate_wp = (
                        cq.Workplane("XY")
                        .box(float(extents[0]), float(extents[1]), float(extents[2]))
                        .translate(
                            (float(center[0]), float(center[1]), float(center[2]))
                        )
                    )
                    for h in holes:
                        plate_wp = (
                            plate_wp.faces(">Z")
                            .workplane()
                            .moveTo(float(h["cx"]), float(h["cy"]))
                            .hole(float(h["radius"] * 2.0), float(extents[2]) * 1.2)
                        )
                    solid_holed = plate_wp.val()
                    solid_holed = _place_cad_shape(solid_holed, cad_axes, cad_origin)
                    rms, p95, conf = _score_cad_shape_fit(solid_holed, fit_pts)
                    ghash = compute_geometry_hash(solid_holed)
                    candidates.append(
                        Candidate(
                            id=f"cad_hypo_holed_plate_{ghash[:10]}",
                            region_ids=[r.id for r in request.target_regions],
                            representation=CandidateRepresentation.BREP_SOLID,
                            artifact_hash=ghash,
                            geometry_hash=ghash,
                            geometry_ref=solid_holed,
                            is_solid=bool(solid_holed.Volume() > 0),
                            confidence=conf,
                            validation_status="UNVALIDATED",
                            metrics={
                                **fit_metadata,
                                "volume_mm3": float(solid_holed.Volume()),
                                "source_fit_rms_mm": rms,
                                "source_fit_p95_mm": p95,
                                "holes_count": len(holes),
                            },
                            metadata={
                                **frame_metadata,
                                "family": "plate",
                                "features": ["box", "holes"],
                                "holes": holes,
                                "parametric_cad_ir": _parametric_cad_ir_in_frame(
                                    parametric_holed_plate_cad_ir(
                                        extents,
                                        center,
                                        [
                                            (
                                                float(h["cx"] - center[0]),
                                                float(h["cy"] - center[1]),
                                                float(h["radius"]),
                                            )
                                            for h in holes
                                        ],
                                        len(pts),
                                    ),
                                    cad_axes,
                                    cad_origin,
                                ),
                            },
                        )
                    )
            except Exception as exc:
                logger.debug("Holed plate hypothesis skipped: %s", exc)

        # Hypothesis 3: Cylinder
        try:
            radius = float((extents[0] + extents[1]) / 4.0)
            height = float(extents[2])
            cyl_solid = (
                cq.Workplane("XY")
                .cylinder(height, radius)
                .translate((float(center[0]), float(center[1]), float(center[2])))
                .val()
            )
            cyl_solid = _place_cad_shape(cyl_solid, cad_axes, cad_origin)
            rms, p95, conf = _score_cad_shape_fit(cyl_solid, fit_pts)
            ghash = compute_geometry_hash(cyl_solid)
            candidates.append(
                Candidate(
                    id=f"cad_hypo_cyl_{ghash[:10]}",
                    region_ids=[r.id for r in request.target_regions],
                    representation=CandidateRepresentation.BREP_SOLID,
                    artifact_hash=ghash,
                    geometry_hash=ghash,
                    geometry_ref=cyl_solid,
                    is_solid=bool(cyl_solid.Volume() > 0),
                    confidence=conf,
                    validation_status="UNVALIDATED",
                    metrics={
                        **fit_metadata,
                        "volume_mm3": float(cyl_solid.Volume()),
                        "source_fit_rms_mm": rms,
                        "source_fit_p95_mm": p95,
                    },
                    metadata={
                        **frame_metadata,
                        "family": "cylinder",
                        "features": ["cylinder"],
                        "parametric_cad_ir": _parametric_cad_ir_in_frame(
                            parametric_cylinder_cad_ir(radius, height, center, len(pts)),
                            cad_axes,
                            cad_origin,
                        ),
                    },
                )
            )
        except Exception as exc:
            logger.warning("Cylinder hypothesis failed: %s", exc)

        # Hypothesis 4: Universal RANSAC CSG / Prismatic Extrusion / Revolute Solid Search (A-18)
        if len(pts) >= 24:
            try:
                import tempfile
                from pathlib import Path
                from ...universal_cad_reconstruction import reconstruct_universal_cad

                with tempfile.TemporaryDirectory(prefix="s2c_univ_csg_") as tmp_dir:
                    ucad = reconstruct_universal_cad(
                        pts, output_dir=Path(tmp_dir), tolerance_mm=0.25
                    )
                    step_p = ucad.get("step_path")
                    if (
                        step_p
                        and Path(step_p).is_file()
                        and ucad.get("solid_count", 0) >= 1
                    ):
                        u_solid = cq.importers.importStep(str(step_p)).val()
                        is_valid = getattr(u_solid, "isValid", None)
                        volume = getattr(u_solid, "Volume", None)
                        if (
                            u_solid is not None
                            and callable(is_valid)
                            and callable(volume)
                            and is_valid()
                            and float(volume()) > 0.0
                        ):
                            u_solid = _place_cad_shape(u_solid, cad_axes, cad_origin)
                            u_rms, u_p95, u_conf = _score_cad_shape_fit(u_solid, fit_pts)
                            u_hash = compute_geometry_hash(u_solid)
                            candidates.append(
                                Candidate(
                                    id=f"cad_hypo_univ_{u_hash[:10]}",
                                    region_ids=[r.id for r in request.target_regions],
                                    representation=CandidateRepresentation.BREP_SOLID,
                                    artifact_hash=u_hash,
                                    geometry_hash=u_hash,
                                    geometry_ref=u_solid,
                                    is_solid=True,
                                    confidence=u_conf,
                                    validation_status="UNVALIDATED",
                                    metrics={
                                        **fit_metadata,
                                        "volume_mm3": float(u_solid.Volume()),
                                        "source_fit_rms_mm": u_rms,
                                        "source_fit_p95_mm": u_p95,
                                    },
                                    metadata={
                                        **frame_metadata,
                                        "family": str(
                                            ucad.get("strategy", "universal_csg")
                                        ).lower(),
                                        "features": [
                                            "universal_csg",
                                            f"primitives_{ucad.get('primitive_count', 0)}",
                                        ],
                                        "strategy": ucad.get("strategy"),
                                    },
                                )
                            )
            except Exception as exc:
                logger.debug("Universal CSG/revolve hypothesis skipped: %s", exc)

        scoring_failures = sum(
            not all(
                math.isfinite(c.metrics.get(metric, float("inf")))
                for metric in ("source_fit_rms_mm", "source_fit_p95_mm")
            )
            for c in candidates
        )
        candidates = [
            c
            for c in candidates
            if all(
                math.isfinite(c.metrics.get(metric, float("inf")))
                for metric in ("source_fit_rms_mm", "source_fit_p95_mm")
            )
        ]
        candidates.sort(
            key=lambda c: (
                c.metrics.get("source_fit_rms_mm", float("inf")),
                c.metrics.get("source_fit_p95_mm", float("inf")),
            )
        )
        return BackendResult(
            backend_id="multi_hypothesis_cad",
            status="SUCCESS" if candidates else "FAILED",
            candidates=candidates,
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "hypotheses_generated": len(candidates),
                "hole_detected": hole_info["has_hole"],
                "surface_fit_scoring_failures": scoring_failures,
            },
        )


class PointCloudCompletionBackend:
    """Symmetry & boundary extrapolation prior baseline (honest heuristic, no neural weights; F-044)."""

    def probe(self) -> CapabilityReport:
        return CapabilityReport(
            backend_id="point_cloud_completion",
            available=True,
            version="1.1.0",
            description="Symmetry-checked reflection and boundary hole-fill heuristic baseline (not AdaPoinTr weights).",
            supported_representations=[CandidateRepresentation.POINT_CLOUD],
            supported_evidence_kinds=[EvidenceKind.GENERATIVE_HYPOTHESIS],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
            baseline_proxy=True,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return region.observability < 0.6 or "SCAN_GAP" in region.flags

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=300.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.3,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        all_pts = [obs.samples for obs in request.observations if len(obs.samples) > 0]
        if not all_pts:
            return BackendResult(
                backend_id="point_cloud_completion",
                status="FAILED",
                failure_code="NO_POINTS",
            )

        pts = np.vstack(all_pts).astype(np.float64, copy=False)
        if len(pts) < 10:
            return BackendResult(
                backend_id="point_cloud_completion",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        centroid = np.mean(pts, axis=0)
        cov = np.cov((pts - centroid).T)
        _, eigvecs = np.linalg.eigh(cov)
        kdtree = scipy.spatial.KDTree(pts)
        ext_diag = max(float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))), 1.0)

        # Evaluate reflection residuals across all 3 principal axes; keep mirror only if asymmetry residual low (F-044)
        best_sym_inferred = np.zeros((0, 3), dtype=np.float64)
        best_sym_rms = float("inf")
        sym_verified = False
        diff = pts - centroid
        for ax in range(3):
            n_ax = eigvecs[:, ax]
            refl = pts - 2.0 * np.dot(diff, n_ax)[:, None] * n_ax
            d_r, _ = kdtree.query(refl)
            # Mirror overlap score on points that DO have counterparts (< 15% diag) vs far missing side
            near_mask = d_r <= ext_diag * 0.15
            if near_mask.sum() >= max(4, int(0.35 * len(pts))):
                sym_rms = float(np.sqrt(np.mean(d_r[near_mask] ** 2)))
                if sym_rms < best_sym_rms:
                    best_sym_rms = sym_rms
                    best_sym_inferred = refl[d_r > 3.0]
                    sym_verified = sym_rms <= ext_diag * 0.05

        hole_inferred_pts: list[np.ndarray] = []
        if len(pts) >= 20:
            k_nn = min(15, len(pts) - 1)
            _, nn_indices = kdtree.query(pts, k=k_nn)
            boundary_candidates = []
            stride = max(1, len(pts) // 300)
            for i in range(0, len(pts), stride):
                nbrs = pts[nn_indices[i, 1:]]
                diffs = nbrs - pts[i]
                if len(diffs) >= 4:
                    cov_local = np.cov(diffs.T)
                    _, ev_local = np.linalg.eigh(cov_local)
                    t1, t2 = ev_local[:, 2], ev_local[:, 1]
                    angles = np.arctan2(np.dot(diffs, t2), np.dot(diffs, t1))
                    sorted_angles = np.sort(angles)
                    max_gap = max(
                        float(np.max(np.diff(sorted_angles))),
                        float(2.0 * np.pi - (sorted_angles[-1] - sorted_angles[0])),
                    )
                    if max_gap > 2.0:
                        boundary_candidates.append(pts[i])

            if len(boundary_candidates) >= 4:
                b_pts = np.array(boundary_candidates)
                b_center = np.mean(b_pts, axis=0)
                for bp in b_pts:
                    inward_vec = b_center - bp
                    dist_c = float(np.linalg.norm(inward_vec))
                    if 2.0 < dist_c < 40.0:
                        step_pt = bp + (inward_vec / dist_c) * min(3.0, dist_c * 0.5)
                        hole_inferred_pts.append(step_pt)

        pool: list[np.ndarray] = []
        if sym_verified and len(best_sym_inferred) > 0:
            pool.append(best_sym_inferred)
        if hole_inferred_pts:
            h_pts = np.array(hole_inferred_pts, dtype=np.float64)
            h_dists, _ = kdtree.query(h_pts)
            valid_h = h_pts[h_dists > 2.0]
            if len(valid_h) > 0:
                pool.append(valid_h)

        # F-009 / F-044: Hypothesis observation contains ONLY inferred points, NEVER mutating or re-emitting raw points!
        inferred_only = (
            np.vstack(pool).astype(np.float64, copy=False)
            if pool
            else np.zeros((0, 3), dtype=np.float64)
        )
        obs_hash = sha256_of_array(inferred_only)
        prior_conf = 0.55 if sym_verified else 0.30

        out_obs = Observation(
            id=f"completion_obs_{obs_hash[:12]}",
            asset_hash=obs_hash,
            source_kind="SYMMETRY_MLS_COMPLETION_PRIOR",
            samples=inferred_only,
            evidence_kind=EvidenceKind.GENERATIVE_HYPOTHESIS,
            metadata={
                "raw_point_count": len(pts),
                "inferred_only_count": len(inferred_only),
                "symmetry_verified": sym_verified,
                "symmetry_rms_mm": best_sym_rms
                if math.isfinite(best_sym_rms)
                else None,
            },
        )

        # Candidate preview holds combined cloud marked distinctly non-solid, unvalidated, generative
        preview_cloud = (
            np.vstack([pts, inferred_only]) if len(inferred_only) > 0 else pts
        )
        cand_hash = sha256_of_array(preview_cloud)
        cand = Candidate(
            id=f"completion_cand_{cand_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.POINT_CLOUD,
            artifact_hash=cand_hash,
            geometry_hash=cand_hash,
            geometry_ref=preview_cloud,
            is_solid=False,
            confidence=prior_conf,
            validation_status="UNVALIDATED",
            metrics={"inferred_points": float(len(inferred_only))},
            metadata={
                "is_generative": True,
                "symmetry_verified": sym_verified,
                "baseline_heuristic": True,
            },
        )

        return BackendResult(
            backend_id="point_cloud_completion",
            status="SUCCESS",
            candidates=[cand],
            evidence_produced=[out_obs] if len(inferred_only) > 0 else [],
            evidence_kind=EvidenceKind.GENERATIVE_HYPOTHESIS,
            warnings=[
                "Generative prior baseline only; raw evidence untouched and verification required."
            ],
            diagnostic_details={
                "inferred_points": int(len(inferred_only)),
                "symmetry_verified": sym_verified,
                "algorithm": "SYMMETRY_AND_BOUNDARY_HEURISTIC",
            },
        )


_BOX_CORNER_SIGNS = np.array(
    [
        [-1, -1, -1], [-1, -1, 1], [-1, 1, -1], [-1, 1, 1],
        [1, -1, -1], [1, -1, 1], [1, 1, -1], [1, 1, 1],
    ],
    dtype=np.float64,
)


def _render_box_silhouette_mask(
    center: np.ndarray,
    dims: np.ndarray,
    cam: CameraParameters,
    h: int,
    w: int,
    rvec: np.ndarray | None = None,
) -> np.ndarray | None:
    """Project a parametric box into calibrated image frame and rasterize filled 2D silhouette."""
    import cv2

    corners = center + _BOX_CORNER_SIGNS * (dims * 0.5)
    cam_pts = (cam.r_mat @ corners.T + cam.t_vec.reshape(3, 1)).T
    if np.any(cam_pts[:, 2] <= 5.0):
        return None
    if rvec is None:
        rvec, _ = cv2.Rodrigues(cam.r_mat)
    proj, _ = cv2.projectPoints(corners, rvec, cam.t_vec, cam.k_matrix, cam.dist_coeffs)
    uv = np.round(proj.reshape(-1, 2)).astype(np.int32)
    if len(uv) < 3:
        return None
    hull = cv2.convexHull(uv)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillConvexPoly(mask, hull, 255)
    return mask


class InverseRenderingOptimizerBackend:
    """Real analysis-by-synthesis optimizer minimizing 2D silhouette + 3D point surface residual (F-016)."""

    def probe(self) -> CapabilityReport:
        avail = True
        reason = None
        try:
            import cadquery  # noqa: F401
            import cv2  # noqa: F401
        except ImportError as exc:
            avail = False
            reason = f"MISSING_DEPENDENCY: {exc}"
        return CapabilityReport(
            backend_id="inverse_rendering_optimizer",
            available=avail,
            version="2.0.0",
            description="Differentiable/numeric analysis-by-synthesis CAD optimization against rendered photo silhouettes.",
            supported_representations=[CandidateRepresentation.BREP_SOLID],
            supported_evidence_kinds=[EvidenceKind.IMAGE_CONSTRAINED],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        photos = [
            obs
            for obs in request.observations
            if obs.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
        ]
        has_valid_photo = False
        for photo in photos:
            image = _decode_image_bgr(photo.metadata)
            if image is not None and _extract_camera(photo.metadata, image.shape) is not None:
                has_valid_photo = True
                break
        has_pts = any(len(obs.samples) > 0 for obs in request.observations)
        return has_valid_photo and has_pts

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=350.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.8,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        try:
            import cadquery as cq
            import cv2  # noqa: F401
        except ImportError as exc:
            return BackendResult(
                backend_id="inverse_rendering_optimizer",
                status="UNAVAILABLE",
                failure_code=f"DEPENDENCY_MISSING: {exc}",
            )

        all_pts = [obs.samples for obs in request.observations if len(obs.samples) > 0]
        if not all_pts:
            return BackendResult(
                backend_id="inverse_rendering_optimizer",
                status="FAILED",
                failure_code="NO_POINTS",
            )

        # Require real calibrated photo(s) + pose + foreground mask (F-016)
        photos = [
            obs
            for obs in request.observations
            if obs.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
        ]
        views: list[tuple[np.ndarray, CameraParameters]] = []
        photo_engine = PhotogrammetryEngine()
        for p in photos:
            img = _decode_image_bgr(p.metadata)
            if img is None:
                continue
            cam = _extract_camera(p.metadata, img.shape)
            if cam is None:
                continue
            fg = p.metadata.get("foreground_mask")
            if isinstance(fg, np.ndarray) and fg.shape[:2] == img.shape[:2]:
                mask_bin = (fg > 127).astype(np.uint8) * 255
            else:
                mask_bin = photo_engine.extract_foreground_mask(img)
            if np.any(mask_bin > 0):
                views.append((mask_bin, cam))

        if not views:
            return BackendResult(
                backend_id="inverse_rendering_optimizer",
                status="FAILED",
                failure_code="MISSING_CALIBRATED_PHOTO_SILHOUETTE",
                warnings=[
                    "Inverse rendering requires real image pixels, foreground silhouette, and calibrated pose."
                ],
            )

        view_rvecs = [cv2.Rodrigues(cam.r_mat)[0] for _, cam in views]

        pts = np.vstack(all_pts).astype(np.float64)
        min_b = pts.min(axis=0)
        max_b = pts.max(axis=0)
        initial_dim = np.maximum(max_b - min_b, 1.0)
        center = (min_b + max_b) / 2.0

        def _silhouette_iou(dims: np.ndarray) -> float:
            ious: list[float] = []
            for (obs_mask, cam), rvec in zip(views, view_rvecs):
                pred = _render_box_silhouette_mask(
                    center, dims, cam, obs_mask.shape[0], obs_mask.shape[1], rvec
                )
                if pred is None:
                    ious.append(0.0)
                    continue
                inter = np.logical_and(pred > 127, obs_mask > 127).sum()
                union = np.logical_or(pred > 127, obs_mask > 127).sum()
                ious.append(float(inter) / max(float(union), 1.0))
            return float(np.mean(ious)) if ious else 0.0

        def loss_fn(params: np.ndarray) -> np.ndarray:
            dims = np.asarray(params, dtype=np.float64)
            half = dims * 0.5
            pts_res = _box_surface_residuals(pts, center, half)
            # Combine 3D surface fit residual + rendered pixel silhouette discrepancy
            sil_errs = []
            for (obs_mask, cam), rvec in zip(views, view_rvecs):
                pred = _render_box_silhouette_mask(
                    center, dims, cam, obs_mask.shape[0], obs_mask.shape[1], rvec
                )
                if pred is None:
                    sil_errs.append(50.0)
                else:
                    inter = np.logical_and(pred > 127, obs_mask > 127).sum()
                    union = np.logical_or(pred > 127, obs_mask > 127).sum()
                    iou = float(inter) / max(float(union), 1.0)
                    # Scaled residual comparable to mm scale
                    sil_errs.append((1.0 - iou) * math.sqrt(len(pts)) * 10.0)
            return np.concatenate([pts_res, np.asarray(sil_errs, dtype=np.float64)])

        init_vec = loss_fn(initial_dim)
        init_cost = 0.5 * float(np.sum(init_vec**2))
        init_iou = _silhouette_iou(initial_dim)

        res = scipy.optimize.least_squares(
            loss_fn,
            x0=initial_dim,
            bounds=(initial_dim * 0.5, initial_dim * 1.5),
            diff_step=0.5,
            max_nfev=30,
        )

        optimized_dim = res.x
        final_cost = float(res.cost)
        final_iou = _silhouette_iou(optimized_dim)
        optimized_solid = cast(cq.Shape, (
            cq.Workplane("XY")
            .box(
                float(optimized_dim[0]),
                float(optimized_dim[1]),
                float(optimized_dim[2]),
            )
            .translate((float(center[0]), float(center[1]), float(center[2])))
            .val()
        ))
        rms_mm, p95_mm, conf = _score_cad_shape_fit(optimized_solid, pts)
        # Blend pixel IoU into calibration-free score
        conf = float(np.clip(0.5 * conf + 0.5 * final_iou, 0.05, 0.96))
        ghash = compute_geometry_hash(optimized_solid)

        cand = Candidate(
            id=f"inv_render_cand_{ghash[:10]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.BREP_SOLID,
            artifact_hash=ghash,
            geometry_hash=ghash,
            geometry_ref=optimized_solid,
            is_solid=bool(optimized_solid.Volume() > 0),
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "volume_mm3": float(optimized_solid.Volume()),
                "cost": final_cost,
                "silhouette_iou": final_iou,
                "source_fit_rms_mm": rms_mm,
                "source_fit_p95_mm": p95_mm,
            },
            metadata={"optimized_dimensions": [float(x) for x in optimized_dim]},
        )

        return BackendResult(
            backend_id="inverse_rendering_optimizer",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.IMAGE_CONSTRAINED,
            diagnostic_details={
                "initial_cost": init_cost,
                "final_cost": final_cost,
                "initial_silhouette_iou": init_iou,
                "final_silhouette_iou": final_iou,
                "view_count": len(views),
            },
        )
