"""Persistent, conservative workflow for aligning independent scans."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np

from .importers import load_scan, write_binary_ply
from .multiscan_registration import propose_pairwise_alignment
from .store import Conflict, Corrupt, ident, utc


MAX_MULTISCAN_ASSETS = 8
MAX_MULTISCAN_FACES = 2_000_000


def _load_surface_mesh(path: Path, kind: str):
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
    if (vertices.ndim != 2 or vertices.shape[1] != 3 or faces.ndim != 2 or faces.shape[1] != 3
            or not np.isfinite(vertices).all() or faces.min() < 0 or faces.max() >= len(vertices)):
        raise ValueError("MULTISCAN_SURFACE_INVALID")
    return {"vertices": vertices, "faces": faces}


def _surface_summary(rows: list[dict]) -> dict:
    face_counts = [len(row["surface_mesh"]["faces"]) if row["surface_mesh"] is not None else 0 for row in rows]
    with_surface = sum(count > 0 for count in face_counts)
    if with_surface == len(rows):
        status = "READY"
    elif with_surface == 0:
        status = "POINTS_ONLY"
    else:
        status = "MIXED_INPUTS"
    return {"status": status, "source_mesh_count": with_surface,
            "source_scan_count": len(rows), "source_face_count": int(sum(face_counts))}


def _merge_observed_meshes(rows: list[dict], transforms: list[str]) -> bytes:
    """Combine observed triangles and weld only near-identical cross-view vertices."""
    import trimesh
    from scipy.spatial import cKDTree

    vertices = []
    faces = []
    sources = []
    offset = 0
    for source_index, (row, matrix_doc) in enumerate(zip(rows, transforms)):
        mesh = row["surface_mesh"]
        matrix = np.asarray(matrix_doc, dtype=float)
        transformed = mesh["vertices"] @ matrix[:3, :3].T + matrix[:3, 3]
        vertices.append(transformed)
        faces.append(mesh["faces"] + offset)
        sources.append(np.full(len(transformed), source_index, dtype=np.int16))
        offset += len(transformed)

    points = np.concatenate(vertices)
    source_ids = np.concatenate(sources)
    all_faces = np.concatenate(faces)
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    # Registration uses float32 scan samples. This tolerance only joins
    # vertices separated by float representation noise at this model scale.
    tolerance = max(diagonal * 1e-7, float(np.max(np.abs(points))) * np.finfo(np.float32).eps * 2)
    pairs = cKDTree(points).query_pairs(tolerance, output_type="ndarray")
    if len(pairs) > MAX_MULTISCAN_FACES:
        raise ValueError("MULTISCAN_SURFACE_WELD_AMBIGUOUS")
    parent = np.arange(len(points), dtype=np.int64)

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = int(parent[index])
        return index

    for left, right in pairs:
        left = int(left); right = int(right)
        if source_ids[left] == source_ids[right]:
            continue
        left_root = find(left); right_root = find(right)
        if left_root != right_root:
            parent[right_root] = left_root
    roots = np.asarray([find(i) for i in range(len(points))], dtype=np.int64)
    unique_roots, inverse = np.unique(roots, return_inverse=True)
    merged_vertices = np.zeros((len(unique_roots), 3), dtype=np.float64)
    counts = np.bincount(inverse)
    np.add.at(merged_vertices, inverse, points)
    merged_vertices /= counts[:, None]
    merged_faces = inverse[all_faces]
    nondegenerate = ((merged_faces[:, 0] != merged_faces[:, 1]) &
                     (merged_faces[:, 1] != merged_faces[:, 2]) &
                     (merged_faces[:, 0] != merged_faces[:, 2]))
    merged_faces = merged_faces[nondegenerate]
    merged_faces = np.unique(np.sort(merged_faces, axis=1), axis=0)
    combined = trimesh.Trimesh(vertices=merged_vertices, faces=merged_faces, process=False)
    return trimesh.exchange.ply.export_ply(combined, encoding="binary_little_endian")


def _poses_agree(left: np.ndarray, right: np.ndarray, diagonal: float) -> bool:
    relative = left[:3, :3] @ right[:3, :3].T
    angle = np.degrees(np.arccos(np.clip((np.trace(relative) - 1.0) / 2.0, -1.0, 1.0)))
    translation = np.linalg.norm(left[:3, 3] - right[:3, 3])
    return float(angle) <= 3.0 and float(translation) <= max(diagonal * .01, 1e-4)


def _assets(store, project_id: str, asset_ids: list[str]):
    if not 2 <= len(asset_ids) <= MAX_MULTISCAN_ASSETS or len(set(asset_ids)) != len(asset_ids):
        raise ValueError("MULTISCAN_REQUIRES_2_TO_8_UNIQUE_SCANS")
    with store.connect() as c:
        rows = []
        for asset_id in asset_ids:
            asset = store.row(c, "assets", asset_id, project_id)
            if asset["kind"] not in ("ply", "obj", "stl"):
                raise ValueError("UNSUPPORTED_SCAN_TYPE")
            raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
            with tempfile.TemporaryDirectory(prefix="scan2cad-verified-source-") as tmp:
                path = Path(tmp) / ("source." + asset["kind"])
                path.write_bytes(raw)
                points = load_scan(path, asset["kind"])
                surface_mesh = _load_surface_mesh(path, asset["kind"])
            cal = c.execute("SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?", (asset_id, project_id)).fetchone()
            rows.append({"asset_id": asset_id, "sha256": asset["sha256"], "original_name": asset["original_name"],
                         "points": points, "surface_mesh": surface_mesh,
                         "scale": float(cal["scale"]) if cal else None, "byte_count": len(raw)})
    known = [row["scale"] for row in rows if row["scale"] is not None]
    if known and len(known) != len(rows):
        return rows, {"status": "NEEDS_REVIEW", "reason": "CALIBRATION_MISSING", "candidate_created": False}
    if known and max(known) / min(known) > 1.005:
        return rows, {"status": "NEEDS_REVIEW", "reason": "SCALE_CONFLICT", "candidate_created": False}
    return rows, None


def propose_multiscan(store, project_id: str, expected_revision: int, asset_ids: list[str]) -> dict:
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "project_id": project_id}
    matrices = [np.eye(4)]
    pairwise = []
    diagonal = max(float(np.linalg.norm(np.ptp(row["points"], axis=0))) for row in rows)
    for moving_index, row in enumerate(rows[1:], start=1):
        candidates = []
        failures = []
        for reference_index in range(moving_index):
            reference = rows[reference_index]
            result = propose_pairwise_alignment(reference["points"], row["points"])
            detail = {"reference_asset_id": reference["asset_id"], "moving_asset_id": row["asset_id"],
                      **{k: v for k, v in result.items() if k != "matrix"}}
            if reference["scale"] is not None and result.get("rms_source_units_estimate") is not None:
                detail["rms_mm_estimate"] = result["rms_source_units_estimate"] * reference["scale"]
            pairwise.append(detail)
            if result.get("status") == "ALIGNED" and result.get("matrix") is not None:
                composed = matrices[reference_index] @ np.asarray(result["matrix"], dtype=float)
                candidates.append((composed, result))
            else:
                failures.append(result.get("reason", "ALIGNMENT_UNCERTAIN"))
        if not candidates:
            reason = next((item for item in ("SCALE_CONFLICT", "AMBIGUOUS_ALIGNMENT", "LOW_CONFIDENCE") if item in failures),
                          failures[-1] if failures else "LOW_OVERLAP")
            return {"status": "NEEDS_REVIEW", "reason": reason, "project_id": project_id,
                    "pairwise": pairwise, "candidate_created": False,
                    "unknown_regions": "Zakryté a nenaskenované plochy zůstávají neznámé."}
        reference_pose, best_result = candidates[0]
        if any(not _poses_agree(reference_pose, candidate, diagonal) for candidate, _ in candidates[1:]):
            return {"status": "NEEDS_REVIEW", "reason": "AMBIGUOUS_ALIGNMENT", "project_id": project_id,
                    "pairwise": pairwise, "candidate_created": False,
                    "unknown_regions": "Různé překryvy navrhují odlišné polohy; je potřeba kontrola."}
        matrices.append(max(candidates, key=lambda item: item[1].get("confidence", 0.0))[0])
    preview_clouds = []
    for row, matrix in zip(rows, matrices):
        cloud = row["points"] @ matrix[:3, :3].T + matrix[:3, 3]
        take = min(len(cloud), max(1, 5000 // len(rows)))
        indices = np.linspace(0, len(cloud)-1, take, dtype=np.int64)
        preview_clouds.append(cloud[indices])
    preview_points = np.concatenate(preview_clouds, axis=0)
    preview_scale = rows[0]["scale"] or 1.0
    preview_points *= preview_scale
    surface = _surface_summary(rows)
    workflow_id = ident("workflow")
    sources = [{k: row[k] for k in ("asset_id", "sha256", "original_name")} for row in rows]
    matrix_docs = [matrix.tolist() for matrix in matrices]
    mean_confidence = float(np.mean([item["confidence"] for item in pairwise]))
    payload = {"sources": sources, "transforms": matrix_docs, "pairwise": pairwise,
               "confidence_estimate": mean_confidence,
               "confidence_label": "Orientační odhad registrace, nikoli měření.",
               "unknown_regions": "Zakryté nebo nenaskenované plochy zůstávají neznámé.",
               "surface_mesh": surface,
               "candidate_created": False}
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        c.execute("INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  (workflow_id, project_id, "MULTISCAN_REGISTRATION", "REVIEW_REQUIRED", "MULTISCAN_REVIEW",
                   json.dumps(payload, sort_keys=True, allow_nan=False), utc(), utc()))
        revision = store.bump(c, project_id, project["revision"])
        store.event(c, project_id, "MULTISCAN_ALIGNMENT_PROPOSED", {"workflow_id": workflow_id,
                    "asset_ids": asset_ids, "revision": revision})
    return {"status": "REVIEW_REQUIRED", "project_id": project_id, "workflow_id": workflow_id,
            "revision": revision, "sources": sources, "pairwise": pairwise,
            "confidence_estimate": mean_confidence, "confidence_label": payload["confidence_label"],
            "unknown_regions": payload["unknown_regions"], "surface_mesh": surface, "candidate_created": False,
            "preview": {"status": "PREVIEW_ONLY", "display_points": preview_points.tolist(),
                        "display_point_count": int(len(preview_points)),
                        "total_sampled_surface_points": int(sum(len(row["points"]) for row in rows)),
                        "bounds": {"min": preview_points.min(axis=0).tolist(),
                                   "max": preview_points.max(axis=0).tolist(),
                                   "center": ((preview_points.max(axis=0)+preview_points.min(axis=0))/2).tolist(),
                                   "extents": (preview_points.max(axis=0)-preview_points.min(axis=0)).tolist()},
                        "units": "mm" if rows[0]["scale"] is not None else "source_units"},
            "next_action": "Review the alignment preview, then explicitly confirm a new merged point-cloud source."}


def multiscan_status(store, project_id: str, workflow_id: str) -> dict:
    with store.connect() as c:
        row = store.row(c, "workflows", workflow_id, project_id)
        revision = store.project(c, project_id)["revision"]
    payload = json.loads(row["payload"])
    return {"project_id": project_id, "workflow_id": workflow_id, "status": row["status"],
            "revision": revision,
            **payload}


def confirm_multiscan(store, project_id: str, workflow_id: str, expected_revision: int,
                      confirmed: bool) -> dict:
    if not confirmed:
        return {"status": "CANCELLED", "candidate_created": False}
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        workflow = store.row(c, "workflows", workflow_id, project_id)
        if workflow["type"] != "MULTISCAN_REGISTRATION" or workflow["status"] != "REVIEW_REQUIRED":
            raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
        payload = json.loads(workflow["payload"])
    asset_ids = [source["asset_id"] for source in payload["sources"]]
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "workflow_id": workflow_id}
    if any(row["sha256"] != source["sha256"] for row, source in zip(rows, payload["sources"])):
        raise Corrupt("MULTISCAN_SOURCE_CHANGED")
    merged = []
    for row, matrix_doc in zip(rows, payload["transforms"]):
        points = row["points"]
        matrix = np.asarray(matrix_doc, dtype=float)
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise Corrupt("MULTISCAN_TRANSFORM_INVALID")
        merged.append(points @ matrix[:3, :3].T + matrix[:3, 3])
    points = np.concatenate(merged, axis=0)
    if len(points) > 480_000:
        points = points[np.linspace(0, len(points)-1, 480_000, dtype=np.int64)]
    asset_id = ident("asset")
    relative = f"raw/{asset_id}.ply"
    with tempfile.TemporaryDirectory(prefix="scan2cad-multiscan-") as tmp:
        staged = Path(tmp) / "merged.ply"
        surface = _surface_summary(rows)
        if surface["status"] == "READY":
            staged.write_bytes(_merge_observed_meshes(rows, payload["transforms"]))
        else:
            write_binary_ply(staged, np.asarray(points, dtype=np.float32),
                             comments=["Scan2CAD merged observed points; unknown surfaces not filled."])
        digest = store.publish(project_id, relative, staged)
    try:
        with store.transaction() as c:
            project = store.check(c, project_id, expected_revision)
            c.execute("INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                      (asset_id, project_id, "ply", relative, digest, "Sloučený náhled skenů.ply", utc()))
            scale = rows[0]["scale"]
            if scale is not None:
                c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                          (asset_id, project_id, scale, "MULTISCAN_SHARED_CONFIRMED_SCALE", utc()))
            payload.update({"status": "CONFIRMED", "derived_asset_id": asset_id, "derived_sha256": digest,
                            "merged_point_count": int(len(points)), "candidate_created": False,
                            "source_unchanged": True, "surface_mesh": surface})
            c.execute("UPDATE workflows SET status='CONFIRMED',current_step='MERGED_SCAN_READY',payload=?,updated_at=? WHERE id=?",
                      (json.dumps(payload, sort_keys=True, allow_nan=False), utc(), workflow_id))
            revision = store.bump(c, project_id, project["revision"])
            store.event(c, project_id, "MULTISCAN_POINT_CLOUD_CREATED", {"workflow_id": workflow_id,
                        "asset_id": asset_id, "source_asset_ids": asset_ids, "revision": revision})
    except BaseException:
        store.path(project_id, relative).unlink(missing_ok=True)
        raise
    return {"status": "CONFIRMED", "project_id": project_id, "workflow_id": workflow_id,
            "derived_asset_id": asset_id, "derived_sha256": digest, "merged_point_count": int(len(points)),
            "source_asset_ids": asset_ids, "candidate_created": False, "revision": revision,
            "unknown_regions": payload["unknown_regions"],
            "surface_mesh": surface,
            "next_action": "Use this new point cloud in the existing reconstruction flow; confirm scale if it is not calibrated."}
