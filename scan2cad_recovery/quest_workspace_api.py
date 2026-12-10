"""VR workspace facade over the existing Scan2CAD preview engine.

The desktop project remains the source of truth. These endpoints expose bounded,
explicitly labelled source/CAD preview geometry, symmetry review settings and
project navigation. Workspace operations do not change source or CAD geometry.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import tempfile
from collections.abc import Callable
from typing import Any

import numpy as np
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query

from .store import Store
from .quest_observations import parse_provisional_ply
from .quest_supplement_asset import SUPPLEMENT_UNITS_REFERENCE

MAX_VR_TRIANGLES = 500000
MAX_VR_POINTS = 500000
VR_PROJECT_BATCH_SIZE = 128


def pack_vr_preview(
    source: dict[str, Any], *, model_type: str, model_id: str
) -> dict[str, Any]:
    """Flatten native Scan2CAD viewer samples for Unity JsonUtility.

    Triangles are the actual observed / tessellated source triangles, never a
    hole-fill. The Unity client renders copies under its *inspection* root;
    capture/registration transforms remain immutable.
    """
    if model_type not in ("SOURCE_SCAN", "CAD_CANDIDATE", "QUEST_OBSERVATION"):
        raise ValueError("VR_MODEL_TYPE_INVALID")
    if source.get("status") != "PREVIEW_ONLY":
        raise ValueError("VR_PREVIEW_NOT_AVAILABLE")
    vertices = source.get("display_vertices") or []
    faces = source.get("display_faces") or []
    points = source.get("display_points") or []
    units = source.get("units")
    if units not in ("mm", "source_units"):
        raise ValueError("VR_PREVIEW_UNITS_INVALID")
    if (
        len(vertices) > 3 * MAX_VR_TRIANGLES
        or len(faces) > MAX_VR_TRIANGLES
        or len(points) > MAX_VR_POINTS
    ):
        raise ValueError("VR_PREVIEW_BUDGET_EXCEEDED")

    def finite_triplets(
        data: Any, *, integers: bool = False
    ) -> list[int | float]:
        if not isinstance(data, list):
            raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
        packed: list[int | float] = []
        for entry in data:
            if not isinstance(entry, list) or len(entry) != 3:
                raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
            if integers and type(entry) is list:
                a, b, c = entry
                if type(a) is not int or a < 0 or type(b) is not int or b < 0 or type(c) is not int or c < 0:
                    raise ValueError("VR_PREVIEW_INDEX_INVALID")
                packed.extend((a, b, c))
                continue
            if (not integers and type(entry) is list and type(entry[0]) is float
                    and type(entry[1]) is float and type(entry[2]) is float):
                a, b, c = entry
                if not (-1e9 <= a <= 1e9 and -1e9 <= b <= 1e9 and -1e9 <= c <= 1e9):
                    raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
                packed.extend((a, b, c))
                continue
            for coord in entry:
                if integers:
                    if type(coord) is not int or coord < 0:
                        raise ValueError("VR_PREVIEW_INDEX_INVALID")
                    packed.append(coord)
                else:
                    if isinstance(coord, bool) or not isinstance(coord, (float, int)):
                        raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
                    value = float(coord)
                    if not math.isfinite(value) or abs(value) > 10**9:
                        raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
                    packed.append(value)
        return packed

    xyz_vertices = finite_triplets(vertices)
    triangle_indices = finite_triplets(faces, integers=True)
    xyz_points = finite_triplets(points)
    bindings = source.get("display_face_bindings")
    display_bindings = []
    if bindings is not None:
        if not isinstance(bindings, list) or len(bindings) != len(faces):
            raise ValueError("VR_PREVIEW_BINDINGS_INVALID")
        for triangle_index, binding in enumerate(bindings):
            if binding is None:
                continue
            if type(binding) is dict:
                feature_id = binding.get("feature_id")
                parameter_key = binding.get("parameter_key")
                surface_type = binding.get("surface_type")
                if (
                    type(feature_id) is str and feature_id
                    and type(parameter_key) is str and parameter_key
                    and type(surface_type) is str and surface_type
                ):
                    display_bindings.append({
                        "triangle_index": triangle_index,
                        "feature_id": feature_id,
                        "parameter_key": parameter_key,
                        "surface_type": surface_type,
                    })
                    continue
            if (
                not isinstance(binding, dict)
                or not all(
                    isinstance(binding.get(key), str) and binding[key]
                    for key in ("feature_id", "parameter_key", "surface_type")
                )
            ):
                raise ValueError("VR_PREVIEW_BINDINGS_INVALID")
            display_bindings.append({
                "triangle_index": triangle_index,
                "feature_id": binding["feature_id"],
                "parameter_key": binding["parameter_key"],
                "surface_type": binding["surface_type"],
            })
    if triangle_indices and not xyz_vertices:
        raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
    if triangle_indices and max(triangle_indices) >= len(vertices):
        raise ValueError("VR_PREVIEW_INDEX_OUT_OF_RANGE")
    if len(triangle_indices) % 3:
        raise ValueError("VR_PREVIEW_INDEX_INVALID")
    if not xyz_points and not xyz_vertices:
        raise ValueError("VR_PREVIEW_EMPTY")

    # CAD candidates may be rendered as actual triangles; scanner output can
    # instead be a pure point cloud. Never synthesize faces around scan holes.
    return {
        "schema": "scan2cad.vr.model.v1",
        "status": "PREVIEW_ONLY",
        "model_type": model_type,
        "model_id": model_id,
        "frame_id": source.get("frame_id", "UNKNOWN"),
        "units": units,
        "vertex_count": len(vertices),
        "triangle_count": len(faces),
        "point_count": len(points),
        "xyz_vertices": xyz_vertices,
        "triangle_indices": triangle_indices,
        "xyz_points": xyz_points,
        "display_face_bindings": display_bindings,
        "source_sha256": source.get("source_sha256"),
        "registration_sha256": source.get("registration_sha256"),
        "metrology_certified": False,
        "geometry_changed": False,
        "inspection_transform_independent": True,
        "warnings": (
            ["QUEST_UNVERIFIED_OBSERVATIONS_REQUIRE_EXPLICIT_REVIEW"]
            if model_type == "QUEST_OBSERVATION"
            else ["NO_PHYSICAL_SCALE_INSPECTION_ONLY"]
            if units != "mm"
            else ["VIEWER_PREVIEW_LOD_NOT_DIMENSIONAL_PROOF"]
        ),
    }


def register_quest_workspace_routes(
    app: FastAPI,
    store: Store,
    auth: Callable[..., Any],
    scan_preview: Callable[..., dict[str, Any]],
    candidate_preview: Callable[..., dict[str, Any]],
) -> None:
    navigator = APIRouter(prefix="/api/v1/quest", dependencies=[Depends(auth)])

    @navigator.get("/projects")
    def vr_projects(
        cursor: str | None = Query(default=None, max_length=128),
    ) -> dict[str, Any]:
        # A bounded project chooser. VR does not need to deserialize every
        # event, workflow payload, original asset or absolute path at startup.
        where = ""
        parameters: tuple[str, ...] = ()
        if cursor is not None:
            created_at, _, project_id = cursor.partition("|")
            if not created_at or not project_id or "|" in project_id:
                raise HTTPException(422, detail={"code": "INVALID_PROJECT_CURSOR"})
            where = "WHERE (p.created_at, p.id) < (?, ?)"
            parameters = (created_at, project_id)
        with store.connect() as c:
            projects = c.execute(
                "SELECT p.id,p.name,p.revision,p.created_at,COALESCE((SELECT CASE "
                "WHEN w.status IN ('PAUSE_REQUESTED','CANCEL_REQUESTED') THEN 'RUNNING' "
                "WHEN w.status='INTERRUPTED' THEN 'PAUSED' "
                "WHEN w.status IN ('QUEUED','RUNNING','PAUSED','FAILED_TERMINAL','COMPLETED') "
                "THEN w.status ELSE '' END "
                "FROM workflows w WHERE w.project_id=p.id AND w.type='SMART_GPU_RECONSTRUCTION' "
                "ORDER BY CASE WHEN w.status IN ('QUEUED','RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED') "
                "THEN 0 ELSE 1 END,w.updated_at DESC,w.rowid DESC LIMIT 1), '') AS reconstruction_status "
                f"FROM projects p {where} ORDER BY p.created_at DESC,p.id DESC LIMIT ?",
                (*parameters, VR_PROJECT_BATCH_SIZE + 1),
            ).fetchall()
        has_more = len(projects) > VR_PROJECT_BATCH_SIZE
        page = projects[:VR_PROJECT_BATCH_SIZE]
        next_cursor = f"{page[-1]['created_at']}|{page[-1]['id']}" if has_more else None
        return {
            "schema": "scan2cad.vr.projects.v1",
            "projects": [
                {
                    "id": r["id"],
                    "name": r["name"][:120],
                    "revision": r["revision"],
                    "reconstruction_status": r["reconstruction_status"],
                }
                for r in page
            ],
            "truncated": has_more,
            "next_cursor": next_cursor,
        }

    router = APIRouter(
        prefix="/api/v1/projects/{pid}/quest/workspace",
        dependencies=[Depends(auth)],
    )

    @router.get("/catalog")
    def workspace_catalog(
        pid: str,
        asset_id: str | None = Query(default=None, pattern=r"^asset-[0-9a-f]{24}$"),
        candidate_id: str | None = Query(default=None, pattern=r"^cad-[0-9a-f]{24}$"),
    ) -> dict[str, Any]:
        """Get project, source assets, CAD candidates and recent workflow state.

        Avoid the full workflows endpoint: it may contain many megabytes of
        private worker payloads not needed in the VR cockpit.
        """
        with store.connect() as c:
            project = store.project(c, pid)
            asset_query = (
                "SELECT a.id,a.original_name,a.kind,a.sha256,"
                "c.asset_id AS calibrated,c.reference_id FROM assets a "
                "LEFT JOIN calibrations c ON c.asset_id=a.id WHERE a.project_id=?"
            )
            asset_rows = c.execute(
                asset_query + " ORDER BY a.created_at,a.id LIMIT 128", (pid,),
            ).fetchall()
            if asset_id is not None and all(row["id"] != asset_id for row in asset_rows):
                asset = c.execute(asset_query + " AND a.id=?", (pid, asset_id)).fetchone()
                if asset is not None:
                    asset_rows = [*asset_rows[:127], asset]

            candidate_query = (
                "SELECT candidate_id,MIN(created_at) AS created_at,"
                "SUM(CASE WHEN kind='model.stl' THEN 1 ELSE 0 END) AS has_stl "
                "FROM artifacts WHERE project_id=? AND candidate_id LIKE 'cad-%'"
            )
            candidate_rows = c.execute(
                candidate_query + " GROUP BY candidate_id ORDER BY created_at DESC,candidate_id DESC LIMIT 128",
                (pid,),
            ).fetchall()
            if candidate_id is not None and all(row["candidate_id"] != candidate_id for row in candidate_rows):
                candidate = c.execute(
                    candidate_query + " AND candidate_id=? GROUP BY candidate_id", (pid, candidate_id),
                ).fetchone()
                if candidate is not None:
                    candidate_rows = [*candidate_rows[:127], candidate]
            proposal_rows = c.execute(
                "SELECT id,asset_id,sha256 FROM proposals "
                "WHERE project_id=? ORDER BY created_at DESC LIMIT 48",
                (pid,),
            ).fetchall()
            review_rows = c.execute(
                "SELECT id,payload FROM workflows WHERE project_id=? "
                "AND type='QUEST_CAPTURE' ORDER BY created_at DESC,rowid DESC LIMIT 48",
                (pid,),
            ).fetchall()
            reviews = []
            seen_sessions = set()
            for review in review_rows:
                try:
                    state = json.loads(review["payload"])
                except (TypeError, ValueError):
                    continue
                observed = state.get("provisional_observations")
                evidence = state.get("adaptive_evidence")
                if evidence:
                    session = evidence["session_id"]
                    if session in seen_sessions:
                        continue
                    seen_sessions.add(session)
                if (
                    isinstance(observed, dict)
                    and observed.get("status") == "REVIEW_ONLY"
                    and isinstance(observed.get("sha256"), str)
                    and isinstance(observed.get("point_count"), int)
                    and observed["point_count"] > 0
                ):
                    reviews.append(
                        {
                            "workflow_id": review["id"],
                            "artifact_id": observed["artifact_id"],
                            "sha256": observed["sha256"],
                            "point_count": observed["point_count"],
                            "accepted": bool(state.get("supplement_asset_id") or state.get("accepted_as_asset_id")),
                            "adaptive_supplement": bool(evidence),
                        }
                    )
            workflow_rows = c.execute(
                "SELECT id,type,status,current_step, "
                "CASE WHEN type='ADAPTIVE_RECONSTRUCTION' THEN 1 "
                "WHEN json_valid(payload) THEN CASE "
                "WHEN json_extract(payload,'$.mode')='ADAPTIVE_RECONSTRUCTION' THEN 1 ELSE 0 END "
                "ELSE 0 END AS adaptive, "
                "CASE WHEN json_valid(payload) THEN CASE "
                "WHEN type='SMART_GPU_RECONSTRUCTION' THEN json_extract(payload,'$.asset_id') "
                "WHEN type='ADAPTIVE_RECONSTRUCTION' OR json_extract(payload,'$.mode')='ADAPTIVE_RECONSTRUCTION' "
                "THEN COALESCE(json_extract(payload,'$.primary_asset_id'), "
                "json_extract(payload,'$.source_asset_id'), json_extract(payload,'$.parameters.asset_id')) "
                "END END AS asset_id, "
                "CASE WHEN type='SMART_GPU_RECONSTRUCTION' AND status='COMPLETED' AND json_valid(payload) "
                "THEN json_extract(payload,'$.result.candidate_id') END AS result_candidate_id "
                "FROM workflows WHERE project_id=? "
                "ORDER BY CASE WHEN type='SMART_GPU_RECONSTRUCTION' "
                "AND status IN ('QUEUED','RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED','PAUSED','INTERRUPTED') "
                "THEN 0 ELSE 1 END,updated_at DESC,rowid DESC LIMIT 24",
                (pid,),
            ).fetchall()
            pending_questions = c.execute(
                "SELECT count(*) FROM questions WHERE project_id=? AND status='PENDING'",
                (pid,),
            ).fetchone()[0]
        return {
            "schema": "scan2cad.vr.catalog.v1",
            "project_id": pid,
            "project_name": project["name"][:128],
            "revision": project["revision"],
            "assets": [
                {
                    "asset_id": x["id"],
                    "label": x["original_name"][:120],
                    "kind": x["kind"],
                    "sha256": x["sha256"],
                    "calibrated": x["calibrated"] is not None,
                    "quest_supplement": x["reference_id"] == SUPPLEMENT_UNITS_REFERENCE,
                }
                for x in asset_rows
            ],
            "candidates": [
                {"candidate_id": x["candidate_id"], "has_preview": bool(x["has_stl"])}
                for x in candidate_rows
            ],
            "proposals": [
                {
                    "proposal_id": x["id"],
                    "asset_id": x["asset_id"],
                    "sha256": x["sha256"],
                }
                for x in proposal_rows
            ],
            "observations": reviews,
            "workflows": [
                {
                    "workflow_id": x["id"],
                    "type": x["type"][:80],
                    "status": x["status"][:80],
                    "step": (x["current_step"] or "")[:80],
                    "adaptive": bool(x["adaptive"]),
                    **(
                        {
                            "asset_id": x["asset_id"],
                            "result_candidate_id": x["result_candidate_id"],
                        }
                        if x["asset_id"] is not None
                        else {}
                    ),
                }
                for x in workflow_rows
            ],
            "pending_questions": pending_questions,
            "geometry_changed": False,
        }

    @router.get("/models/source/{asset_id}")
    def workspace_source(
        pid: str,
        asset_id: str,
        max_points: int = Query(default=50000, ge=100, le=MAX_VR_POINTS),
    ) -> dict[str, Any]:
        if not re.fullmatch(r"asset-[0-9a-f]{24}", asset_id):
            raise HTTPException(422, detail={"code": "INVALID_SCAN_ASSET_ID"})
        try:
            preview = scan_preview(
                pid,
                asset_id,
                max_points=max_points,
                scan_frame=False,
                mesh_faces=150000,
            )
            return pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id=asset_id)
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.get("/models/cad/{candidate_id}")
    def workspace_cad(
        pid: str,
        candidate_id: str,
        max_points: int = Query(default=50000, ge=100, le=MAX_VR_POINTS),
    ) -> dict[str, Any]:
        if not re.fullmatch(r"cad-[0-9a-f]{24}", candidate_id):
            raise HTTPException(422, detail={"code": "INVALID_CAD_CANDIDATE_ID"})
        try:
            preview = candidate_preview(pid, candidate_id, max_points=max_points)
            return pack_vr_preview(
                preview, model_type="CAD_CANDIDATE", model_id=candidate_id
            )
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.post("/models/{model_kind}/{model_id}/symmetry")
    def workspace_symmetry(
        pid: str,
        model_kind: str,
        model_id: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from .quest_symmetry import symmetry_candidates

        body = body or {}
        pattern = {"source": r"asset-[0-9a-f]{24}", "cad": r"cad-[0-9a-f]{24}"}.get(model_kind)
        if pattern is None or not re.fullmatch(pattern, model_id):
            raise HTTPException(422, detail={"code": "INVALID_SYMMETRY_MODEL"})
        edited = body.get("axis")
        if (edited is not None and not isinstance(edited, dict)) or (body.get("save") is True and not edited):
            raise HTTPException(422, detail={"code": "QUEST_SYMMETRY_AXIS_INVALID"})
        axis_id = edited.get("id", "manual") if edited is not None else None
        if edited is not None and (not isinstance(axis_id, str) or not re.fullmatch(r"manual|suggested-[0-7]", axis_id)):
            raise HTTPException(422, detail={"code": "QUEST_SYMMETRY_AXIS_INVALID"})
        try:
            source = (
                scan_preview(pid, model_id, max_points=12000, scan_frame=False)
                if model_kind == "source" else candidate_preview(pid, model_id, max_points=12000)
            )
            points = source.get("display_points") or source.get("display_vertices") or []
            if len(points) < 12 or len(points) > 12000:
                raise ValueError("QUEST_SYMMETRY_GEOMETRY_REQUIRED")
            model_frame = [source.get(key) for key in ("source_sha256", "registration_sha256", "scale_mm_per_source_unit", "units", "frame_id")]
            axes = symmetry_candidates(np.asarray(points, dtype=np.float64), edited)
            if edited is not None:
                axes[0]["id"] = axis_id
                if body.get("save") is True:
                    config = store.path(pid, f"config/quest-symmetry-{model_id}-{axis_id}.json")
                    config.parent.mkdir(parents=True, exist_ok=True)
                    record = json.dumps({"model_frame": model_frame, "axis": axes[0]}, allow_nan=False)
                    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=config.parent, delete=False) as staged:
                        name = Path(staged.name)
                        staged.write(record)
                    try:
                        os.replace(name, config)
                    finally:
                        name.unlink(missing_ok=True)
            else:
                by_id = {f"suggested-{i}": {**axis, "id": f"suggested-{i}"} for i, axis in enumerate(axes)}
                for key in ("manual", *(f"suggested-{i}" for i in range(8))):
                    config = store.path(pid, f"config/quest-symmetry-{model_id}-{key}.json")
                    try:
                        if config.stat().st_size <= 4096:
                            saved = json.loads(config.read_text(encoding="utf-8"))
                            if saved["model_frame"] == model_frame:
                                by_id[key] = {**saved["axis"], "id": key}
                    except (KeyError, OSError, ValueError, TypeError):
                        pass
                axes = list(by_id.values())
            return {"model_id": model_id, "axes": axes, "geometry_changed": False}
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.get("/models/quest/{workflow_id}")
    def workspace_quest_observations(
        pid: str,
        workflow_id: str,
        max_points: int = Query(default=50000, ge=100, le=MAX_VR_POINTS),
    ) -> dict[str, Any]:
        """Render a separate, provenance-checked unverified point observation.

        No automatic fusion, promotion, real-world size certification or CAD
        operation is permitted by the read-only preview endpoint.
        """
        if not re.fullmatch(r"workflow-[0-9a-f]{24}", workflow_id):
            raise HTTPException(422, detail={"code": "INVALID_QUEST_WORKFLOW_ID"})
        with store.connect() as c:
            workflow = store.row(c, "workflows", workflow_id, pid)
            if workflow["type"] != "QUEST_CAPTURE":
                raise HTTPException(404, detail={"code": "QUEST_CAPTURE_NOT_FOUND"})
            payload = json.loads(workflow["payload"])
            observed = payload.get("provisional_observations")
            if (
                not isinstance(observed, dict)
                or observed.get("status") != "REVIEW_ONLY"
            ):
                raise HTTPException(
                    404, detail={"code": "QUEST_OBSERVATIONS_NOT_FOUND"}
                )
            artifact = store.row(c, "artifacts", observed["artifact_id"], pid)
            if (
                artifact["sha256"] != observed["sha256"]
                or artifact["kind"] != "QUEST_REVIEW_ONLY_OBSERVATIONS"
            ):
                raise HTTPException(409, detail={"code": "QUEST_OBSERVATIONS_CHANGED"})
            raw = store.read_checked(pid, artifact["relative_path"], artifact["sha256"])
        try:
            cloud = parse_provisional_ply(raw)
        except ValueError as exc:
            raise HTTPException(409, detail={"code": str(exc)}) from exc
        if len(cloud) != observed["point_count"]:
            raise HTTPException(
                409, detail={"code": "QUEST_OBSERVATION_COUNT_MISMATCH"}
            )
        step = max(1, math.ceil(len(cloud) / max_points))
        samples = cloud[::step][:max_points].tolist()
        base_count = 0
        evidence = payload.get("adaptive_evidence")
        if evidence:
            kept = max(1, max_points // 3)
            samples = samples[::max(1, math.ceil(len(samples) / kept))][:kept]
            source = scan_preview(pid, payload["scan_asset_id"], max_points=max(100, max_points - len(samples)), scan_frame=True)
            if (
                source.get("source_sha256") != payload["scan_sha256"]
                or source.get("scale_mm_per_source_unit") != evidence["source_scale"]
            ):
                raise HTTPException(409, detail={"code": "QUEST_SUPPLEMENT_SOURCE_CHANGED"})
            base = source.get("display_points", [])[:max_points - len(samples)]
            base_count = len(base)
            samples = base + samples
        result = pack_vr_preview(
            {
                "status": "PREVIEW_ONLY",
                "frame_id": "QUEST_OBJECT_LOCAL_REVIEW_ONLY",
                "units": "mm",
                "display_points": samples,
                "source_sha256": artifact["sha256"],
            },
            model_type="QUEST_OBSERVATION",
            model_id=workflow_id,
        )
        result["accepted"] = bool(payload.get("supplement_asset_id") or payload.get("accepted_as_asset_id"))
        result["supplement_base_points"] = base_count
        coverage = evidence.get("coverage_overlay") if evidence else None
        if coverage:
            result["coverage_overlay"] = {
                **coverage,
                # Persisted live hints are Unity object-local. The workspace
                # model uses the same right-handed coordinates as the source.
                **{
                    key: [value if index % 3 != 2 else -value for index, value in enumerate(coverage[key])]
                    for key in ("single_view_xyz_mm", "open_edge_xyz_mm")
                },
            }
        result["original_scan_preserved"] = True
        return result

    @router.post("/auto-snap")
    def workspace_auto_snap(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        """Align reference model to observed physical stereo points via ICP Auto-Snap."""
        if not isinstance(body, dict):
            raise HTTPException(422, detail={"code": "INVALID_REQUEST_BODY"})
        raw_pts = body.get("observed_points_mm")
        if not isinstance(raw_pts, list) or len(raw_pts) < 12:
            raise HTTPException(422, detail={"code": "INSUFFICIENT_OBSERVED_POINTS"})

        if isinstance(raw_pts[0], (int, float)):
            if len(raw_pts) % 3 != 0:
                raise HTTPException(422, detail={"code": "MALFORMED_OBSERVED_POINTS"})
            obs = np.asarray(raw_pts, dtype=np.float64).reshape(-1, 3)
        else:
            obs = np.asarray(raw_pts, dtype=np.float64)
            if obs.ndim != 2 or obs.shape[1] != 3:
                raise HTTPException(422, detail={"code": "MALFORMED_OBSERVED_POINTS"})

        candidate_id = body.get("candidate_id")
        asset_id = body.get("asset_id")

        ref_points: list[float] | list[list[float]] | np.ndarray = []
        if candidate_id:
            if not re.fullmatch(r"cad-[0-9a-f]{24}", candidate_id):
                raise HTTPException(422, detail={"code": "INVALID_CAD_CANDIDATE_ID"})
            try:
                prev = candidate_preview(pid, candidate_id, max_points=2500)
                ref_points = (
                    prev.get("display_vertices") or prev.get("display_points") or []
                )
            except ValueError as exc:
                raise HTTPException(422, detail={"code": str(exc)}) from exc
        elif asset_id:
            if not re.fullmatch(r"asset-[0-9a-f]{24}", asset_id):
                raise HTTPException(422, detail={"code": "INVALID_SCAN_ASSET_ID"})
            try:
                prev = scan_preview(pid, asset_id, max_points=2500, scan_frame=False)
                ref_points = (
                    prev.get("display_vertices") or prev.get("display_points") or []
                )
            except ValueError as exc:
                raise HTTPException(422, detail={"code": str(exc)}) from exc
        else:
            raise HTTPException(422, detail={"code": "TARGET_MODEL_REQUIRED"})

        from .quest_calibration import (
            compute_rigid_auto_snap,
            compute_tolerance_heatmap,
        )

        snap = compute_rigid_auto_snap(obs, ref_points)
        heatmap = compute_tolerance_heatmap(obs, ref_points)

        return {
            "schema": "scan2cad.quest.auto_snap.v1",
            "project_id": pid,
            "auto_snap": snap,
            "status": snap["status"],
            "transform_matrix": snap["transform_matrix"],
            "residual_rms_mm": snap["residual_rms_mm"],
            "inlier_ratio": snap["inlier_ratio"],
            "point_count": snap["point_count"],
            "tolerance_heatmap": heatmap,
            "geometry_changed": False,
        }

    @router.get("/calibration/optical")
    def workspace_get_optical_calibration(pid: str) -> dict[str, Any]:
        from .quest_calibration import OpticalCalibration

        cfg_path = store.root / "project_files" / pid / "config" / "quest_optical.json"
        if cfg_path.is_file():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                return OpticalCalibration.from_dict(data).to_dict()
            except Exception:
                pass
        return OpticalCalibration().to_dict()

    @router.post("/calibration/optical")
    def workspace_set_optical_calibration(
        pid: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .quest_calibration import OpticalCalibration

        if not isinstance(body, dict):
            raise HTTPException(422, detail={"code": "INVALID_CALIBRATION_PAYLOAD"})
        calib = OpticalCalibration.from_dict(body)
        calib.calibrated = True
        cfg_dir = store.root / "project_files" / pid / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = cfg_dir / "quest_optical.json"
        cfg_path.write_text(json.dumps(calib.to_dict(), indent=2), encoding="utf-8")
        return calib.to_dict()

    @router.get("/calibration/environment")
    def workspace_get_environment_filter(pid: str) -> dict[str, Any]:
        from .quest_calibration import EnvironmentFilter

        cfg_path = (
            store.root / "project_files" / pid / "config" / "quest_environment.json"
        )
        if cfg_path.is_file():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                return EnvironmentFilter.from_dict(data).to_dict()
            except Exception:
                pass
        return EnvironmentFilter().to_dict()

    @router.post("/calibration/environment")
    def workspace_set_environment_filter(
        pid: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .quest_calibration import EnvironmentFilter

        if not isinstance(body, dict):
            raise HTTPException(422, detail={"code": "INVALID_ENVIRONMENT_PAYLOAD"})
        env = EnvironmentFilter.from_dict(body)
        cfg_dir = store.root / "project_files" / pid / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = cfg_dir / "quest_environment.json"
        cfg_path.write_text(json.dumps(env.to_dict(), indent=2), encoding="utf-8")
        return env.to_dict()

    @router.post("/calibration/jig")
    def workspace_solve_jig_calibration(
        pid: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .metrology_jig_calibration import (
            calibrate_from_jig_touchpoints,
            JigCalibrationError,
        )

        if not isinstance(body, dict):
            raise HTTPException(422, detail={"code": "INVALID_CALIBRATION_PAYLOAD"})
        touch_points = body.get("touch_points")
        if not isinstance(touch_points, list) or len(touch_points) not in (3, 4):
            raise HTTPException(
                422,
                detail={
                    "code": "INVALID_TOUCH_POINTS",
                    "message": "Expected 3 or 4 touch points",
                },
            )
        seat_keys = body.get("seat_keys")
        max_rmse = float(body.get("max_allowed_rmse_mm", 1.50))
        try:
            result = calibrate_from_jig_touchpoints(
                touch_points=touch_points,
                seat_keys=seat_keys,
                max_allowed_rmse_mm=max_rmse,
            )
        except (JigCalibrationError, ValueError) as exc:
            raise HTTPException(
                422, detail={"code": "CALIBRATION_FAILED", "message": str(exc)}
            ) from exc

        if result.get("is_calibrated"):
            cfg_dir = Path(store.root) / "project_files" / pid / "config"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = cfg_dir / "quest_jig_calibration.json"
            cfg_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

        return result

    app.include_router(navigator)
    app.include_router(router)
