"""Publish reviewed Quest additions as a new, provenance-bound CAD input."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from .importers import MAX_POINTS, load_scan, write_binary_ply
from .quest_observations import parse_provisional_ply
from .scan_units import normalize_scan_points
from .store import Conflict, ident, utc

SUPPLEMENT_UNITS_REFERENCE = "QUEST_SUPPLEMENT_MM"


def build_supplement_asset(
    store: Any,
    pid: str,
    workflow_id: str,
    revision: int,
    digest: str,
    confirmed: bool,
    acknowledged: bool,
) -> dict[str, Any]:
    if not confirmed or not acknowledged:
        raise Conflict("QUEST_REVIEW_CONFIRMATION_AND_RISK_ACK_REQUIRED")
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise Conflict("QUEST_ARTIFACT_HASH_REQUIRED")
    with store.connect() as c:
        store.check(c, pid, revision)
        workflow = store.row(c, "workflows", workflow_id, pid)
        if workflow["type"] != "QUEST_CAPTURE":
            raise KeyError("QUEST_CAPTURE_NOT_FOUND")
        payload = json.loads(workflow["payload"])
        evidence = payload.get("adaptive_evidence")
        observation = payload.get("provisional_observations")
        if (
            payload.get("supplement_asset_id") or not evidence or not observation
            or observation["sha256"] != digest or observation["point_count"] < 10
            or evidence["independent_views"] < 2 or evidence["supported_points"] < observation["point_count"]
        ):
            raise Conflict("QUEST_SUPPLEMENT_NOT_READY")
        source = store.row(c, "assets", payload["scan_asset_id"], pid)
        if source["sha256"] != payload["scan_sha256"]:
            raise Conflict("QUEST_SOURCE_SCAN_CHANGED")
        calibration = c.execute(
            "SELECT scale,reference_id FROM calibrations WHERE project_id=? AND asset_id=?", (pid, source["id"])
        ).fetchone()
        if calibration is None or (
            calibration["scale"] != evidence["source_scale"]
            or calibration["reference_id"] != evidence["calibration_reference"]
        ):
            raise Conflict("QUEST_SUPPLEMENT_CALIBRATION_CHANGED")
        artifact = store.row(c, "artifacts", observation["artifact_id"], pid)
        if artifact["sha256"] != digest or artifact["kind"] != "QUEST_REVIEW_ONLY_OBSERVATIONS":
            raise Conflict("QUEST_OBSERVATION_ARTIFACT_CHANGED")
        original_bytes = store.read_checked(pid, source["relative_path"], source["sha256"])
        points = parse_provisional_ply(store.read_checked(pid, artifact["relative_path"], digest))
    if len(points) != observation["point_count"]:
        raise Conflict("QUEST_OBSERVATION_COUNT_MISMATCH")

    with tempfile.TemporaryDirectory(prefix="scan2cad-quest-supplement-") as directory:
        original_path = Path(directory) / f"source.{source['kind']}"
        original_path.write_bytes(original_bytes)
        normalized = normalize_scan_points(
            load_scan(original_path, source["kind"]),
            scale_mm_per_source_unit=calibration["scale"],
        )
        original = normalized.canonical_mm_points
        if original is None:
            raise Conflict("QUEST_SUPPLEMENT_SOURCE_REQUIRED")
        distance, _ = cKDTree(original).query(points)
        points = points[distance >= 2.8]
        if len(points) < 10:
            raise Conflict("QUEST_SUPPLEMENT_NO_NOVEL_POINTS")
        if len(original) + len(points) > MAX_POINTS:
            raise Conflict("QUEST_SUPPLEMENT_POINT_LIMIT")
        output = Path(directory) / "supplement.ply"
        write_binary_ply(
            output, np.vstack((original, points)), double_precision=True,
            comments=[
                f"scan2cad_quest_source_sha256 {source['sha256']}",
                f"scan2cad_quest_observations_sha256 {digest}",
                "scan2cad_quest_status CAD_INPUT_REVIEW_REQUIRED",
            ],
        )
        data = output.read_bytes()

    asset_id = ident("asset")
    relative = f"raw/{asset_id}.ply"
    name = f"{Path(source['original_name']).stem[:72]}-quest-r{revision + 1}.ply"
    published = False
    try:
        with store.transaction() as c:
            store.check(c, pid, revision)
            asset_sha = store.publish(pid, relative, data)
            published = True
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (asset_id, pid, "ply", relative, asset_sha, name, utc()),
            )
            # Coordinates inherit the original millimetre frame. This scale
            # entry records units, not an independent measurement of Quest data.
            c.execute(
                "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                (asset_id, pid, 1.0, SUPPLEMENT_UNITS_REFERENCE, utc()),
            )
            payload["supplement_asset_id"] = asset_id
            c.execute(
                "UPDATE workflows SET payload=?,updated_at=? WHERE id=? AND project_id=?",
                (json.dumps(payload, sort_keys=True, allow_nan=False), utc(), workflow_id, pid),
            )
            new_revision = store.bump(c, pid, revision)
            store.event(c, pid, "QUEST_SUPPLEMENT_PREPARED", {
                "workflow_id": workflow_id, "asset_id": asset_id,
                "source_asset_id": source["id"], "source_sha256": source["sha256"],
                "observations_sha256": digest, "original_points": len(original), "added_points": len(points),
                "source_scale": calibration["scale"], "metrology_certified": False,
            })
    except BaseException:
        if published:
            store.path(pid, relative).unlink(missing_ok=True)
        raise
    return {
        "revision": new_revision, "asset_id": asset_id, "source_asset_id": source["id"],
        "added_points": len(points), "status": "CAD_INPUT_REVIEW_REQUIRED",
        "original_scan_preserved": True, "metrology_certified": False, "cad_export_allowed": False,
    }
