"""Read-only VR workspace facade over the *existing* Scan2CAD preview engine.

The desktop project remains the source of truth. These endpoints expose bounded,
explicitly labelled source/CAD preview geometry and project navigation to Unity;
they do not perform reconstruction, alter data or certify measurements.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from .store import Store

MAX_VR_TRIANGLES = 10000
MAX_VR_POINTS = 5000


def pack_vr_preview(source: dict, *, model_type: str, model_id: str) -> dict:
    """Flatten native Scan2CAD viewer samples for Unity JsonUtility.

    Triangles are the actual observed / tessellated source triangles, never a
    hole-fill. The Unity client renders copies under its *inspection* root;
    capture/registration transforms remain immutable.
    """
    if model_type not in ("SOURCE_SCAN", "CAD_CANDIDATE"):
        raise ValueError("VR_MODEL_TYPE_INVALID")
    if source.get("status") != "PREVIEW_ONLY":
        raise ValueError("VR_PREVIEW_NOT_AVAILABLE")
    vertices = source.get("display_vertices") or []
    faces = source.get("display_faces") or []
    points = source.get("display_points") or []
    units = source.get("units")
    if units not in ("mm", "source_units"):
        raise ValueError("VR_PREVIEW_UNITS_INVALID")
    if (len(vertices) > 3 * MAX_VR_TRIANGLES or len(faces) > MAX_VR_TRIANGLES
            or len(points) > MAX_VR_POINTS):
        raise ValueError("VR_PREVIEW_BUDGET_EXCEEDED")

    def finite_triplets(data: Any, *, integers: bool = False) -> list:
        if not isinstance(data, list):
            raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
        packed = []
        for entry in data:
            if not isinstance(entry, list) or len(entry) != 3:
                raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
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
    if triangle_indices and not xyz_vertices:
        raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
    if any(i >= len(vertices) for i in triangle_indices):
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
        "source_sha256": source.get("source_sha256"),
        "registration_sha256": source.get("registration_sha256"),
        "metrology_certified": False,
        "geometry_changed": False,
        "inspection_transform_independent": True,
        "warnings": (["NO_PHYSICAL_SCALE_INSPECTION_ONLY"]
                     if units != "mm" else ["VIEWER_PREVIEW_LOD_NOT_DIMENSIONAL_PROOF"]),
    }


def register_quest_workspace_routes(
    app, store: Store, auth: Callable,
    scan_preview: Callable, candidate_preview: Callable,
) -> None:
    navigator = APIRouter(prefix="/api/v1/quest", dependencies=[Depends(auth)])

    @navigator.get("/projects")
    def vr_projects() -> dict:
        # A bounded project chooser. VR does not need to deserialize every
        # event, workflow payload, original asset or absolute path at startup.
        with store.connect() as c:
            projects = c.execute(
                "SELECT id,name,revision FROM projects "
                "ORDER BY created_at DESC,id DESC LIMIT 129"
            ).fetchall()
        return {
            "schema": "scan2cad.vr.projects.v1",
            "projects": [
                {"id": r["id"], "name": r["name"][:120],
                 "revision": r["revision"]} for r in projects
            ],
            "truncated": len(projects) == 128,
        }

    router = APIRouter(
        prefix="/api/v1/projects/{pid}/quest/workspace",
        dependencies=[Depends(auth)],
    )

    @router.get("/catalog")
    def workspace_catalog(pid: str) -> dict:
        """Get project, source assets, CAD candidates and recent workflow state.

        Avoid the full workflows endpoint: it may contain many megabytes of
        private worker payloads not needed in the VR cockpit.
        """
        with store.connect() as c:
            project = store.project(c, pid)
            asset_rows = c.execute(
                "SELECT a.id,a.original_name,a.kind,a.sha256,"
                "c.asset_id AS calibrated FROM assets a "
                "LEFT JOIN calibrations c ON c.asset_id=a.id "
                "WHERE a.project_id=? ORDER BY a.created_at,a.id LIMIT 128",
                (pid,),
            ).fetchall()
            candidate_rows = c.execute(
                "SELECT candidate_id,MIN(created_at) AS created_at,"
                "SUM(CASE WHEN kind='model.stl' THEN 1 ELSE 0 END) AS has_stl "
                "FROM artifacts WHERE project_id=? AND candidate_id LIKE 'cad-%' "
                "GROUP BY candidate_id ORDER BY created_at DESC LIMIT 128", (pid,),
            ).fetchall()
            proposal_rows = c.execute(
                "SELECT id,asset_id,sha256 FROM proposals "
                "WHERE project_id=? ORDER BY created_at DESC LIMIT 48", (pid,),
            ).fetchall()
            workflow_rows = c.execute(
                "SELECT id,type,status,current_step,updated_at FROM workflows "
                "WHERE project_id=? ORDER BY updated_at DESC LIMIT 24", (pid,),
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
                } for x in asset_rows
            ],
            "candidates": [
                {"candidate_id": x["candidate_id"],
                 "has_preview": bool(x["has_stl"])}
                for x in candidate_rows
            ],
            "proposals": [
                {"proposal_id": x["id"], "asset_id": x["asset_id"],
                 "sha256": x["sha256"]}
                for x in proposal_rows
            ],
            "workflows": [
                {"workflow_id": x["id"], "type": x["type"][:80],
                 "status": x["status"][:80],
                 "step": (x["current_step"] or "")[:80]}
                for x in workflow_rows
            ],
            "pending_questions": pending_questions,
            "geometry_changed": False,
        }

    @router.get("/models/source/{asset_id}")
    def workspace_source(
        pid: str, asset_id: str,
        max_points: int = Query(default=3500, ge=100, le=MAX_VR_POINTS),
    ) -> dict:
        if not re.fullmatch(r"asset-[0-9a-f]{24}", asset_id):
            raise HTTPException(422, detail={"code": "INVALID_SCAN_ASSET_ID"})
        try:
            preview = scan_preview(pid, asset_id, max_points=max_points, scan_frame=False)
            return pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id=asset_id)
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.get("/models/cad/{candidate_id}")
    def workspace_cad(
        pid: str, candidate_id: str,
        max_points: int = Query(default=3500, ge=100, le=MAX_VR_POINTS),
    ) -> dict:
        if not re.fullmatch(r"cad-[0-9a-f]{24}", candidate_id):
            raise HTTPException(422, detail={"code": "INVALID_CAD_CANDIDATE_ID"})
        try:
            preview = candidate_preview(pid, candidate_id, max_points=max_points)
            return pack_vr_preview(preview, model_type="CAD_CANDIDATE", model_id=candidate_id)
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    app.include_router(navigator)
    app.include_router(router)
