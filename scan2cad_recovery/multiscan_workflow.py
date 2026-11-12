"""Persistent, conservative workflow for aligning independent scans."""
from __future__ import annotations

import json
import math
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


def _multiscan_preview(rows: list[dict], transforms: list[list[list[float]]]) -> dict:
    if len(rows) != len(transforms) or not rows:
        raise Corrupt("MULTISCAN_TRANSFORM_SOURCE_MISMATCH")
    preview_clouds = []
    for row, matrix_doc in zip(rows, transforms):
        matrix = np.asarray(matrix_doc, dtype=float)
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise Corrupt("MULTISCAN_TRANSFORM_INVALID")
        cloud = row["points"] @ matrix[:3, :3].T + matrix[:3, 3]
        take = min(len(cloud), max(1, 5000 // len(rows)))
        indices = np.linspace(0, len(cloud)-1, take, dtype=np.int64)
        preview_clouds.append(cloud[indices])
    points = np.concatenate(preview_clouds, axis=0)
    bounds_min, bounds_max = points.min(axis=0), points.max(axis=0)
    return {"status": "PREVIEW_ONLY", "display_points": points.tolist(),
            "display_point_count": int(len(points)),
            "total_sampled_surface_points": int(sum(len(row["points"]) for row in rows)),
            "bounds": {"min": bounds_min.tolist(), "max": bounds_max.tolist(),
                       "center": ((bounds_max+bounds_min)/2).tolist(),
                       "extents": (bounds_max-bounds_min).tolist()},
            "units": "mm" if all(row["scale"] is not None for row in rows) else "source_units"}


def _equivalent_tessellated_surface(
    left_vertices: np.ndarray,
    left_faces: np.ndarray,
    right_vertices: np.ndarray,
    right_faces: np.ndarray,
    tolerance: float,
) -> bool:
    """Prove a conservative same-surface case before choosing one tessellation."""
    from scipy.spatial import cKDTree

    if not len(left_faces) or not len(right_faces):
        return False
    left_min, left_max = left_vertices.min(axis=0), left_vertices.max(axis=0)
    right_min, right_max = right_vertices.min(axis=0), right_vertices.max(axis=0)
    if max(float(np.max(np.abs(left_min - right_min))),
           float(np.max(np.abs(left_max - right_max)))) > tolerance:
        return False

    def face_data(vertices, faces):
        triangles = vertices[faces]
        normals = np.cross(triangles[:, 1] - triangles[:, 0],
                           triangles[:, 2] - triangles[:, 0])
        lengths = np.linalg.norm(normals, axis=1)
        if np.any(lengths <= np.finfo(np.float64).eps):
            return None, None
        normals /= lengths[:, None]
        dominant = np.argmax(np.abs(normals), axis=1)
        signs = normals[np.arange(len(normals)), dominant] < 0
        normals[signs] *= -1.0
        signature = np.unique(np.round(normals, decimals=7), axis=0)
        areas = lengths * 0.5
        return signature, areas

    left_normals, left_areas = face_data(left_vertices, left_faces)
    right_normals, right_areas = face_data(right_vertices, right_faces)
    if left_normals is None or right_normals is None:
        return False
    if left_normals.shape != right_normals.shape or not np.array_equal(left_normals, right_normals):
        return False
    area_left, area_right = float(left_areas.sum()), float(right_areas.sum())
    area_tolerance = max(tolerance * tolerance * 16.0,
                         max(area_left, area_right) * 1e-10)
    if abs(area_left - area_right) > area_tolerance:
        return False

    sparse_vertices, dense_vertices = (
        (left_vertices, right_vertices)
        if len(left_vertices) <= len(right_vertices)
        else (right_vertices, left_vertices)
    )
    distances = cKDTree(dense_vertices).query(sparse_vertices, k=1)[0]
    return bool(np.all(distances <= tolerance))


def _merge_observed_meshes(rows: list[dict], transforms: list[str]) -> bytes:
    """Combine observed triangles; collapse only proven duplicate tessellations."""
    import trimesh
    from scipy.spatial import cKDTree

    vertices = []
    faces = []
    sources = []
    for source_index, (row, matrix_doc) in enumerate(zip(rows, transforms)):
        mesh = row["surface_mesh"]
        matrix = np.asarray(matrix_doc, dtype=float)
        transformed = mesh["vertices"] @ matrix[:3, :3].T + matrix[:3, 3]
        vertices.append(transformed)
        faces.append(np.asarray(mesh["faces"], dtype=np.int64))
        sources.append(np.full(len(transformed), source_index, dtype=np.int16))

    all_points = np.concatenate(vertices)
    diagonal = float(np.linalg.norm(np.ptp(all_points, axis=0)))
    # Registration uses float32 scan samples. This tolerance only joins
    # vertices separated by float representation noise at this model scale.
    tolerance = max(diagonal * 1e-7,
                    float(np.max(np.abs(all_points))) * np.finfo(np.float32).eps * 2)

    # A coarse and a refined copy of the same closed surface can have different
    # triangle indices. Welding their shared vertices alone leaves nested faces
    # and a misleading zero-volume result. Drop the coarser copy only when its
    # bounds, area, planar-normal signature, and all vertices prove equivalence.
    ranked = sorted(range(len(vertices)),
                    key=lambda index: (-len(faces[index]), -len(vertices[index]), index))
    kept = []
    for candidate in ranked:
        if any(_equivalent_tessellated_surface(
                vertices[candidate], rows[candidate]["surface_mesh"]["faces"],
                vertices[existing], rows[existing]["surface_mesh"]["faces"], tolerance)
               for existing in kept):
            continue
        kept.append(candidate)
    vertices = [vertices[index] for index in kept]
    faces = [faces[index] for index in kept]
    sources = [sources[index] for index in kept]
    points = np.concatenate(vertices)
    source_ids = np.concatenate(sources)
    all_faces = []
    offset = 0
    for source_vertices, source_faces in zip(vertices, faces):
        all_faces.append(source_faces + offset)
        offset += len(source_vertices)
    all_faces = np.concatenate(all_faces)
    pairs = cKDTree(points).query_pairs(tolerance, output_type="ndarray")
    if len(pairs) > MAX_MULTISCAN_FACES:
        raise ValueError("MULTISCAN_SURFACE_WELD_AMBIGUOUS")
    parent = np.arange(len(points), dtype=np.int64)
    component_sources = np.left_shift(np.int16(1), source_ids.astype(np.int16))
    component_radius = np.zeros(len(points), dtype=np.float64)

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
            # Keep each weld within one vertex per source and within the
            # original pair tolerance; pairwise chains must not widen it.
            if component_sources[left_root] & component_sources[right_root]:
                continue
            root_distance = float(np.linalg.norm(points[left_root] - points[right_root]))
            if (root_distance + component_radius[left_root] + component_radius[right_root]
                    > tolerance):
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
    merged_faces = inverse[all_faces]
    nondegenerate = ((merged_faces[:, 0] != merged_faces[:, 1]) &
                     (merged_faces[:, 1] != merged_faces[:, 2]) &
                     (merged_faces[:, 0] != merged_faces[:, 2]))
    merged_faces = merged_faces[nondegenerate]
    # Sort only a copy for unoriented duplicate keys. Sorting actual triangle
    # indices destroys winding and can turn a closed surface into zero volume.
    _, unique_face_indices = np.unique(
        np.sort(merged_faces, axis=1), axis=0, return_index=True
    )
    merged_faces = merged_faces[np.sort(unique_face_indices)]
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
            scale = float(cal["scale"]) if cal else None
            if scale is not None and math.isfinite(scale) and scale > 0:
                points = np.asarray(points, dtype=np.float64) * scale
                if surface_mesh is not None:
                    surface_mesh = {
                        **surface_mesh,
                        "vertices": np.asarray(surface_mesh["vertices"], dtype=np.float64) * scale,
                    }
            rows.append({"asset_id": asset_id, "sha256": asset["sha256"], "original_name": asset["original_name"],
                         "points": points, "surface_mesh": surface_mesh,
                         "scale": scale, "byte_count": len(raw)})
    if any(row["scale"] is not None and (not math.isfinite(row["scale"]) or row["scale"] <= 0)
           for row in rows):
        return rows, {"status": "NEEDS_REVIEW", "reason": "INVALID_CALIBRATION", "candidate_created": False}
    known = [row["scale"] for row in rows if row["scale"] is not None]
    if known and len(known) != len(rows):
        return rows, {"status": "NEEDS_REVIEW", "reason": "CALIBRATION_MISSING", "candidate_created": False}
    if known and max(known) / min(known) > 1.005:
        return rows, {"status": "NEEDS_REVIEW", "reason": "SCALE_CONFLICT", "candidate_created": False}
    return rows, None


def _rigid_matrix(value) -> np.ndarray | None:
    try:
        matrix = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
        return None
    rotation = matrix[:3, :3]
    if (not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5, rtol=0)
            or not np.isclose(np.linalg.det(rotation), 1.0, atol=1e-5, rtol=0)
            or not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=1e-8, rtol=0)):
        return None
    return matrix


def _save_input_required(store, project_id: str, expected_revision: int, rows: list[dict],
                         transforms: list[np.ndarray], pairwise: list[dict], reason: str,
                         unresolved_asset_ids: list[str]) -> dict:
    matrix_docs = [matrix.tolist() for matrix in transforms]
    preview = _multiscan_preview(rows, matrix_docs)
    surface = _surface_summary(rows)
    sources = [{key: row[key] for key in ("asset_id", "sha256", "original_name")} for row in rows]
    confidence_values = [item["confidence"] for item in pairwise
                         if isinstance(item.get("confidence"), (int, float))]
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
        "sources": sources, "transforms": matrix_docs, "pairwise": pairwise,
        "source_asset_ids": [row["asset_id"] for row in rows],
        "confidence_estimate": confidence,
        "confidence_label": "Automatické zarovnání je nejisté; náhled není potvrzený.",
        "unknown_regions": "Zakryté a nenaskenované plochy zůstávají neznámé.",
        "surface_mesh": surface, "candidate_created": False,
        "alignment_state": "NEEDS_USER_INPUT", "needs_user_input": True,
        "unresolved_asset_ids": list(dict.fromkeys(unresolved_asset_ids)),
        "next_question": question, "reason": reason,
    }
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        c.execute("INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  (workflow_id, project_id, "MULTISCAN_REGISTRATION", "REVIEW_REQUIRED", "MULTISCAN_REVIEW",
                   json.dumps(payload, sort_keys=True, allow_nan=False), utc(), utc()))
        revision = store.bump(c, project_id, project["revision"])
        store.event(c, project_id, "MULTISCAN_ALIGNMENT_REQUIRES_INPUT", {
            "workflow_id": workflow_id, "asset_ids": [row["asset_id"] for row in rows],
            "reason": reason, "revision": revision,
        })
    return {
        "status": "REVIEW_REQUIRED", "project_id": project_id, "workflow_id": workflow_id,
        "revision": revision, "sources": sources, "pairwise": pairwise,
        "confidence_estimate": confidence, "confidence_label": payload["confidence_label"],
        "unknown_regions": payload["unknown_regions"], "surface_mesh": surface,
        "candidate_created": False, "alignment_state": payload["alignment_state"],
        "needs_user_input": True, "unresolved_asset_ids": payload["unresolved_asset_ids"],
        "source_asset_ids": payload["source_asset_ids"],
        "next_question": question, "reason": reason, "preview": preview,
    }


def propose_multiscan(store, project_id: str, expected_revision: int, asset_ids: list[str]) -> dict:
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "project_id": project_id}
    matrices = [np.eye(4)]
    pairwise = []
    unresolved_asset_ids = []
    diagonal = max(float(np.linalg.norm(np.ptp(row["points"], axis=0))) for row in rows)
    for moving_index, row in enumerate(rows[1:], start=1):
        candidates = []
        suggestions = []
        failures = []
        for reference_index in range(moving_index):
            reference = rows[reference_index]
            result = propose_pairwise_alignment(reference["points"], row["points"])
            detail = {"reference_asset_id": reference["asset_id"], "moving_asset_id": row["asset_id"],
                      **{k: v for k, v in result.items() if k != "matrix"}}
            if reference["scale"] is not None and result.get("rms_source_units_estimate") is not None:
                detail["rms_mm_estimate"] = result["rms_source_units_estimate"]
            pairwise.append(detail)
            suggested = _rigid_matrix(result.get("matrix"))
            if suggested is not None:
                composed = matrices[reference_index] @ suggested
                if result.get("status") == "ALIGNED":
                    candidates.append((composed, result))
                else:
                    suggestions.append((composed, result))
                    failures.append(result.get("reason", "ALIGNMENT_UNCERTAIN"))
            else:
                failures.append(result.get("reason", "ALIGNMENT_UNCERTAIN"))
        if not candidates:
            reason = next((item for item in ("SCALE_CONFLICT", "AMBIGUOUS_ALIGNMENT", "LOW_CONFIDENCE") if item in failures),
                          failures[-1] if failures else "LOW_OVERLAP")
            matrices.append(max(suggestions, key=lambda item: item[1].get("confidence", 0.0))[0]
                            if suggestions else np.eye(4))
            unresolved_asset_ids.extend(item["asset_id"] for item in rows[moving_index:])
            return _save_input_required(store, project_id, expected_revision, rows, matrices,
                                        pairwise, reason, unresolved_asset_ids)
        reference_pose, best_result = candidates[0]
        if any(not _poses_agree(reference_pose, candidate, diagonal) for candidate, _ in candidates[1:]):
            matrices.append(max(candidates, key=lambda item: item[1].get("confidence", 0.0))[0])
            unresolved_asset_ids.extend(item["asset_id"] for item in rows[moving_index:])
            return _save_input_required(store, project_id, expected_revision, rows, matrices,
                                        pairwise, "AMBIGUOUS_ALIGNMENT", unresolved_asset_ids)
        matrices.append(max(candidates, key=lambda item: item[1].get("confidence", 0.0))[0])
    preview = _multiscan_preview(rows, [matrix.tolist() for matrix in matrices])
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
            "preview": preview,
            "next_action": "Review the alignment preview, then explicitly confirm a new merged point-cloud source."}


def multiscan_status(store, project_id: str, workflow_id: str) -> dict:
    with store.connect() as c:
        row = store.row(c, "workflows", workflow_id, project_id)
        revision = store.project(c, project_id)["revision"]
    payload = json.loads(row["payload"])
    return {"project_id": project_id, "workflow_id": workflow_id, "status": row["status"],
            "revision": revision,
            **payload}


def _rotation_matrix(rotation_deg: list[float], translation_delta: list[float]) -> np.ndarray:
    if (not isinstance(rotation_deg, (list, tuple)) or len(rotation_deg) != 3
            or not isinstance(translation_delta, (list, tuple)) or len(translation_delta) != 3
            or any(type(value) not in (int, float) or not np.isfinite(value)
                   for value in (*rotation_deg, *translation_delta))):
        raise ValueError("MULTISCAN_ADJUSTMENT_INVALID")
    if any(abs(value) > 360 for value in rotation_deg) or any(abs(value) > 100_000 for value in translation_delta):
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


def multiscan_adjust(store, project_id: str, workflow_id: str, expected_revision: int,
                     asset_id: str, rotation_delta_deg: list[float],
                     translation_delta: list[float]) -> dict:
    """Apply a user-specified rigid correction to one source in a pending alignment."""
    delta_rotation = _rotation_matrix(rotation_delta_deg, translation_delta)
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        workflow = store.row(c, "workflows", workflow_id, project_id)
        if workflow["type"] != "MULTISCAN_REGISTRATION" or workflow["status"] != "REVIEW_REQUIRED":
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
    transforms = [_rigid_matrix(item) for item in payload.get("transforms", [])]
    if len(transforms) != len(rows) or any(item is None for item in transforms):
        raise Corrupt("MULTISCAN_TRANSFORM_SOURCE_MISMATCH")
    index = source_ids.index(asset_id)
    current = transforms[index]
    pivot_source = np.mean(rows[index]["points"], axis=0)
    pivot_target = current[:3, :3] @ pivot_source + current[:3, 3]
    delta_rotation[:3, 3] += pivot_target - delta_rotation[:3, :3] @ pivot_target
    transforms[index] = delta_rotation @ current
    unresolved = [item for item in payload.get("unresolved_asset_ids", []) if item != asset_id]
    payload.update({
        "transforms": [item.tolist() for item in transforms],
        "unresolved_asset_ids": unresolved,
        "alignment_state": "NEEDS_USER_INPUT" if unresolved else "USER_ADJUSTED",
        "needs_user_input": bool(unresolved),
        "next_question": payload.get("next_question") if unresolved else None,
        "confidence_label": "Uživatelsky upravené zarovnání; automatická jistota zůstává nejistá.",
    })
    history = payload.setdefault("adjustment_history", [])
    history.append({"asset_id": asset_id, "rotation_delta_deg": list(rotation_delta_deg),
                    "translation_delta": list(translation_delta)})
    payload["adjustment_history"] = history[-32:]
    preview = _multiscan_preview(rows, payload["transforms"])
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        current_workflow = store.row(c, "workflows", workflow_id, project_id)
        if current_workflow["status"] != "REVIEW_REQUIRED":
            raise Conflict("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
        c.execute("UPDATE workflows SET payload=?,updated_at=? WHERE id=?",
                  (json.dumps(payload, sort_keys=True, allow_nan=False), utc(), workflow_id))
        revision = store.bump(c, project_id, project["revision"])
        store.event(c, project_id, "MULTISCAN_ALIGNMENT_ADJUSTED", {
            "workflow_id": workflow_id, "asset_id": asset_id,
            "needs_user_input": bool(unresolved), "revision": revision,
        })
    return {"status": "REVIEW_REQUIRED", "project_id": project_id, "workflow_id": workflow_id,
            "revision": revision, "alignment_state": payload["alignment_state"],
            "needs_user_input": bool(unresolved), "unresolved_asset_ids": unresolved,
            "next_question": payload["next_question"], "confidence_estimate": payload.get("confidence_estimate"),
            "confidence_label": payload["confidence_label"], "candidate_created": False,
            "source_asset_ids": source_ids, "preview": preview}


def multiscan_preview(store, project_id: str, workflow_id: str) -> dict:
    with store.connect() as c:
        row = store.row(c, "workflows", workflow_id, project_id)
        revision = store.project(c, project_id)["revision"]
    if row["type"] != "MULTISCAN_REGISTRATION" or row["status"] != "REVIEW_REQUIRED":
        raise ValueError("MULTISCAN_WORKFLOW_NOT_REVIEWABLE")
    payload = json.loads(row["payload"])
    sources = payload.get("sources", [])
    asset_ids = [source.get("asset_id") for source in sources]
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "workflow_id": workflow_id, "revision": revision}
    if any(row["sha256"] != source.get("sha256") for row, source in zip(rows, sources)):
        raise Corrupt("MULTISCAN_SOURCE_CHANGED")
    return {"status": row["status"], "workflow_id": workflow_id, "revision": revision,
            "preview": _multiscan_preview(rows, payload.get("transforms", []))}


def _balanced_multiscan_points(
    rows: list[dict],
    transforms: list,
    *,
    max_points: int = 480_000,
    prefer_gpu: bool = True,
) -> tuple[np.ndarray, dict]:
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
        if source_points.ndim != 2 or source_points.shape[1] != 3 or not np.isfinite(source_points).all():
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
            allocation = min(input_counts[index] - quotas[index], share)
            quotas[index] += allocation
            remaining -= allocation
            if quotas[index] < input_counts[index]:
                next_active.append(index)
        active = next_active

    sampled = []
    voxel_sizes = []
    backends = []
    for source_index, (cloud, quota) in enumerate(zip(clouds, quotas)):
        if len(cloud) <= quota:
            sampled.append(cloud)
            voxel_sizes.append(0.0)
            backends.append("none")
            continue

        diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))
        voxel_size = max(2.0 * diagonal / math.sqrt(max(quota, 1)),
                         diagonal * 1e-9, np.finfo(np.float64).eps)
        minimum_voxel = max(diagonal * 1e-9,
                            float(np.max(np.abs(cloud))) * np.finfo(np.float64).eps * 4,
                            np.finfo(np.float64).eps)

        def voxel_average(size):
            if prefer_gpu and len(cloud) >= 100_000:
                try:
                    import torch
                    if torch.cuda.is_available():
                        from .gpu_pointcloud import GPUPointCloud
                        origin = (cloud.min(axis=0) + cloud.max(axis=0)) * 0.5
                        gpu_cloud = GPUPointCloud(
                            (cloud - origin).astype(np.float32), device=torch.device("cuda")
                        ).voxel_downsample(size)
                        return gpu_cloud.cpu_points().astype(np.float64) + origin, "cuda"
                except Exception:
                    # Device, driver, or allocation failure uses the deterministic CPU path.
                    pass
            voxel_coordinates = np.floor(cloud / size).astype(np.int64)
            _, inverse = np.unique(voxel_coordinates, axis=0, return_inverse=True)
            counts = np.bincount(inverse)
            reduced_points = np.zeros((len(counts), 3), dtype=np.float64)
            np.add.at(reduced_points, inverse, cloud)
            reduced_points /= counts[:, None]
            return reduced_points, "cpu"

        reduced, backend = voxel_average(voxel_size)
        while len(reduced) < quota and voxel_size > minimum_voxel:
            voxel_size = max(voxel_size * 0.5, minimum_voxel)
            reduced, backend = voxel_average(voxel_size)
        if len(reduced) > quota:
            # Randomized, source-seeded selection removes point-order bias while
            # keeping reproducible outputs for the same scan set.
            rng = np.random.default_rng(0x5C2CAD + source_index)
            selected = np.sort(rng.choice(len(reduced), size=quota, replace=False))
            reduced = reduced[selected]
        sampled.append(reduced)
        voxel_sizes.append(float(voxel_size))
        backends.append(backend)

    result = np.concatenate(sampled, axis=0)
    if result.ndim != 2 or result.shape[1] != 3 or not np.isfinite(result).all():
        raise Corrupt("MULTISCAN_SAMPLED_POINTS_INVALID")
    used_backends = set(backends) - {"none"}
    backend = next(iter(used_backends)) if len(used_backends) == 1 else (
        "mixed" if used_backends else "none"
    )
    return result, {
        "algorithm": "PER_SCAN_BALANCED_VOXEL_SAMPLE",
        "backend": backend,
        "input_point_counts": input_counts,
        "sampled_point_counts": [len(cloud) for cloud in sampled],
        "voxel_sizes": voxel_sizes,
    }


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
        if payload.get("unresolved_asset_ids"):
            raise Conflict("MULTISCAN_NEEDS_USER_INPUT")
    asset_ids = [source["asset_id"] for source in payload["sources"]]
    rows, blocked = _assets(store, project_id, asset_ids)
    if blocked:
        return {**blocked, "workflow_id": workflow_id}
    if any(row["sha256"] != source["sha256"] for row, source in zip(rows, payload["sources"])):
        raise Corrupt("MULTISCAN_SOURCE_CHANGED")
    points, point_sampling = _balanced_multiscan_points(rows, payload["transforms"])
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
            scale = 1.0 if all(row["scale"] is not None for row in rows) else None
            if scale is not None:
                c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                          (asset_id, project_id, scale, "MULTISCAN_SHARED_CONFIRMED_SCALE", utc()))
            payload.update({"status": "CONFIRMED", "derived_asset_id": asset_id, "derived_sha256": digest,
                            "merged_point_count": int(len(points)), "candidate_created": False,
                            "source_unchanged": True, "surface_mesh": surface,
                            "point_sampling": point_sampling})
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
            "asset": {"asset_id": asset_id, "original_name": "Sloučený náhled skenů.ply",
                      "sha256": digest, "kind": "ply", "source_kind": "SCAN",
                      "calibrated": scale is not None},
            "source_asset_ids": asset_ids, "candidate_created": False, "revision": revision,
            "source_unchanged": True,
            "unknown_regions": payload["unknown_regions"],
            "surface_mesh": surface,
            "point_sampling": point_sampling,
            "next_action": "Use this new point cloud in the existing reconstruction flow; confirm scale if it is not calibrated."}
