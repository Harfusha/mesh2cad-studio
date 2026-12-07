"""Independent geometric, topological, and evidence-consistency validation gate (F-003, F-004, F-005, F-019)."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import uuid
from pathlib import Path
from typing import Any
import numpy as np
import scipy.spatial  # type: ignore[import-untyped]
import trimesh

from ..result_quality import classify_reconstruction_result
from .contracts import (
    Candidate,
    CandidateRepresentation,
    ValidationReceipt,
    compute_geometry_hash,
)
from .evidence_map import EvidenceMap, VoxelState

_SOURCE_TESSELLATION_TOLERANCE_MM = 0.05


def _mesh_edge_counts(mesh: trimesh.Trimesh) -> tuple[int, int]:
    if mesh.is_watertight:
        return 0, 0
    incidence = np.bincount(mesh.edges_unique_inverse)
    return int(np.count_nonzero(incidence == 1)), int(np.count_nonzero(incidence > 2))


def _snapshot_json_default(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        if value.dtype.kind in "buif":
            array = np.ascontiguousarray(value)
            return {
                "__numpy_array_sha256__": hashlib.sha256(array.data).hexdigest(),
                "dtype": value.dtype.str,
                "shape": list(value.shape),
            }
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return str(value)


def _sample_candidate_surface(
    cand: Candidate, n_samples: int = 2000
) -> tuple[np.ndarray, np.ndarray | None, float | None, bool]:
    """Extract surface samples (and interior check points for solids), volume_mm3, watertight flag."""
    g = cand.geometry_ref
    if g is None:
        return np.zeros((0, 3), dtype=np.float64), None, None, False

    if isinstance(g, np.ndarray):
        pts = np.asarray(g, dtype=np.float64)
        return pts, None, None, False

    if hasattr(g, "tessellate"):
        try:
            verts_raw, tris_raw = g.tessellate(0.35)
            if not verts_raw or not tris_raw:
                return np.zeros((0, 3), dtype=np.float64), None, 0.0, False
            v_arr = np.array([(v.x, v.y, v.z) for v in verts_raw], dtype=np.float64)
            f_arr = np.asarray(tris_raw, dtype=np.int64)
            tmesh = trimesh.Trimesh(vertices=v_arr, faces=f_arr, process=True)
            surf_pts, _ = trimesh.sample.sample_surface(
                tmesh, min(n_samples, max(200, len(f_arr) * 4)), seed=0
            )
            surf_arr = np.asarray(surf_pts, dtype=np.float64)
            closed = bool(tmesh.is_watertight) or (
                hasattr(g, "ShapeType") and str(g.ShapeType()) == "Solid"
            )
            vol = (
                float(abs(g.Volume()))
                if hasattr(g, "Volume")
                else (float(abs(tmesh.volume)) if tmesh.is_watertight else 0.0)
            )
            interior_pts = None
            if closed and vol > 0 and len(surf_arr) > 0:
                lo, hi = surf_arr.min(axis=0), surf_arr.max(axis=0)
                rng = np.random.default_rng(7)
                grid = rng.uniform(lo, hi, size=(400, 3))
                try:
                    if tmesh.is_watertight:
                        inside = tmesh.contains(grid)
                        if inside.any():
                            interior_pts = grid[inside]
                except Exception:
                    pass
            return surf_arr, interior_pts, vol, closed
        except Exception:
            return np.zeros((0, 3), dtype=np.float64), None, 0.0, False

    v_attr = getattr(g, "vertices", None)
    f_attr = getattr(g, "faces", None)
    if (
        v_attr is not None
        and f_attr is not None
        and not callable(v_attr)
        and not callable(f_attr)
    ):
        mesh = g
        surf_pts, _ = trimesh.sample.sample_surface(
            mesh, min(n_samples, max(200, len(mesh.faces) * 4)), seed=0
        )
        surf_arr = np.asarray(surf_pts, dtype=np.float64)
        closed = bool(getattr(mesh, "is_watertight", False))
        vol = float(abs(mesh.volume)) if closed else 0.0
        interior_pts = None
        if closed and vol > 0 and len(surf_arr) > 0:
            lo, hi = surf_arr.min(axis=0), surf_arr.max(axis=0)
            rng = np.random.default_rng(7)
            grid = rng.uniform(lo, hi, size=(400, 3))
            try:
                inside = mesh.contains(grid)
                if inside.any():
                    interior_pts = grid[inside]
            except Exception:
                pass
        return surf_arr, interior_pts, vol, closed

    return np.zeros((0, 3), dtype=np.float64), None, None, False


def _verify_step_roundtrip(geom: Any) -> bool | None:
    """Perform true B-Rep STEP export + re-import verification when shape is OCC."""
    if not hasattr(geom, "exportStep") and not hasattr(geom, "wrapped"):
        return None
    try:
        import cadquery as cq

        with tempfile.TemporaryDirectory(prefix="s2c_step_rt_") as td:
            step_path = Path(td) / "candidate.step"
            cq.exporters.export(geom, str(step_path))
            if not step_path.is_file() or step_path.stat().st_size == 0:
                return False
            reimported = cq.importers.importStep(str(step_path))
            sols = reimported.solids().vals() if hasattr(reimported, "solids") else []
            reimported_shape = reimported.val()
            return bool(
                len(sols) > 0
                and hasattr(reimported_shape, "Volume")
                and float(reimported_shape.Volume()) > 0.0
            )
    except Exception:
        return False


def _source_surface_distances(
    candidate: Candidate, measured_points: np.ndarray, sampled_surface: np.ndarray
) -> np.ndarray:
    geometry = candidate.geometry_ref
    if hasattr(geometry, "tessellate"):
        verts, faces = geometry.tessellate(_SOURCE_TESSELLATION_TOLERANCE_MM)
        if not verts or not faces:
            raise ValueError("B-rep tessellation produced no surface triangles")
        mesh = trimesh.Trimesh(
            vertices=np.asarray([(v.x, v.y, v.z) for v in verts], dtype=np.float64),
            faces=np.asarray(faces, dtype=np.int64),
            process=False,
        )
    elif isinstance(geometry, trimesh.Trimesh):
        mesh = geometry
    else:
        distances = scipy.spatial.KDTree(sampled_surface).query(measured_points)[0]
        return np.asarray(distances, dtype=np.float64)

    from .. import triangle_distance
    from ..scan_cleaning import _closest_surface_distances

    triangles = np.asarray(mesh.triangles, dtype=np.float64)
    points = np.asarray(measured_points, dtype=np.float64)
    if not len(triangles):
        raise ValueError("CANDIDATE_SURFACE_EMPTY")
    origin = triangles[0, 0].copy()
    triangles = triangles - origin
    points = points - origin
    if not np.isfinite(triangles).all() or not np.isfinite(points).all():
        raise ValueError("POINT_TRIANGLE_NUMERIC_RANGE")
    raw_distances, complete = _closest_surface_distances(
        points, triangles, point_batch_size=64
    )
    distances = np.asarray(raw_distances, dtype=np.float64)
    for index in np.flatnonzero(~complete):
        best = np.inf
        for face_start in range(0, len(triangles), 4096):
            faces = triangles[face_start : face_start + 4096]
            repeated = np.broadcast_to(points[index], (len(faces), 3))
            values = triangle_distance.point_triangle_distances_safe(repeated, faces)
            best = min(best, float(np.min(values)))
        distances[index] = best
    return distances


def validate_candidate(
    candidate: Candidate,
    evidence_map: EvidenceMap,
    *,
    step_roundtrip_check: bool = False,
    max_free_space_violation_rate: float = 0.02,
    max_acceptable_rms_mm: float = 5.0,
    dimension_constraints: list[dict[str, Any]] | None = None,
) -> ValidationReceipt:
    """Validate geometry contract, measured surface fidelity, free-space conflicts, and topology (F-003..005)."""
    candidate.export_approved = False
    candidate.validation_status = "UNVALIDATED"
    candidate.validation_report_id = None
    reasons: list[str] = []
    obs_pts = evidence_map.get_surface_cloud()
    snapshot = {
        "voxel_size_mm": evidence_map.voxel_size_mm,
        "dimension_constraints": sorted(
            (dict(item) for item in (dimension_constraints or [])),
            key=lambda item: json.dumps(
                item, sort_keys=True, separators=(",", ":"), default=_snapshot_json_default
            ),
        ),
        "observations": [
            {
                "id": obs.id,
                "asset_hash": obs.asset_hash,
                "source_kind": obs.source_kind,
                "sensor_calibration_id": obs.sensor_calibration_id,
                "frame_id": obs.frame_id,
                "transform_revision": obs.transform_revision,
                "samples_sha256": hashlib.sha256(
                    np.ascontiguousarray(obs.samples).tobytes()
                ).hexdigest(),
                "normals_sha256": hashlib.sha256(
                    np.ascontiguousarray(obs.normals).tobytes()
                ).hexdigest()
                if obs.normals is not None
                else None,
                "colors_sha256": hashlib.sha256(
                    np.ascontiguousarray(obs.colors).tobytes()
                ).hexdigest()
                if obs.colors is not None
                else None,
                "covariance_sha256": hashlib.sha256(
                    np.ascontiguousarray(obs.covariance).tobytes()
                ).hexdigest()
                if obs.covariance is not None
                else None,
                "masks": obs.masks,
                "pose_uncertainty": obs.pose_uncertainty,
                "evidence_kind": str(obs.evidence_kind),
                "correlation_group": obs.correlation_group,
                "producer_version": obs.producer_version,
                "config_hash": obs.config_hash,
                "metadata": obs.metadata,
            }
            for obs in sorted(evidence_map.observations.values(), key=lambda item: item.id)
        ],
        "regions": [
            {
                "id": region.id,
                "bounds": region.bounds,
                "observability": region.observability,
                "criticality": region.criticality,
                "flags": sorted(region.flags),
                "evidence_ids": sorted(region.evidence_ids),
            }
            for region in sorted(evidence_map.regions.values(), key=lambda item: item.id)
        ],
    }
    snap_hash = hashlib.sha256(
        json.dumps(
            snapshot,
            sort_keys=True,
            separators=(",", ":"),
            default=_snapshot_json_default,
        ).encode("utf-8")
    ).hexdigest()

    if not candidate.artifact_hash:
        candidate.artifact_hash = compute_geometry_hash(candidate.geometry_ref)
    if not candidate.geometry_hash:
        candidate.geometry_hash = candidate.artifact_hash

    contract_ok, contract_reason = candidate.validate_geometry_contract()
    if not contract_ok:
        reasons.append(f"CONTRACT_INVALID:{contract_reason}")

    cand_pts, interior_pts, vol_mm3, closed_solid = _sample_candidate_surface(candidate)
    if len(cand_pts) == 0 or not np.isfinite(cand_pts).all():
        reasons.append("EMPTY_OR_NONFINITE_CANDIDATE_SURFACE")

    mesh_topology: dict[str, int] = {}
    if isinstance(candidate.geometry_ref, trimesh.Trimesh):
        boundary_count, nonmanifold_count = _mesh_edge_counts(candidate.geometry_ref)
        mesh_topology = {
            "mesh_boundary_edge_count": boundary_count,
            "mesh_nonmanifold_edge_count": nonmanifold_count,
        }
        if nonmanifold_count:
            reasons.append(f"NONMANIFOLD_EDGES ({nonmanifold_count})")

    if dimension_constraints:
        geometry = candidate.geometry_ref
        try:
            bounds = np.asarray(geometry.bounds, dtype=np.float64)
        except (AttributeError, TypeError, ValueError):
            try:
                box = geometry.BoundingBox()
                bounds = np.asarray(
                    [[box.xmin, box.ymin, box.zmin], [box.xmax, box.ymax, box.zmax]],
                    dtype=np.float64,
                )
            except (AttributeError, TypeError, ValueError):
                bounds = np.empty((0, 3))
        extents = np.ptp(bounds, axis=0) if bounds.shape == (2, 3) else None
        for constraint in dimension_constraints:
            try:
                target = str(constraint["target"])
                expected_mm = float(constraint["mm"])
                actual_mm = (
                    float(np.max(extents))
                    if target == "extent_mm" and extents is not None
                    else float(extents[{"extent_x_mm": 0, "extent_y_mm": 1, "extent_z_mm": 2}[target]])
                    if extents is not None
                    else math.nan
                )
            except (KeyError, TypeError, ValueError):
                actual_mm = math.nan
                expected_mm = math.nan
                target = str(constraint.get("target", "unknown"))
            tolerance = max(0.1, abs(expected_mm) * 0.01)
            operator = constraint.get("operator", "==")
            satisfied = {
                "==": abs(actual_mm - expected_mm) <= tolerance,
                "<=": actual_mm <= expected_mm + tolerance,
                ">=": actual_mm >= expected_mm - tolerance,
                "<": actual_mm < expected_mm,
                ">": actual_mm > expected_mm,
            }.get(operator, False)
            if not math.isfinite(actual_mm) or not math.isfinite(expected_mm) or not satisfied:
                reasons.append(
                    f"USER_HARD_CONSTRAINT:{target}:{actual_mm:.3f}mm!={expected_mm:.3f}mm"
                )

    # 1. Source fit metrics (ONLY against measured surface points!)
    if len(obs_pts) > 0 and len(cand_pts) > 0 and np.isfinite(cand_pts).all():
        src_dists = _source_surface_distances(
            candidate, obs_pts.astype(np.float64), cand_pts
        )
        src_rms = float(np.sqrt(np.mean(src_dists**2)))
        src_p95 = float(np.percentile(src_dists, 95))
        src_max = float(np.max(src_dists))

        obs_tree = scipy.spatial.KDTree(obs_pts.astype(np.float64))
        mod_dists, _ = obs_tree.query(cand_pts)
        mod_rms = float(np.sqrt(np.mean(mod_dists**2)))
        regions = list(evidence_map.regions.values())
        evidence_map.residual_distributions.clear()
        assignments = np.full(len(obs_pts), -1, dtype=np.int32)
        for index, region in enumerate(regions):
            lower, upper = np.asarray(region.bounds, dtype=np.float64)
            inside = np.all((obs_pts >= lower) & (obs_pts <= upper), axis=1)
            assignments[(assignments < 0) & inside] = index
        missing = np.flatnonzero(assignments < 0)
        if len(missing) and regions:
            centers = np.asarray(
                [(np.asarray(r.bounds[0]) + np.asarray(r.bounds[1])) / 2 for r in regions]
            )
            assignments[missing] = np.argmin(
                scipy.spatial.distance.cdist(obs_pts[missing], centers), axis=1
            )
        for index, region in enumerate(regions):
            regional = src_dists[assignments == index]
            region.residuals_count = int(len(regional))
            region.residuals_sum_squares = float(np.sum(regional**2))
            evidence_map.residual_distributions[region.id] = regional
            region.residuals_rms_mm = (
                float(np.sqrt(region.residuals_sum_squares / len(regional)))
                if len(regional)
                else float("nan")
            )
    else:
        src_rms = float("inf")
        src_p95 = float("inf")
        src_max = float("inf")
        mod_rms = float("inf")
        reasons.append("INSUFFICIENT_MEASURED_EVIDENCE")
        evidence_map.residual_distributions.clear()
        for region in evidence_map.regions.values():
            region.residuals_count = 0
            region.residuals_sum_squares = 0.0
            region.residuals_rms_mm = float("nan")

    # 2. Free-space conflict evaluation (surface + solid interior -> catches filled through-holes! F-003, T16)
    free_check_pts = cand_pts
    if interior_pts is not None and len(interior_pts) > 0:
        free_check_pts = np.vstack([cand_pts, interior_pts])
    free_viol_rate = (
        float(
            evidence_map.evaluate_free_space_violations(
                free_check_pts.astype(np.float32)
            )
        )
        if len(free_check_pts) > 0
        else 0.0
    )
    if free_viol_rate > max_free_space_violation_rate:
        reasons.append(f"KNOWN_FREE_SPACE_VIOLATION ({free_viol_rate:.3f})")

    if math.isfinite(src_rms) and src_rms > max_acceptable_rms_mm:
        reasons.append(f"SOURCE_FIT_RMS_TOO_HIGH ({src_rms:.3f} mm)")

    # 3. Topology & STEP assessment reusing core result_quality.classify_reconstruction_result
    is_closed_rep = (
        candidate.representation
        in (CandidateRepresentation.BREP_SOLID, CandidateRepresentation.HYBRID_CAD_MESH)
        or closed_solid
    )
    solid_status = (
        "SOLID_WATERTIGHT"
        if (closed_solid and vol_mm3 is not None and vol_mm3 > 0)
        else "OPEN_SURFACE"
    )
    solid_count = 1 if solid_status == "SOLID_WATERTIGHT" else 0
    is_occ_brep = hasattr(candidate.geometry_ref, "wrapped") or hasattr(
        candidate.geometry_ref, "exportStep"
    )
    if is_occ_brep and solid_status == "SOLID_WATERTIGHT":
        step_rt = _verify_step_roundtrip(candidate.geometry_ref)
    elif step_roundtrip_check and solid_status == "SOLID_WATERTIGHT":
        step_rt = _verify_step_roundtrip(candidate.geometry_ref)
    else:
        step_rt = None
    if step_rt is False:
        reasons.append("STEP_ROUNDTRIP_FAILED")

    # If solid declared but not watertight or zero volume, classify conflict
    if candidate.is_solid and solid_status != "SOLID_WATERTIGHT":
        reasons.append("DECLARED_SOLID_NOT_WATERTIGHT")

    # Pass effective STEP verification to result_quality: real OCC B-Rep tested via _verify_step_roundtrip;
    # pure trimesh meshes stay unverified for STEP (`step_rt=None` -> mesh-only REVIEW_REQUIRED, not INVALID_GEOMETRY unless non-manifold)
    rq = classify_reconstruction_result(
        solid_status
        if (is_occ_brep or solid_status != "SOLID_WATERTIGHT")
        else "OPEN_SURFACE",
        step_rt if is_occ_brep else True,
        solid_count=solid_count if is_occ_brep else 0,
        volume_mm3=0.0 if not is_occ_brep or solid_status == "OPEN_SURFACE" else vol_mm3,
    )

    unknown_critical = sum(
        1
        for r in evidence_map.regions.values()
        if (r.observability < 0.35 and r.criticality >= 0.6)
    )

    if any(
        r.startswith(
            (
                "CONTRACT_INVALID",
                "EMPTY_",
                "KNOWN_FREE_SPACE",
                "STEP_ROUNDTRIP_FAILED",
                "DECLARED_SOLID",
                "SOURCE_FIT_RMS",
                "USER_HARD_CONSTRAINT:",
            )
        )
        for r in reasons
    ):
        val_status = "REJECTED"
    elif rq["status"] == "INVALID_GEOMETRY" or evidence_map.conflicts:
        val_status = (
            "REJECTED"
            if (
                free_viol_rate > max_free_space_violation_rate
                or rq["status"] == "INVALID_GEOMETRY"
            )
            else "REVIEW_REQUIRED"
        )
    elif unknown_critical > 0 or not is_closed_rep:
        val_status = "REVIEW_REQUIRED"
    elif is_occ_brep and step_rt is True and rq["validation_status"] == "VALID":
        val_status = "VALIDATED"
    elif (
        not is_occ_brep
        and closed_solid
        and vol_mm3 is not None
        and vol_mm3 > 0
        and candidate.representation
        in (
            CandidateRepresentation.ORGANIC_MESH,
            CandidateRepresentation.IMPLICIT_SURFACE,
            CandidateRepresentation.BREP_SOLID,
        )
    ):
        # Watertight reconstructed mesh validated geometrically against source & known free-space
        val_status = "VALIDATED"
    else:
        val_status = "REVIEW_REQUIRED"

    if "INSUFFICIENT_MEASURED_EVIDENCE" in reasons:
        val_status = "REVIEW_REQUIRED"

    # Collect contributing observations for lineage, calibration, and correlation verification (F-077)
    contributing_obs_ids = set(candidate.evidence_ids)
    if not contributing_obs_ids:
        for r_id in candidate.region_ids:
            reg = evidence_map.regions.get(r_id)
            if reg:
                contributing_obs_ids.update(reg.evidence_ids)
    if not contributing_obs_ids:
        contributing_obs_ids.update(evidence_map.observations.keys())

    lineage: dict[str, int] = {}
    calib_ids: list[str] = []
    corr_groups: set[str] = set()
    lineage_mismatch = False

    for obs_id in sorted(contributing_obs_ids):
        obs = evidence_map.observations.get(obs_id)
        if obs is not None:
            lineage[obs_id] = obs.transform_revision
            if obs.sensor_calibration_id:
                calib_ids.append(obs.sensor_calibration_id)
            corr_groups.add(obs.correlation_group or obs.asset_hash or obs.id)
            if (
                obs_id in candidate.source_lineage
                and candidate.source_lineage[obs_id] != obs.transform_revision
            ):
                lineage_mismatch = True

    if lineage_mismatch:
        reasons.append("LINEAGE_TRANSFORM_REVISION_MISMATCH")
        val_status = "REVIEW_REQUIRED"

    candidate.sensor_calibration_ids = sorted(list(set(calib_ids)))
    candidate.source_lineage = lineage
    candidate.correlation_groups = corr_groups

    export_eligible = bool(
        val_status == "VALIDATED"
        and not lineage_mismatch
        and free_viol_rate <= max_free_space_violation_rate
        and unknown_critical == 0
        and bool(candidate.artifact_hash)
    )

    receipt_id = f"val_{uuid.uuid4().hex[:12]}"
    receipt = ValidationReceipt(
        receipt_id=receipt_id,
        candidate_id=candidate.id,
        candidate_hash=candidate.artifact_hash,
        evidence_snapshot_hash=snap_hash,
        topology_status=solid_status
        if val_status != "REJECTED"
        else "INVALID_GEOMETRY",
        source_fit_rms_mm=src_rms,
        source_fit_p95_mm=src_p95,
        source_fit_max_mm=src_max,
        model_to_source_rms_mm=mod_rms,
        free_space_violation_rate=free_viol_rate,
        unknown_critical_regions=unknown_critical,
        step_roundtrip=step_rt,
        validation_status=val_status,
        export_eligible=export_eligible,
        reasons=reasons or ["OK"],
        details={
            "result_quality": dict(rq),
            **mesh_topology,
            "source_distance_method": (
                f"B_REP_TESSELLATION_{_SOURCE_TESSELLATION_TOLERANCE_MM:g}MM"
                if hasattr(candidate.geometry_ref, "tessellate")
                else "TRIANGLE_SURFACE" if isinstance(candidate.geometry_ref, trimesh.Trimesh)
                else "POINT_CLOUD_NEAREST_NEIGHBOR"
            ),
            "measured_surface_points": int(len(obs_pts)),
            "candidate_sample_points": int(len(cand_pts)),
            "sensor_calibration_ids": candidate.sensor_calibration_ids,
            "source_lineage": candidate.source_lineage,
            "correlation_groups": sorted(list(candidate.correlation_groups)),
        },
    )

    # Update candidate state authoritatively from measured validation receipt
    candidate.validation_report_id = receipt_id
    candidate.validation_status = val_status
    candidate.export_approved = export_eligible
    if val_status == "REJECTED":
        candidate.is_solid = False
    else:
        candidate.is_solid = bool(solid_status == "SOLID_WATERTIGHT")
    candidate.metrics["source_fit_rms_mm"] = src_rms
    candidate.metrics["source_fit_p95_mm"] = src_p95
    candidate.metrics["source_fit_max_mm"] = src_max
    candidate.metrics["model_to_source_rms_mm"] = mod_rms
    candidate.metrics["free_space_violation_rate"] = free_viol_rate
    if vol_mm3 is not None:
        candidate.metrics["volume_mm3"] = vol_mm3
    candidate.metadata["validation_reasons"] = receipt.reasons

    return receipt
