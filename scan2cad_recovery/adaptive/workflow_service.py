"""Unified store-backed adaptive workflow orchestrator for HTTP, MCP, and CLI (F-011, F-023, F-067, F-069, F-080)."""

from __future__ import annotations

import json
import hashlib
import logging
import math
import re
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from ..importers import load_scan
from ..reconstruction_checkpoints import ReconstructionCheckpointStore
from ..scale_metadata import reference_is_estimated
from ..store import Conflict, Corrupt, Store, ident, sha, utc
from ..tessellated_step import export_tessellated_step
from .contracts import (
    Candidate,
    CandidateRepresentation,
    ClarificationRequest,
    TargetProfile,
    compute_geometry_hash,
    sha256_of_array,
)
logger = logging.getLogger(__name__)


class _AdaptiveStopRequested(Exception):
    pass


def _adaptive_pipeline_identity() -> str:
    from ..runtime_identity import _build_metadata

    metadata = _build_metadata()
    bundled = metadata.get("adaptive_pipeline_sha256")
    if isinstance(bundled, str) and re.fullmatch(r"[0-9a-fA-F]{64}", bundled):
        core_hash = metadata.get("geometry_core_sha256")
        core_hash = core_hash.lower() if isinstance(core_hash, str) and re.fullmatch(r"[0-9a-fA-F]{64}", core_hash) else "unavailable"
        return hashlib.sha256(f"{bundled.lower()}:{core_hash}".encode("ascii")).hexdigest()
    if getattr(sys, "frozen", False):
        raise RuntimeError("ADAPTIVE_PIPELINE_IDENTITY_UNAVAILABLE")
    root = Path(__file__).parent.parent
    records = [
        f"{path.relative_to(root).as_posix()}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        for path in sorted(root.rglob("*.py"))
    ]
    geometry_core = root / "scan2cad_geometry_core.dll"
    core_hash = hashlib.sha256(geometry_core.read_bytes()).hexdigest() if geometry_core.is_file() else "unavailable"
    records.append(f"geometry_core_sha256:{core_hash}")
    return hashlib.sha256("\n".join(records).encode("utf-8")).hexdigest()

_SCAN_ASSET_KINDS = ("ply", "stl", "obj", "quest_stereo", "mesh")
_WORKFLOW_LOCK = threading.RLock()


def _can_reuse_published_candidate(
    payload: dict[str, Any], input_fingerprint: str, geometry_hash: str
) -> bool:
    return (
        payload.get("latest_candidate_input_fingerprint") == input_fingerprint
        and payload.get("latest_candidate_geometry_hash") == geometry_hash
    )


def record_mcp_access(
    store: Store,
    tool_name: str,
    project_id: str | None = None,
    scope: str = "structured_metadata",
    details: dict[str, Any] | None = None,
) -> None:
    """Persist local-only MCP access audit log entry per §0.2."""
    entry = {
        "timestamp": utc(),
        "tool": tool_name,
        "project_id": project_id,
        "scope": scope,
        "details": details or {},
    }
    audit_path = store.root / "mcp_access_audit.jsonl"
    try:
        with _WORKFLOW_LOCK:
            with audit_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
        if project_id:
            with store.transaction() as c:
                row = c.execute(
                    "SELECT 1 FROM projects WHERE id=?", (project_id,)
                ).fetchone()
                if row:
                    store.event(c, project_id, "MCP_ACCESS", entry)
    except Exception as exc:
        logger.debug("MCP access audit write skipped (%s)", exc)


def _job_checkpoint_dir(store: Store, pid: str, wid: str) -> Path:
    base = store.root / "adaptive-jobs" / pid / wid
    for d in (store.root / "adaptive-jobs", store.root / "adaptive-jobs" / pid, base):
        if d.is_symlink():
            raise Corrupt("ADAPTIVE_JOB_PATH_UNSAFE")
        d.mkdir(parents=True, exist_ok=True)
    if not base.resolve().is_relative_to(store.root):
        raise Corrupt("ADAPTIVE_JOB_PATH_UNSAFE")
    return base


def _load_project_reference_photos(
    store: Store, c: Any, pid: str
) -> list[dict[str, Any]]:
    import cv2

    photos: list[dict[str, Any]] = []
    rows = c.execute(
        "SELECT * FROM reference_photos WHERE project_id=? ORDER BY created_at ASC, id ASC",
        (pid,),
    ).fetchall()
    for row in rows:
        raw = store.read_checked(pid, row["relative_path"], row["sha256"])
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        item: dict[str, Any] = {
            "photo_id": row["id"],
            "image_bytes": raw,
            "sha256": row["sha256"],
            "width": int(row["width"]),
            "height": int(row["height"]),
        }
        if img is not None:
            item["image_bgr"] = img
        ann = c.execute(
            "SELECT document FROM photo_annotations WHERE project_id=? AND photo_id=? ORDER BY revision DESC LIMIT 1",
            (pid, row["id"]),
        ).fetchone()
        if ann and ann["document"]:
            try:
                doc = json.loads(ann["document"])
                if isinstance(doc, dict):
                    for k in (
                        "k_matrix",
                        "r_mat",
                        "t_vec",
                        "dist_coeffs",
                        "camera_pose",
                        "calibration_id",
                    ):
                        if k in doc:
                            item[k] = doc[k]
            except Exception:
                pass
        try:
            from ..photo_pose_review import active_photo_pose_confirmation

            revision = int(store.project(c, pid)["revision"])
            confirmation = active_photo_pose_confirmation(
                store, pid, str(row["id"]), expected_revision=revision
            )
            if confirmation.get("status") == "PHOTO_POSE_CONFIRMED":
                pose = confirmation["pose"]
                camera_pose = {
                    "r_mat": pose["rotation_world_to_camera"],
                    "t_vec": pose["translation_world_to_camera_mm"],
                    "k_matrix": pose["intrinsics_pixels"],
                    "units": "mm",
                }
                item.update(camera_pose=camera_pose, **camera_pose)
        except (Conflict, KeyError, ValueError):
            pass
        photos.append(item)
    return photos


def _load_existing_seed_candidates(
    store: Store, c: Any, pid: str, source_asset_id: str
) -> list[Candidate]:
    """Reuse existing validated STL/CAD candidates from the project as competition seeds (F-069)."""
    import trimesh

    rows = c.execute(
        "SELECT DISTINCT candidate_id FROM artifacts WHERE project_id=? AND candidate_id LIKE 'cad-%' ORDER BY created_at DESC LIMIT 4",
        (pid,),
    ).fetchall()
    seeds: list[Candidate] = []
    for row in rows:
        cid = row["candidate_id"]
        arts = c.execute(
            "SELECT kind, relative_path, sha256 FROM artifacts WHERE project_id=? AND candidate_id=?",
            (pid, cid),
        ).fetchall()
        by_kind = {a["kind"]: a for a in arts}
        stl_art = by_kind.get("model.stl")
        if stl_art is None:
            continue
        try:
            stl_bytes = store.read_checked(
                pid, stl_art["relative_path"], stl_art["sha256"]
            )
            mesh = trimesh.load(
                __import__("io").BytesIO(stl_bytes),
                file_type="stl",
                force="mesh",
                process=True,
            )
            if (
                not isinstance(mesh, trimesh.Trimesh)
                or len(mesh.vertices) == 0
                or len(mesh.faces) == 0
            ):
                continue
            orig_geom_hash: str | None = None
            orig_confidence = 0.80
            orig_metrics: dict[str, Any] = {}
            orig_is_solid: bool | None = None
            seed_geometry: Any = mesh
            parametric_ir: dict[str, Any] | None = None
            cad_json_art = by_kind.get("model.cad.json")
            if cad_json_art is not None:
                try:
                    cad_doc = json.loads(
                        store.read_checked(
                            pid, cad_json_art["relative_path"], cad_json_art["sha256"]
                        ).decode("utf-8")
                    )
                    if isinstance(cad_doc, dict):
                        if all(key in cad_doc for key in ("schema_version", "units", "frame_id", "family", "parameters", "features", "result_feature_id")):
                            parametric_ir = {
                                key: cad_doc[key]
                                for key in ("schema_version", "units", "frame_id", "family", "parameters", "features", "result_feature_id")
                            }
                        if (
                            isinstance(cad_doc.get("geometry_hash"), str)
                            and cad_doc["geometry_hash"]
                        ):
                            orig_geom_hash = str(cad_doc["geometry_hash"])
                        if isinstance(cad_doc.get("metrics"), dict):
                            orig_metrics = dict(cad_doc["metrics"])
                        if isinstance(cad_doc.get("is_solid"), bool):
                            orig_is_solid = bool(cad_doc["is_solid"])
                        if isinstance(
                            cad_doc.get("confidence"), (int, float)
                        ) and math.isfinite(float(cad_doc["confidence"])):
                            orig_confidence = float(cad_doc["confidence"])
                except Exception:
                    pass
            if parametric_ir is not None:
                try:
                    from ..cad_compiler import CadCompiler

                    seed_geometry = CadCompiler(parametric_ir).compile_geometry().val()
                    is_valid = getattr(seed_geometry, "isValid", None)
                    solids = getattr(seed_geometry, "Solids", None)
                    if (
                        not callable(is_valid)
                        or not callable(solids)
                        or not is_valid()
                        or not solids()
                    ):
                        parametric_ir = None
                        seed_geometry = mesh
                except Exception:
                    parametric_ir = None
                    seed_geometry = mesh
            if seed_geometry is mesh and (step_art := by_kind.get("model.step")) is not None:
                try:
                    import cadquery as cq

                    with tempfile.TemporaryDirectory(prefix="scan2cad-seed-") as temp_dir:
                        step_path = Path(temp_dir) / "model.step"
                        step_path.write_bytes(
                            store.read_checked(pid, step_art["relative_path"], step_art["sha256"])
                        )
                        shape = cq.importers.importStep(str(step_path)).val()
                    is_valid = getattr(shape, "isValid", None)
                    solids = getattr(shape, "Solids", None)
                    if (
                        callable(is_valid)
                        and callable(solids)
                        and is_valid()
                        and solids()
                    ):
                        seed_geometry = shape
                        orig_is_solid = True
                except Exception:
                    pass
            stl_geom_hash = compute_geometry_hash(mesh)
            geom_hash = orig_geom_hash or stl_geom_hash
            is_solid = bool(
                orig_is_solid if orig_is_solid is not None else mesh.is_watertight
            )
            seeds.append(
                Candidate(
                    id=f"seed_{cid}",
                    representation=(
                        CandidateRepresentation.BREP_SOLID
                        if is_solid
                        else CandidateRepresentation.ORGANIC_MESH
                    ),
                    artifact_hash=stl_art["sha256"],
                    geometry_hash=geom_hash,
                    geometry_ref=seed_geometry,
                    is_solid=is_solid,
                    confidence=orig_confidence,
                    metrics=orig_metrics,
                    metadata={
                        "seed_source_candidate_id": cid,
                        "source_asset_id": source_asset_id,
                        "original_geometry_hash": geom_hash,
                        "stl_geometry_hash": stl_geom_hash,
                        **({"parametric_cad_ir": parametric_ir} if parametric_ir is not None else {}),
                    },
                )
            )
        except Exception:
            continue
    return seeds


def _export_candidate_to_files(
    cand: Candidate,
    out_dir: Path,
    candidate_id: str,
    pid: str,
    wid: str,
    source_asset: Any,
    scale_mm: float,
    reference_id: str | None,
    validation_summary: dict[str, Any],
) -> tuple[dict[str, Path], str]:
    """Materialize real STL, STEP, CAD JSON, Python script, validation.json, and lineage.json."""
    import cadquery as cq
    import trimesh

    step_path = out_dir / "model.step"
    stl_path = out_dir / "model.stl"
    cad_json_path = out_dir / "model.cad.json"
    py_path = out_dir / "model.mesh.py"
    val_path = out_dir / "validation.json"
    lin_path = out_dir / "lineage.json"

    geom = cand.geometry_ref
    step_roundtrip_valid = None
    solid_count = 0
    family_name = "GENERAL_ARBITRARY_TESSELLATED_SURFACE"

    if hasattr(geom, "Volume") and hasattr(geom, "tessellate"):
        cq.exporters.export(geom, str(step_path), "STEP")
        cq.exporters.export(geom, str(stl_path), "STL")
        imported = cq.importers.importStep(str(step_path)).val()
        is_valid = getattr(imported, "isValid", None)
        solids_method = getattr(imported, "Solids", None)
        step_roundtrip_valid = bool(is_valid()) if callable(is_valid) else False
        solids = solids_method() if callable(solids_method) else []
        solid_count = len(solids)
        family_name = "GENERAL_ARBITRARY"
    elif isinstance(geom, dict) and ("cad_part" in geom or "organic_part" in geom):
        parts: list[trimesh.Trimesh] = []
        cad_part = geom.get("cad_part")
        if cad_part is not None and hasattr(cad_part, "tessellate"):
            v, f = cad_part.tessellate(0.25)
            parts.append(
                trimesh.Trimesh(
                    vertices=np.array([(p.x, p.y, p.z) for p in v]),
                    faces=np.asarray(f),
                    process=True,
                )
            )
        org_part = geom.get("organic_part")
        if isinstance(org_part, trimesh.Trimesh):
            parts.append(org_part)
        combined = trimesh.util.concatenate(parts)
        if not isinstance(combined, trimesh.Trimesh):
            raise ValueError("ADAPTIVE_CANDIDATE_MESH_COMBINATION_FAILED")
        keep_f = combined.nondegenerate_faces()
        combined = trimesh.Trimesh(
            vertices=combined.vertices, faces=combined.faces[keep_f], process=True
        )
        combined.export(stl_path)
        export_tessellated_step(
            np.asarray(combined.vertices, dtype=np.float64),
            np.asarray(combined.faces, dtype=np.int64),
            step_path,
        )
    else:
        if not isinstance(geom, trimesh.Trimesh):
            raise ValueError(f"UNEXPORTABLE_CANDIDATE_GEOMETRY: {type(geom).__name__}")
        keep_f = geom.nondegenerate_faces()
        clean_mesh = trimesh.Trimesh(
            vertices=geom.vertices, faces=geom.faces[keep_f], process=True
        )
        clean_mesh.export(stl_path)
        export_tessellated_step(
            np.asarray(clean_mesh.vertices, dtype=np.float64),
            np.asarray(clean_mesh.faces, dtype=np.int64),
            step_path,
        )
        solid_count = 0

    parametric_ir = cand.metadata.get("parametric_cad_ir")
    if parametric_ir is not None:
        if not isinstance(parametric_ir, dict) or not hasattr(geom, "Volume"):
            raise ValueError("ADAPTIVE_PARAMETRIC_MODEL_INVALID")
        from ..cad_compiler import CadCompiler

        try:
            rebuilt = CadCompiler(parametric_ir).compile_geometry().val()
            original = geom.val() if hasattr(geom, "val") else geom
            original_volume = getattr(original, "Volume", None)
            rebuilt_volume = getattr(rebuilt, "Volume", None)
            original_cut = getattr(original, "cut", None)
            rebuilt_cut = getattr(rebuilt, "cut", None)
            rebuilt_is_valid = getattr(rebuilt, "isValid", None)
            if (
                not callable(original_volume)
                or not callable(rebuilt_volume)
                or not callable(original_cut)
                or not callable(rebuilt_cut)
                or not callable(rebuilt_is_valid)
            ):
                raise TypeError("CAD compiler returned a non-solid shape")
            original_volume_mm3 = float(original_volume())
            rebuilt_volume_mm3 = float(rebuilt_volume())
            rebuilt_valid = bool(rebuilt_is_valid())
            tolerance = max(1e-6, original_volume_mm3 * 1e-9)
            difference = float(original_cut(rebuilt).Volume()) + float(
                rebuilt_cut(original).Volume()
            )
        except Exception as exc:
            raise ValueError("ADAPTIVE_PARAMETRIC_MODEL_REBUILD_FAILED") from exc
        if (
            not rebuilt_valid
            or not math.isclose(
                original_volume_mm3,
                rebuilt_volume_mm3,
                rel_tol=0.0,
                abs_tol=tolerance,
            )
            or difference > tolerance
        ):
            raise ValueError("ADAPTIVE_PARAMETRIC_MODEL_GEOMETRY_MISMATCH")
        family_name = str(parametric_ir.get("family", family_name))

    cad_doc = {
        **(parametric_ir if isinstance(parametric_ir, dict) else {"schema_version": 1}),
        "candidate_id": candidate_id,
        "family": family_name,
        "representation": cand.representation.value,
        "geometry_hash": cand.geometry_hash,
        "is_solid": bool(cand.is_solid),
        "confidence": float(cand.confidence),
        "metrics": cand.metrics,
    }
    cad_json_path.write_text(
        json.dumps(cad_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    if isinstance(parametric_ir, dict):
        py_path = out_dir / "model.py"
        py_path.write_text(
            "# Adaptive parametric CAD candidate; edit CAD_IR parameters and rebuild.\n"
            "from scan2cad_recovery.cad_compiler import CadCompiler\n"
            f"CAD_IR = {json.dumps(parametric_ir, sort_keys=True, indent=2)}\n"
            "model = CadCompiler(CAD_IR).compile_geometry()\n",
            encoding="utf-8",
        )
    else:
        py_path.write_text(
            "# Adaptive hybrid reconstruction candidate.\n"
            f"# Candidate ID: {candidate_id}, workflow: {wid}\n"
            "# Tessellated mesh loader; no parametric feature history.\n"
            "import trimesh\n"
            "model = trimesh.load('model.stl', force='mesh')\n",
            encoding="utf-8",
        )

    is_validated = cand.validation_status == "VALIDATED" and bool(cand.export_approved)
    val_doc = {
        "schema_version": 1,
        "status": "VALID" if is_validated else "REVIEW_REQUIRED",
        "validation_status": cand.validation_status,
        "is_valid": bool(is_validated),
        "export_eligible": bool(cand.export_approved),
        "step_roundtrip_valid": step_roundtrip_valid,
        "solid_count": int(solid_count),
        "candidate_kind": "BREP_SOLID" if solid_count >= 1 else (
            "TESSELLATED_SOLID" if cand.is_solid else "OPEN_SURFACE"
        ),
        **validation_summary,
    }
    val_path.write_text(
        json.dumps(val_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    lin_doc = {
        "schema_version": 1,
        "engine": "ADAPTIVE_HYBRID_ENGINE_V1",
        "family": family_name,
        "candidate_id": candidate_id,
        "project_id": pid,
        "workflow_id": wid,
        "source_asset_id": source_asset["id"],
        "source_sha256": source_asset["sha256"],
        "geometry_hash": cand.geometry_hash,
        "scale": float(scale_mm),
        "reference_id": reference_id,
        "status": "ENGINE_VALIDATED" if is_validated else "CANDIDATE_REQUIRES_REVIEW",
        "user_confirmed": False,
        "result_assessment": {
            "artifact_kind": "SOLID_STEP" if solid_count >= 1 else "TESSELLATED_STEP",
            "geometry_status": "BREP_SOLID" if solid_count >= 1 else (
                "TESSELLATED_SOLID" if cand.is_solid else "OPEN_SURFACE"
            ),
            "solid_count": int(solid_count),
            "source_asset_id": source_asset["id"],
            "source_sha256": source_asset["sha256"],
            "candidate_id": candidate_id,
            "user_confirmed": False,
        },
    }
    lin_path.write_text(
        json.dumps(lin_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    paths = {
        "model.step": step_path,
        "model.stl": stl_path,
        "model.cad.json": cad_json_path,
        py_path.name: py_path,
        "validation.json": val_path,
        "lineage.json": lin_path,
    }
    return paths, family_name


def _question_from_clarification(
    clar: ClarificationRequest, pid: str, wid: str, rev: int
) -> tuple[str, dict[str, Any]]:
    prompt = clar.why or f"Je vyžadován doplňující vstup ({clar.accepted_input_kind})."
    options = {
        "request_id": clar.request_id,
        "workflow_id": wid,
        "project_id": pid,
        "expected_revision": rev,
        "accepted_input_kind": clar.accepted_input_kind,
        "why": clar.why,
        "can_skip": bool(clar.can_skip),
        "region_ids": list(clar.region_ids),
        "hypothesis_ids": list(clar.hypothesis_ids),
        "expected_gain": float(clar.expected_gain),
        "capture_pose_hint": clar.capture_pose_hint,
        "roi_overlay": clar.roi_overlay,
        "evidence_snapshot_hash": clar.evidence_snapshot_hash,
        "asset_hashes": list(clar.asset_hashes),
    }
    return prompt, options


def run_adaptive_workflow_worker(store: Store, pid: str, wid: str) -> dict[str, Any]:
    """Execute or restart one store-backed adaptive job from source inputs (F-011, F-067)."""
    with store.connect() as c:
        project = store.project(c, pid)
        wf = c.execute(
            "SELECT * FROM workflows WHERE id=? AND project_id=?", (wid, pid)
        ).fetchone()
        if not wf:
            raise KeyError("WORKFLOW_NOT_FOUND")
        payload = json.loads(wf["payload"]) if wf["payload"] else {}
        resume_requested = str(wf["current_step"]).startswith("RESUME_")
        asset_rows = c.execute(
            "SELECT * FROM assets WHERE project_id=? AND kind IN ('ply','stl','obj','quest_stereo','mesh') ORDER BY created_at DESC, id DESC",
            (pid,),
        ).fetchall()

    if not asset_rows:
        qid = ident("q")
        with store.transaction() as c:
            cur_proj = store.project(c, pid)
            q_opts = {
                "workflow_id": wid,
                "project_id": pid,
                "expected_revision": cur_proj["revision"],
                "accepted_input_kind": "FERRET_SCAN",
                "why": "Nahrajte počáteční 3D sken objektu pro zahájení adaptivní rekonstrukce.",
                "can_skip": False,
            }
            c.execute(
                "INSERT INTO questions(id,project_id,workflow_id,prompt,status,options,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    qid,
                    pid,
                    wid,
                    q_opts["why"],
                    "PENDING",
                    json.dumps(q_opts, sort_keys=True),
                    utc(),
                ),
            )
            payload["pending_question_id"] = qid
            payload["next_action"] = "REQUEST_SCAN"
            payload.pop("resume_mode", None)
            c.execute(
                "UPDATE workflows SET status='WAITING_FOR_INPUT', current_step='REQUEST_SCAN', payload=?, updated_at=? WHERE id=? AND project_id=?",
                (json.dumps(payload, sort_keys=True), utc(), wid, pid),
            )
            store.event(
                c,
                pid,
                "QUESTION_CREATED",
                {
                    "question_id": qid,
                    "workflow_id": wid,
                    "accepted_input_kind": "FERRET_SCAN",
                },
            )
        return {"workflow_id": wid, "status": "WAITING_FOR_INPUT", "question_id": qid}

    # Resolve primary asset + any supplemental scans
    requested_aid = (payload.get("parameters") or {}).get("asset_id") or payload.get(
        "primary_asset_id"
    )
    primary_row = next(
        (a for a in asset_rows if a["id"] == requested_aid), asset_rows[0]
    )
    primary_path = store.path(pid, primary_row["relative_path"])
    store.verify_checked(pid, primary_row["relative_path"], primary_row["sha256"])
    pts = np.asarray(
        load_scan(
            primary_path,
            primary_row["kind"]
            if primary_row["kind"] in ("ply", "stl", "obj")
            else primary_path.suffix.lstrip(".").lower(),
        ),
        dtype=np.float64,
    )

    extra_clouds: list[np.ndarray] = []
    extra_scale_mm: list[float] = []
    extra_calibration_ids: list[str] = []
    extra_source_hashes: list[str] = []
    extra_asset_ids: list[str] = []
    extra_transforms: list[np.ndarray] = []
    active_dimension_constraints: list[dict[str, Any]] = []
    unregistered_asset_ids: list[str] = []
    quest_clouds: list[np.ndarray] = []
    quest_hashes: list[str] = []
    with store.connect() as c:
        cal = c.execute(
            "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
            (primary_row["id"], pid),
        ).fetchone()
        constraint_rows = c.execute(
            "SELECT id,type,target,operator,value FROM constraints WHERE project_id=? ORDER BY created_at,id",
            (pid,),
        ).fetchall()
        for row in constraint_rows:
            if row["type"] != "HARD":
                continue
            try:
                constraint_value = json.loads(row["value"])
            except (TypeError, ValueError):
                constraint_value = None
            active_dimension_constraints.append(
                {
                    "constraint_id": row["id"],
                    "target": row["target"],
                    "operator": row["operator"],
                    "mm": constraint_value,
                }
            )
        ref_photos = _load_project_reference_photos(store, c, pid)
        seed_candidates = _load_existing_seed_candidates(
            store, c, pid, primary_row["id"]
        )
        # F-055: Ingest Quest capture review-only PLY artifacts strictly as IMAGE_CONSTRAINED
        quest_rows = c.execute(
            "SELECT relative_path, sha256 FROM artifacts WHERE project_id=? AND kind='QUEST_REVIEW_ONLY_OBSERVATIONS' ORDER BY created_at DESC LIMIT 4",
            (pid,),
        ).fetchall()
        for qr in quest_rows:
            try:
                qp = store.path(pid, qr["relative_path"])
                store.verify_checked(pid, qr["relative_path"], qr["sha256"])
                q_pts = np.asarray(load_scan(qp, "ply"), dtype=np.float64)
                if q_pts.ndim == 2 and q_pts.shape[1] == 3 and len(q_pts) >= 5:
                    quest_clouds.append(q_pts)
                    quest_hashes.append(str(qr["sha256"]))
            except Exception:
                continue

    from ..multiscan_workflow import confirmed_registration_for_asset

    registration = confirmed_registration_for_asset(store, pid, str(primary_row["id"]))
    primary_transform = None
    registered_source_ids = (
        set(registration.get("source_ids", [])) if registration is not None else set()
    )
    if registration is not None and not registration.get("already_merged"):
        primary_index = registration["source_ids"].index(str(primary_row["id"]))
        primary_transform = registration["transforms"][primary_index]
        for index, source in enumerate(registration["sources"]):
            if index == primary_index:
                continue
            if source["scale"] is None:
                raise Conflict("MULTISCAN_CALIBRATION_CHANGED")
            source_cloud_mm = np.asarray(source["points"], dtype=np.float64)
            matrix = registration["transforms"][index]
            extra_clouds.append(source_cloud_mm)
            extra_scale_mm.append(float(source["scale"]))
            extra_calibration_ids.append(
                str(source["calibration_provenance"]["reference_id"])
            )
            extra_source_hashes.append(str(source["sha256"]))
            extra_asset_ids.append(str(source["asset_id"]))
            extra_transforms.append(matrix)
    unregistered_asset_ids = sorted(
        str(row["id"])
        for row in asset_rows
        if row["id"] != primary_row["id"] and row["id"] not in registered_source_ids
    )

    # F-012 & F-022: Calibration receipt comes strictly from verified `calibrations` row or explicit resolved scale
    raw_resolved_inputs = payload.get("resolved_inputs")
    resolved_inputs: dict[str, Any] = (
        raw_resolved_inputs if isinstance(raw_resolved_inputs, dict) else {}
    )
    resolved_scale = (
        resolved_inputs.get("MARKER")
        or resolved_inputs.get("KNOWN_SCALE")
        or resolved_inputs.get("CALIBRATION")
    )
    scan_arr_hash = sha256_of_array(pts)
    scale_receipt: dict[str, Any] | None = None
    scale_mm = 1.0
    ref_id: str | None = None

    if (
        cal is not None
        and not reference_is_estimated(cal["reference_id"])
        and cal["reference_id"] != "CAD_EXPORT_MM"
    ):
        scale_mm = float(cal["scale"])
        ref_id = str(cal["reference_id"])
        scale_receipt = {
            "asset_hash": scan_arr_hash,
            "scale": scale_mm,
            "units": "mm",
            "status": "USER_CONFIRMED",
            "reference_id": ref_id,
            "verified": True,
        }
    elif isinstance(resolved_scale, dict) and isinstance(
        resolved_scale.get("scale"), (int, float)
    ):
        s_val = float(resolved_scale["scale"])
        r_str = str(resolved_scale.get("reference_id", "")).strip()
        if (
            math.isfinite(s_val)
            and s_val > 0.0
            and r_str
            and not reference_is_estimated(r_str)
        ):
            scale_mm = s_val
            ref_id = r_str
            scale_receipt = {
                "asset_hash": scan_arr_hash,
                "scale": scale_mm,
                "units": str(resolved_scale.get("units", "mm")),
                "status": "USER_CONFIRMED",
                "reference_id": ref_id,
                "verified": True,
            }

    # Optional request override of profile/max_steps
    params = payload.get("parameters") or {}
    prof_name = str(params.get("profile", "BALANCED")).upper()
    profile = (
        TargetProfile(prof_name)
        if prof_name in {p.value for p in TargetProfile}
        else TargetProfile.BALANCED
    )
    max_steps = max(1, min(12, int(params.get("max_steps", 6))))
    input_fingerprint = sha(
        json.dumps(
            {
                "primary_sha256": primary_row["sha256"],
                "project_revision": int(project["revision"]),
                "pipeline_code_sha256": _adaptive_pipeline_identity(),
                "asset_sha256": sorted(a["sha256"] for a in asset_rows),
                "photo_sha256": sorted(p["sha256"] for p in ref_photos),
                "photo_poses": [
                    {key: photo.get(key) for key in ("k_matrix", "r_mat", "t_vec", "dist_coeffs", "camera_pose", "calibration_id")}
                    for photo in ref_photos
                ],
                "quest_observations": sorted(quest_hashes),
                # A workflow's own published result becomes a project seed after restart.
                "seed_candidates": sorted(
                    c.geometry_hash
                    for c in seed_candidates
                    if c.metadata.get("seed_source_candidate_id")
                    != payload.get("latest_candidate_id")
                ),
                "scale_receipt": scale_receipt,
                "extra_scan_calibrations": list(zip(extra_source_hashes, extra_calibration_ids, extra_scale_mm)),
                "multiscan_registration": {
                    "workflow_id": registration["workflow_id"],
                    "source_ids": registration.get("source_ids", []),
                    "transforms": [
                        matrix.tolist() for matrix in registration.get("transforms", [])
                    ],
                    "already_merged": bool(registration.get("already_merged")),
                }
                if registration is not None
                else None,
                "hard_constraints": active_dimension_constraints,
                "profile": profile.value,
                "max_steps": max_steps,
                "parameters": params,
                "resolved_inputs": resolved_inputs,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )

    # F-067: Idempotent resume — if same input asset + no pending question, reuse existing artifact without re-running pipeline.
    _existing_cid = payload.get("latest_candidate_id")
    _existing_sha = payload.get("primary_asset_sha256")
    _pending_q = payload.get("pending_question_id")
    if (
        _existing_cid
        and isinstance(_existing_cid, str)
        and _existing_cid.startswith("cad-")
        and _existing_sha == primary_row["sha256"]
        and payload.get("input_fingerprint") == input_fingerprint
        and not _pending_q
    ):
        with store.connect() as _c:
            _existing_arts = _c.execute(
                "SELECT kind,relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=?",
                (pid, _existing_cid),
            ).fetchall()
        artifact_kinds = {row["kind"] for row in _existing_arts}
        artifact_verified = {"model.step", "lineage.json", "validation.json"} <= artifact_kinds
        if artifact_verified:
            try:
                for artifact in _existing_arts:
                    store.verify_checked(pid, artifact["relative_path"], artifact["sha256"])
            except Exception:
                logger.warning("Ignoring corrupted workflow resume artifact %s", _existing_cid)
                artifact_verified = False
        if artifact_verified:
            _prev_wf_status = payload.get(
                "wf_status_before_interrupt", "REVIEW_REQUIRED"
            )
            _settled = (
                _prev_wf_status
                if _prev_wf_status
                in (
                    "COMPLETED",
                    "REVIEW_REQUIRED",
                    "WAITING_FOR_INPUT",
                    "FAILED_TERMINAL",
                )
                else "REVIEW_REQUIRED"
            )
            with store.transaction() as _c:
                _c.execute(
                    "UPDATE workflows SET status=?, current_step='RESUMED_IDEMPOTENT', payload=?, updated_at=? WHERE id=? AND project_id=?",
                    (
                        _settled,
                        json.dumps(
                            {
                                **payload,
                                **({"resume_mode": "REUSED_CANDIDATE"} if resume_requested else {}),
                            },
                            sort_keys=True,
                        ),
                        utc(), wid, pid,
                    ),
                )
                store.event(
                    _c,
                    pid,
                    "WORKFLOW_UPDATED",
                    {
                        "workflow_id": wid,
                        "status": _settled,
                        "candidate_id": _existing_cid,
                        "idempotent_resume": True,
                    },
                )
            return {
                "workflow_id": wid,
                "project_id": pid,
                "status": _settled,
                "current_step": "RESUMED_IDEMPOTENT",
                "candidate_id": _existing_cid,
                "question_id": None,
                "quality_metrics": payload.get("quality_metrics", {}),
                "action_trace": payload.get("action_trace", []),
                "diagnostics": {"idempotent_resume": True},
                **({"resume_mode": "REUSED_CANDIDATE"} if resume_requested else {}),
            }

    job_dir = _job_checkpoint_dir(store, pid, wid) / input_fingerprint
    ckpt_store = ReconstructionCheckpointStore(
        job_dir,
        source_sha256=primary_row["sha256"],
        parameters={
            "input_fingerprint": input_fingerprint,
            "scale_mm": scale_mm,
            "profile": profile.value,
            "project_revision": project["revision"],
        },
    )

    if scale_receipt is not None:
        extra_clouds = [cloud / scale_mm for cloud in extra_clouds]
    else:
        extra_clouds = []

    from .pipeline import AdaptiveReconstructionPipeline

    pipeline = AdaptiveReconstructionPipeline(
        telemetry_dir=job_dir / "telemetry",
        checkpoint_dir=job_dir,
    )

    def stop_after_checkpoint(
        _step: int, _action: str, _candidates: Any, _evidence: Any
    ) -> None:
        with store.connect() as connection:
            state = connection.execute(
                "SELECT status FROM workflows WHERE id=? AND project_id=?",
                (wid, pid),
            ).fetchone()
        if state and state["status"] in ("PAUSE_REQUESTED", "CANCEL_REQUESTED"):
            raise _AdaptiveStopRequested

    try:
        res = pipeline.run(
            scan_points=pts,
            reference_photos=ref_photos or None,
            scale_receipt=scale_receipt,
            profile=profile,
            max_steps=max_steps,
            project_id=pid,
            workflow_id=wid,
            project_revision=int(project["revision"]),
            sensor_calibration_id=ref_id,
            primary_transform_to_part=primary_transform,
            primary_source_sha256=str(primary_row["sha256"]),
            registration_workflow_id=registration["workflow_id"]
            if registration is not None
            else None,
            extra_scan_clouds=extra_clouds or None,
            extra_scan_calibration_ids=extra_calibration_ids[: len(extra_clouds)] or None,
            extra_scan_source_hashes=extra_source_hashes[: len(extra_clouds)] or None,
            extra_scan_scale_mm=extra_scale_mm[: len(extra_clouds)] or None,
            extra_scan_transforms=extra_transforms[: len(extra_clouds)] or None,
            dimension_constraints=active_dimension_constraints,
            quest_observations=quest_clouds or None,
            existing_candidates=seed_candidates or None,
            resolved_inputs=resolved_inputs,
            checkpoint_store=ckpt_store,
            resume_from_checkpoint=resume_requested,
            on_step_checkpoint=stop_after_checkpoint,
        )
    except _AdaptiveStopRequested:
        with store.transaction() as connection:
            stopped = _settle_adaptive_stop_request(connection, store, pid, wid)
        if stopped is not None:
            return stopped
        raise

    with store.transaction() as connection:
        stopped = _settle_adaptive_stop_request(connection, store, pid, wid)
    if stopped is not None:
        return stopped
    if unregistered_asset_ids:
        res.diagnostics["supplemental_scans_not_registered"] = unregistered_asset_ids
    resume_mode = (
        "RESUME_FROM_CHECKPOINT"
        if res.diagnostics.get("checkpoint_resumed")
        else "RESTART_FROM_SOURCE"
    ) if resume_requested else None

    # Persist best surface/solid candidate artifact if not already saved identically (F-067!)
    published_cid: str | None = None
    published_hashes: dict[str, str] = {}
    export_cand = None
    for cand_try in (
        [res.active_candidate] if res.active_candidate is not None else []
    ) + list(res.candidates):
        if (
            cand_try is not None
            and cand_try.validation_status != "REJECTED"
            and cand_try.geometry_ref is not None
            and not isinstance(cand_try.geometry_ref, np.ndarray)
        ):
            export_cand = cand_try
            break

    if export_cand is not None:
        geom_hash = export_cand.geometry_hash or compute_geometry_hash(
            export_cand.geometry_ref
        )
        known_hashes = set(payload.get("published_geometry_hashes", []))
        is_existing_candidate = _can_reuse_published_candidate(
            payload, input_fingerprint, geom_hash
        )
        if not is_existing_candidate:
            new_cid = ident("cad")
            last_vr = next(
                (
                    receipt
                    for receipt in reversed(res.validation_receipts)
                    if receipt.candidate_id == export_cand.id
                    and receipt.candidate_hash == geom_hash
                ),
                None,
            )
            val_summary = {
                "source_fit_rms_mm": float(last_vr.source_fit_rms_mm)
                if last_vr and math.isfinite(last_vr.source_fit_rms_mm)
                else None,
                "source_fit_p95_mm": float(last_vr.source_fit_p95_mm)
                if last_vr and math.isfinite(last_vr.source_fit_p95_mm)
                else None,
                "free_space_violation_rate": float(last_vr.free_space_violation_rate)
                if last_vr
                else None,
                "geometry_hash": geom_hash,
            }
            with tempfile.TemporaryDirectory(prefix="s2c-adapt-cand-") as tmp:
                tmp_dir = Path(tmp)
                file_map, _fam = _export_candidate_to_files(
                    export_cand,
                    tmp_dir,
                    new_cid,
                    pid,
                    wid,
                    primary_row,
                    scale_mm,
                    ref_id,
                    val_summary,
                )
                with store.transaction() as c:
                    store.check(c, pid, int(project["revision"]))
                    current = c.execute("SELECT status FROM workflows WHERE id=? AND project_id=?", (wid, pid)).fetchone()
                    if not current:
                        return {"workflow_id": wid, "project_id": pid, "status": "CANCELLED"}
                    if current["status"] != "RUNNING":
                        stopped = _settle_adaptive_stop_request(c, store, pid, wid)
                        return stopped or {
                            "workflow_id": wid,
                            "project_id": pid,
                            "status": current["status"],
                        }
                    now = utc()
                    for kind_name, src_path in file_map.items():
                        rel = f"cad/{new_cid}/{kind_name}"
                        digest = store.publish(pid, rel, src_path)
                        published_hashes[kind_name] = digest
                        c.execute(
                            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                            (ident("art"), pid, new_cid, kind_name, rel, digest, now),
                        )
                    published_cid = new_cid
                    known_hashes.add(geom_hash)
                    payload["published_geometry_hashes"] = sorted(known_hashes)
                    payload["latest_candidate_id"] = new_cid
                    payload["latest_candidate_input_fingerprint"] = input_fingerprint
                    payload["latest_candidate_geometry_hash"] = geom_hash
                    payload["latest_candidate_sha256"] = published_hashes.get(
                        "model.step"
                    )
                    store.event(
                        c,
                        pid,
                        "ADAPTIVE_CANDIDATE_CREATED",
                        {
                            "workflow_id": wid,
                            "candidate_id": new_cid,
                            "geometry_hash": geom_hash,
                            "validation_status": export_cand.validation_status,
                            "export_approved": export_cand.export_approved,
                        },
                    )
        else:
            published_cid = payload.get("latest_candidate_id")
            if published_cid:
                payload["latest_candidate_id"] = published_cid

    # Save workflow final/waiting state & emit ClarificationQuestion if paused for input
    new_qid: str | None = None
    with store.transaction() as c:
        current = c.execute("SELECT status FROM workflows WHERE id=? AND project_id=?", (wid, pid)).fetchone()
        if not current:
            return {"workflow_id": wid, "project_id": pid, "status": "CANCELLED"}
        if current["status"] != "RUNNING":
            stopped = _settle_adaptive_stop_request(c, store, pid, wid)
            return stopped or {
                "workflow_id": wid,
                "project_id": pid,
                "status": current["status"],
            }
        store.check(c, pid, int(project["revision"]))
        cur_proj = store.project(c, pid)
        wf_status = (
            res.status
            if res.status
            in ("COMPLETED", "WAITING_FOR_INPUT", "REVIEW_REQUIRED", "FAILED")
            else "REVIEW_REQUIRED"
        )
        if wf_status == "FAILED":
            wf_status = "FAILED_TERMINAL"
        if res.clarification_request is not None:
            new_qid = ident("q")
            prompt_text, q_opts = _question_from_clarification(
                res.clarification_request, pid, wid, int(cur_proj["revision"])
            )
            c.execute(
                "INSERT INTO questions(id,project_id,workflow_id,prompt,status,options,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    new_qid,
                    pid,
                    wid,
                    prompt_text,
                    "PENDING",
                    json.dumps(q_opts, sort_keys=True),
                    utc(),
                ),
            )
            payload["pending_question_id"] = new_qid
            wf_status = "WAITING_FOR_INPUT"
            current_step = f"WAIT_{res.clarification_request.accepted_input_kind}"
            store.event(
                c,
                pid,
                "QUESTION_CREATED",
                {
                    "question_id": new_qid,
                    "workflow_id": wid,
                    "accepted_input_kind": res.clarification_request.accepted_input_kind,
                },
            )
        else:
            payload.pop("pending_question_id", None)
            current_step = res.action_trace[-1] if res.action_trace else wf_status

        payload["primary_asset_id"] = primary_row["id"]
        payload["primary_asset_sha256"] = primary_row["sha256"]
        if resume_requested:
            payload["resume_mode"] = resume_mode
        payload["input_fingerprint"] = input_fingerprint
        payload["action_trace"] = res.action_trace
        payload["quality_metrics"] = res.quality_metrics
        payload["step_count"] = res.step_count
        payload["execution_receipts"] = [
            {
                "action_id": r.action_id,
                "backend_id": r.backend_id,
                "status": r.status,
                "device": r.actual_device,
                "peak_ram_mb": r.measured_peak_ram_mb,
                "peak_vram_mb": r.measured_peak_vram_mb,
            }
            for r in res.execution_receipts
        ]
        c.execute(
            "UPDATE workflows SET status=?, current_step=?, payload=?, updated_at=? WHERE id=? AND project_id=?",
            (
                wf_status,
                current_step,
                json.dumps(payload, sort_keys=True),
                utc(),
                wid,
                pid,
            ),
        )
        store.event(
            c,
            pid,
            "WORKFLOW_UPDATED",
            {
                "workflow_id": wid,
                "status": wf_status,
                "current_step": current_step,
                "candidate_id": published_cid,
                "question_id": new_qid,
            },
        )

    return {
        "workflow_id": wid,
        "project_id": pid,
        "status": wf_status,
        "current_step": current_step,
        "candidate_id": published_cid,
        "question_id": new_qid,
        "quality_metrics": res.quality_metrics,
        "action_trace": res.action_trace,
        "diagnostics": res.diagnostics,
        **({"resume_mode": resume_mode} if resume_requested else {}),
    }


def start_adaptive_workflow(
    store: Store,
    pid: str,
    parameters: dict[str, Any] | None = None,
    *,
    workflow_type: str = "REVERSE_ENGINEERING",
    reconstruction_threads: dict[str, threading.Thread] | None = None,
    run_async: bool = True,
) -> dict[str, Any]:
    """Create and launch a store-backed adaptive reconstruction workflow (F-011, F-080)."""
    params = dict(parameters or {})
    wid = ident("wf")
    with store.transaction() as c:
        store.project(c, pid)
        asset = c.execute(
            "SELECT id, sha256 FROM assets WHERE project_id=? AND kind IN ('ply','stl','obj','quest_stereo','mesh') ORDER BY created_at DESC, id DESC LIMIT 1",
            (pid,),
        ).fetchone()
        initial_status = "RUNNING" if asset else "WAITING_FOR_INPUT"
        initial_step = "EXECUTE_ADAPTIVE_PIPELINE" if asset else "REQUEST_SCAN"
        payload = {
            "mode": "ADAPTIVE_RECONSTRUCTION",
            "parameters": params,
            "primary_asset_id": asset["id"] if asset else None,
            "primary_asset_sha256": asset["sha256"] if asset else None,
            "next_action": initial_step,
        }
        now = utc()
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                wid,
                pid,
                workflow_type,
                initial_status,
                initial_step,
                json.dumps(payload, sort_keys=True),
                now,
                now,
            ),
        )
        store.event(
            c,
            pid,
            "WORKFLOW_CREATED",
            {
                "workflow_id": wid,
                "type": workflow_type,
                "initial_step": initial_step,
                "status": initial_status,
            },
        )

    if not asset:
        res_wait = run_adaptive_workflow_worker(store, pid, wid)
        return {
            "id": wid,
            "project_id": pid,
            "type": workflow_type,
            "status": "WAITING_FOR_INPUT",
            "current_step": "REQUEST_SCAN",
            "next_action": "REQUEST_SCAN",
            "question_id": res_wait.get("question_id"),
        }

    if run_async:

        def _bg() -> None:
            try:
                run_adaptive_workflow_worker(store, pid, wid)
            except Exception as exc:
                logger.exception("Adaptive workflow worker failed for %s: %s", wid, exc)
                _record_adaptive_worker_failure(store, pid, wid, exc)
            finally:
                if reconstruction_threads is not None:
                    reconstruction_threads.pop(wid, None)

        th = threading.Thread(target=_bg, name=f"scan2cad-adaptive-{wid}", daemon=True)
        if reconstruction_threads is not None:
            reconstruction_threads[wid] = th
        th.start()
        return {
            "id": wid,
            "project_id": pid,
            "type": workflow_type,
            "status": "RUNNING",
            "current_step": "EXECUTE_ADAPTIVE_PIPELINE",
            "next_action": "EXECUTE_ADAPTIVE_PIPELINE",
        }

    sync_res = run_adaptive_workflow_worker(store, pid, wid)
    return {
        "id": wid,
        "project_id": pid,
        "type": workflow_type,
        "next_action": sync_res["current_step"],
        **sync_res,
    }


def resolve_adaptive_question(
    store: Store,
    qid: str,
    raw_answer: str,
    *,
    expected_revision: int | None = None,
    reconstruction_threads: dict[str, threading.Thread] | None = None,
    run_async: bool = True,
) -> dict[str, Any]:
    """Validate typed adaptive clarification input with CAS revision & can_skip gates and resume worker (F-023, F-057, F-067)."""
    with store.transaction() as c:
        q_row = c.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
        if not q_row:
            raise KeyError("QUESTION_NOT_FOUND")
        if q_row["status"] != "PENDING":
            raise Conflict("QUESTION_ALREADY_RESOLVED")
        pid = q_row["project_id"]
        wid = q_row["workflow_id"]
        options = json.loads(q_row["options"]) if q_row["options"] else {}
        accepted_kind = str(options.get("accepted_input_kind", "")).strip().upper()
        if accepted_kind == "OBJECT_INTENT":
            raise Conflict("OBJECT_INTENT_UNSUPPORTED_NO_GEOMETRY_CONSUMER")
        can_skip = bool(options.get("can_skip", False))

        # Parse JSON or plain answer string
        try:
            parsed_ans = json.loads(raw_answer)
        except Exception:
            parsed_ans = raw_answer.strip()

        # F-023: Enforce CAS expected_revision against current project revision
        req_rev = expected_revision
        if (
            req_rev is None
            and isinstance(parsed_ans, dict)
            and "expected_revision" in parsed_ans
        ):
            req_rev = int(parsed_ans["expected_revision"])
        if req_rev is not None:
            store.check(c, pid, int(req_rev))
        cur_proj = store.project(c, pid)

        # F-057: Block skip on non-skippable questions (e.g. uncalibrated scale/scan)
        is_skip_attempt = (
            parsed_ans == "__SKIP__"
            or (
                isinstance(parsed_ans, str)
                and parsed_ans.upper() in ("SKIP", "__SKIP__")
            )
            or (isinstance(parsed_ans, dict) and parsed_ans.get("skip") is True)
        )
        if is_skip_attempt and not can_skip:
            raise Conflict("QUESTION_CANNOT_SKIP")

        # Validate typed answer content per accepted_input_kind
        validated_payload: dict[str, Any] = {
            "raw": parsed_ans,
            "accepted_input_kind": accepted_kind,
        }
        if not is_skip_attempt:
            if accepted_kind in ("MARKER", "KNOWN_SCALE", "CALIBRATION"):
                if isinstance(parsed_ans, dict):
                    s_val = float(parsed_ans.get("scale", 0.0))
                    r_id = str(parsed_ans.get("reference_id", "")).strip()
                    if (
                        not math.isfinite(s_val)
                        or s_val <= 0.0
                        or not r_id
                        or reference_is_estimated(r_id)
                    ):
                        raise ValueError("INVALID_SCALE_CONFIRMATION")
                    validated_payload.update(
                        {
                            "scale": s_val,
                            "reference_id": r_id,
                            "units": str(parsed_ans.get("units", "mm")),
                        }
                    )
                else:
                    raise ValueError("SCALE_JSON_REQUIRED")
            elif accepted_kind in ("FERRET_SCAN", "FERRET_PATCH", "QUEST_VIEW"):
                aid = (
                    parsed_ans.get("asset_id")
                    if isinstance(parsed_ans, dict)
                    else str(parsed_ans)
                )
                a_row = store.row(c, "assets", str(aid), pid)
                store.verify_checked(pid, a_row["relative_path"], a_row["sha256"])
                validated_payload["asset_id"] = a_row["id"]
                validated_payload["asset_sha256"] = a_row["sha256"]
            elif accepted_kind in ("PHOTO", "PHOTO_PAIR"):
                photo_ids = (
                    parsed_ans.get("photo_ids")
                    if accepted_kind == "PHOTO_PAIR" and isinstance(parsed_ans, dict)
                    else [parsed_ans.get("photo_id")]
                    if isinstance(parsed_ans, dict)
                    else [parsed_ans]
                )
                if (
                    not isinstance(photo_ids, list)
                    or len(photo_ids) != (2 if accepted_kind == "PHOTO_PAIR" else 1)
                    or not all(isinstance(photo_id, str) and photo_id for photo_id in photo_ids)
                    or len(set(photo_ids)) != len(photo_ids)
                ):
                    raise ValueError("INVALID_PHOTO_SELECTION")
                photo_rows = [
                    store.row(c, "reference_photos", str(photo_id), pid)
                    for photo_id in photo_ids
                ]
                if accepted_kind == "PHOTO_PAIR":
                    validated_payload["photo_ids"] = [row["id"] for row in photo_rows]
                    validated_payload["photo_sha256"] = [row["sha256"] for row in photo_rows]
                else:
                    validated_payload["photo_id"] = photo_rows[0]["id"]
                    validated_payload["photo_sha256"] = photo_rows[0]["sha256"]
            elif accepted_kind == "DIMENSION":
                val_mm = (
                    float(parsed_ans["mm"])
                    if isinstance(parsed_ans, dict) and "mm" in parsed_ans
                    else float(parsed_ans)
                )
                if not math.isfinite(val_mm) or val_mm <= 0.0:
                    raise ValueError("INVALID_DIMENSION_MM")
                target_name = (
                    parsed_ans.get("target", "extent_mm")
                    if isinstance(parsed_ans, dict)
                    else "extent_mm"
                )
                if not isinstance(target_name, str) or target_name not in {
                    "extent_mm",
                    "extent_x_mm",
                    "extent_y_mm",
                    "extent_z_mm",
                }:
                    raise ValueError("UNSUPPORTED_DIMENSION_TARGET")
                c.execute(
                    "INSERT INTO constraints(id,project_id,type,target,operator,value,source,description,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        ident("cst"),
                        pid,
                        "HARD",
                        str(target_name),
                        "==",
                        str(val_mm),
                        "USER_CONFIRMED",
                        f"Question {qid}",
                        utc(),
                    ),
                )
                validated_payload["mm"] = val_mm
                validated_payload["target"] = str(target_name)

        wf_row = (
            c.execute(
                "SELECT * FROM workflows WHERE id=? AND project_id=?", (wid, pid)
            ).fetchone()
            if wid
            else None
        )
        if not wf_row:
            raise Conflict("WORKFLOW_NOT_FOUND")
        wf_payload = json.loads(wf_row["payload"]) if wf_row["payload"] else {}
        wf_payload.setdefault("resolved_inputs", {})[accepted_kind or qid] = (
            validated_payload
        )
        wf_payload["last_resolved_question_id"] = qid
        new_rev = store.bump(c, pid, cur_proj["revision"])

        stored_ans = json.dumps(validated_payload, sort_keys=True, allow_nan=False)
        c.execute(
            "UPDATE questions SET status='RESOLVED', answer=?, resolved_at=? WHERE id=? AND status='PENDING'",
            (stored_ans, utc(), qid),
        )
        c.execute(
            "UPDATE workflows SET status='RUNNING', current_step='RESUME_ADAPTIVE_PIPELINE', payload=?, updated_at=? WHERE id=? AND project_id=?",
            (json.dumps(wf_payload, sort_keys=True), utc(), wid, pid),
        )
        store.event(
            c,
            pid,
            "QUESTION_RESOLVED",
            {
                "question_id": qid,
                "workflow_id": wid,
                "accepted_input_kind": accepted_kind,
                "skipped": is_skip_attempt,
            },
        )

    if run_async:

        def _bg_resume() -> None:
            try:
                run_adaptive_workflow_worker(store, pid, wid)
            except Exception as exc:
                logger.exception("Adaptive resume failed for %s: %s", wid, exc)
                _record_adaptive_worker_failure(store, pid, wid, exc)
            finally:
                if reconstruction_threads is not None:
                    reconstruction_threads.pop(wid, None)

        th = threading.Thread(
            target=_bg_resume, name=f"scan2cad-adaptive-resume-{wid}", daemon=True
        )
        if reconstruction_threads is not None:
            reconstruction_threads[wid] = th
        th.start()
        return {
            "id": qid,
            "status": "RESOLVED",
            "workflow_id": wid,
            "workflow_status": "RUNNING",
            "revision": new_rev,
        }

    resumed = run_adaptive_workflow_worker(store, pid, wid)
    return {"id": qid, "status": "RESOLVED", "revision": new_rev, **resumed}


def get_adaptive_workflow_status(store: Store, pid: str, wid: str) -> dict[str, Any]:
    """Return bounded, structured workflow state and latest candidates/questions without binary leakage."""
    with store.connect() as c:
        store.project(c, pid)
        wf = c.execute(
            "SELECT * FROM workflows WHERE id=? AND project_id=?", (wid, pid)
        ).fetchone()
        if not wf:
            raise KeyError("WORKFLOW_NOT_FOUND")
        payload = json.loads(wf["payload"]) if wf["payload"] else {}
        questions = c.execute(
            "SELECT id,prompt,status,options,answer,created_at,resolved_at FROM questions WHERE workflow_id=? AND project_id=? ORDER BY created_at DESC",
            (wid, pid),
        ).fetchall()
    return {
        "workflow_id": wf["id"],
        "project_id": wf["project_id"],
        "type": wf["type"],
        "status": wf["status"],
        "current_step": wf["current_step"],
        "candidate_id": payload.get("latest_candidate_id"),
        "candidate_sha256": payload.get("latest_candidate_sha256"),
        "resume_mode": (
            None
            if wf["status"] != "RUNNING" and payload.get("resume_mode") == "PENDING"
            else payload.get("resume_mode")
        ),
        "action_trace": payload.get("action_trace", []),
        "quality_metrics": payload.get("quality_metrics", {}),
        "pending_questions": [
            {
                "id": q["id"],
                "prompt": q["prompt"],
                "status": q["status"],
                "options": json.loads(q["options"]) if q["options"] else {},
            }
            for q in questions
            if q["status"] == "PENDING"
        ],
    }


def _adaptive_payload(row: Any) -> dict[str, Any]:
    payload = json.loads(row["payload"]) if row["payload"] else {}
    if not isinstance(payload, dict):
        raise Conflict("WORKFLOW_PAYLOAD_INVALID")
    if row["type"] != "ADAPTIVE_RECONSTRUCTION" and payload.get(
        "mode"
    ) != "ADAPTIVE_RECONSTRUCTION":
        raise Conflict("WORKFLOW_NOT_ADAPTIVE")
    return payload


def request_adaptive_pause(store: Store, pid: str, wid: str) -> dict[str, Any]:
    with store.transaction() as connection:
        store.project(connection, pid)
        row = connection.execute(
            "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
            (wid, pid),
        ).fetchone()
        if not row:
            raise KeyError("WORKFLOW_NOT_FOUND")
        payload = _adaptive_payload(row)
        if row["status"] == "PAUSE_REQUESTED":
            return {"workflow_id": wid, "status": "PAUSE_REQUESTED"}
        if row["status"] != "RUNNING":
            raise Conflict("WORKFLOW_NOT_PAUSABLE")
        payload.pop("cancel_requested", None)
        payload["pause_requested"] = True
        connection.execute(
            "UPDATE workflows SET status='PAUSE_REQUESTED',payload=?,updated_at=? WHERE id=? AND project_id=?",
            (json.dumps(payload, sort_keys=True), utc(), wid, pid),
        )
        store.event(connection, pid, "WORKFLOW_PAUSE_REQUESTED", {"workflow_id": wid})
    return {"workflow_id": wid, "status": "PAUSE_REQUESTED"}


def request_adaptive_cancel(store: Store, pid: str, wid: str) -> dict[str, Any]:
    with store.transaction() as connection:
        store.project(connection, pid)
        row = connection.execute(
            "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
            (wid, pid),
        ).fetchone()
        if not row:
            raise KeyError("WORKFLOW_NOT_FOUND")
        payload = _adaptive_payload(row)
        current_status = str(row["status"])
        if current_status == "CANCEL_REQUESTED":
            return {"workflow_id": wid, "status": current_status}
        if current_status in ("COMPLETED", "FAILED_TERMINAL", "CANCELLED"):
            raise Conflict("WORKFLOW_ALREADY_TERMINAL")
        if current_status in ("RUNNING", "PAUSE_REQUESTED"):
            payload.pop("pause_requested", None)
            payload["cancel_requested"] = True
            current_status = "CANCEL_REQUESTED"
            event_type = "WORKFLOW_CANCEL_REQUESTED"
        else:
            payload.pop("pause_requested", None)
            payload.pop("cancel_requested", None)
            current_status = "CANCELLED"
            event_type = "WORKFLOW_CANCELLED"
        connection.execute(
            "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=? AND project_id=?",
            (current_status, json.dumps(payload, sort_keys=True), utc(), wid, pid),
        )
        store.event(connection, pid, event_type, {"workflow_id": wid})
    return {"workflow_id": wid, "status": current_status}


def _settle_adaptive_stop_request(
    connection: Any, store: Store, pid: str, wid: str
) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT status,payload FROM workflows WHERE id=? AND project_id=?",
        (wid, pid),
    ).fetchone()
    if not row or row["status"] not in ("PAUSE_REQUESTED", "CANCEL_REQUESTED"):
        return None
    requested_status = str(row["status"])
    status = "PAUSED" if requested_status == "PAUSE_REQUESTED" else "CANCELLED"
    current_step = "PAUSED_AT_CHECKPOINT" if status == "PAUSED" else "CANCELLED_AT_CHECKPOINT"
    payload = json.loads(row["payload"]) if row["payload"] else {}
    payload.pop("pause_requested", None)
    payload.pop("cancel_requested", None)
    connection.execute(
        "UPDATE workflows SET status=?,current_step=?,payload=?,updated_at=? WHERE id=? AND project_id=?",
        (status, current_step, json.dumps(payload, sort_keys=True), utc(), wid, pid),
    )
    event_type = "WORKFLOW_PAUSED" if status == "PAUSED" else "WORKFLOW_CANCELLED"
    store.event(connection, pid, event_type, {"workflow_id": wid})
    return {"workflow_id": wid, "project_id": pid, "status": status, "current_step": current_step}


def resume_adaptive_workflow(
    store: Store,
    pid: str,
    wid: str,
    *,
    reconstruction_threads: dict[str, threading.Thread] | None = None,
    run_async: bool = True,
) -> dict[str, Any]:
    """Resume an interrupted adaptive job from its latest valid checkpoint when available."""
    with store.connect() as connection:
        current = connection.execute(
            "SELECT status FROM workflows WHERE id=? AND project_id=?", (wid, pid)
        ).fetchone()
    if current and current["status"] in ("COMPLETED", "CANCELLED"):
        raise Conflict("WORKFLOW_ALREADY_TERMINAL")
    if current and current["status"] == "RUNNING":
        raise Conflict("WORKFLOW_ALREADY_RUNNING")
    current_thread = (
        reconstruction_threads.get(wid) if reconstruction_threads is not None else None
    )
    if current_thread is not None and current_thread.is_alive():
        current_thread.join(timeout=2)
        if current_thread.is_alive():
            raise Conflict("WORKFLOW_STOPPING")

    with store.transaction() as c:
        store.project(c, pid)
        wf = c.execute(
            "SELECT * FROM workflows WHERE id=? AND project_id=?", (wid, pid)
        ).fetchone()
        if not wf:
            raise KeyError("WORKFLOW_NOT_FOUND")
        wf_payload = json.loads(wf["payload"]) if wf["payload"] else {}
        if (
            wf["type"] != "ADAPTIVE_RECONSTRUCTION"
            and (
                not isinstance(wf_payload, dict)
                or wf_payload.get("mode") != "ADAPTIVE_RECONSTRUCTION"
            )
        ):
            raise Conflict("WORKFLOW_NOT_ADAPTIVE")
        if wf["status"] in ("COMPLETED", "CANCELLED"):
            raise Conflict("WORKFLOW_ALREADY_TERMINAL")
        if wf["status"] == "RUNNING":
            raise Conflict("WORKFLOW_ALREADY_RUNNING")
        wf_payload["resume_mode"] = "PENDING"
        c.execute(
            "UPDATE workflows SET status='RUNNING', current_step='RESUME_PENDING', payload=?, updated_at=? WHERE id=? AND project_id=?",
            (json.dumps(wf_payload, sort_keys=True), utc(), wid, pid),
        )
        store.event(c, pid, "WORKFLOW_RESUMED", {
            "workflow_id": wid,
            "resume_mode": "PENDING",
        })

    if run_async:

        def _bg() -> None:
            try:
                run_adaptive_workflow_worker(store, pid, wid)
            except Exception as exc:
                logger.exception("Adaptive resume failed for %s", wid)
                _record_adaptive_worker_failure(store, pid, wid, exc)
            finally:
                if reconstruction_threads is not None:
                    reconstruction_threads.pop(wid, None)

        th = threading.Thread(
            target=_bg, name=f"scan2cad-adaptive-resume-{wid}", daemon=True
        )
        if reconstruction_threads is not None:
            reconstruction_threads[wid] = th
        th.start()
        return {
            "workflow_id": wid,
            "project_id": pid,
            "status": "RUNNING",
            "current_step": "RESUME_PENDING",
            "resume_mode": "PENDING",
        }

    try:
        return run_adaptive_workflow_worker(store, pid, wid)
    except Exception as exc:
        _record_adaptive_worker_failure(store, pid, wid, exc)
        raise


def _record_adaptive_worker_failure(store: Store, pid: str, wid: str, exc: Exception) -> None:
    with store.transaction() as c:
        stopped = _settle_adaptive_stop_request(c, store, pid, wid)
        if stopped is not None:
            return
        wf = c.execute(
            "SELECT status,payload FROM workflows WHERE id=? AND project_id=?", (wid, pid)
        ).fetchone()
        if not wf or wf["status"] != "RUNNING":
            return
        payload = json.loads(wf["payload"]) if wf["payload"] else {}
        payload.pop("resume_mode", None)
        c.execute(
            "UPDATE workflows SET status='FAILED_TERMINAL', current_step='FAILED_TERMINAL', payload=?, updated_at=? WHERE id=? AND project_id=?",
            (json.dumps(payload, sort_keys=True), utc(), wid, pid),
        )
        store.event(
            c, pid, "WORKFLOW_FAILED", {"workflow_id": wid, "error": type(exc).__name__}
        )
