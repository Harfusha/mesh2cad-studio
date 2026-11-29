from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path
from typing import Any

from ..importers import load_scan
from ..store import Conflict, Corrupt, Store, ident, utc


def candidate_to_scan(
    store: Store,
    project_id: str,
    candidate_id: str,
    expected_revision: int,
) -> dict[str, Any]:
    """Create a provenance-bound derived mesh; it is not a new physical scan."""
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        rows = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind IN ('model.step','model.stl','lineage.json')",
            (project_id, candidate_id),
        ).fetchall()
    artifacts = {row["kind"]: dict(row) for row in rows}
    if "model.step" not in artifacts or "model.stl" not in artifacts:
        return {"status": "NOT_FOUND", "candidate_created": False}
    try:
        validation = _validate_cleaning_candidate(store, project_id, candidate_id)
        if validation.get("status") not in ("VALID", "OPEN_SURFACE"):
            return {
                "status": "NEEDS_REVIEW",
                "reason": "INVALID_CANDIDATE",
                "candidate_created": False,
            }
        raw = store.read_checked(
            project_id,
            artifacts["model.stl"]["relative_path"],
            artifacts["model.stl"]["sha256"],
        )
        with tempfile.TemporaryDirectory(prefix="scan2cad-derived-check-") as tmp:
            path = Path(tmp) / "candidate.stl"
            path.write_bytes(raw)
            points = load_scan(path, "stl")
            if not len(points):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "EMPTY_DERIVED_MESH",
                    "candidate_created": False,
                }
        unknown = [{"reason": "SOURCE_COVERAGE_UNKNOWN"}]
        if "lineage.json" in artifacts:
            blob = store.read_checked(
                project_id,
                artifacts["lineage.json"]["relative_path"],
                artifacts["lineage.json"]["sha256"],
            )
            if len(blob) > 1_000_000:
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "LINEAGE_TOO_LARGE",
                    "candidate_created": False,
                }
            lineage = json.loads(blob)
            if (
                not isinstance(lineage, dict)
                or (
                    lineage.get("candidate_id") is not None
                    and lineage["candidate_id"] != candidate_id
                )
                or (
                    "unknown_regions" in lineage
                    and (
                        not isinstance(lineage["unknown_regions"], list)
                        or any(
                            not isinstance(region, dict)
                            for region in lineage["unknown_regions"]
                        )
                    )
                )
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "INVALID_LINEAGE",
                    "candidate_created": False,
                }
            unknown = lineage.get("unknown_regions", unknown)
        evidence = {
            "method": "DERIVED_CAD",
            "source_candidate_id": candidate_id,
            "source_step_sha256": artifacts["model.step"]["sha256"],
            "source_stl_sha256": artifacts["model.stl"]["sha256"],
            "unknown_regions": unknown,
            "uncertainty": "UNKNOWN",
            "physical_measurement": False,
            "unit_basis": "CAD_EXPORT_MM",
            "validation_status": validation["status"],
        }
        asset_id = ident("asset")
        relative = f"raw/{asset_id}.stl"
        published = False
        try:
            with store.transaction() as c:
                store.check(c, project_id, expected_revision)
                existing = c.execute(
                    "SELECT payload FROM events WHERE project_id=? AND type='CAD_DERIVED_ASSET_CREATED' AND json_extract(payload,'$.source_candidate_id')=? ORDER BY sequence DESC LIMIT 1",
                    (project_id, candidate_id),
                ).fetchone()
                if existing:
                    prior = json.loads(existing["payload"])
                    if (
                        prior.get("source_stl_sha256") != evidence["source_stl_sha256"]
                        or prior.get("source_step_sha256")
                        != evidence["source_step_sha256"]
                    ):
                        return {
                            "status": "NEEDS_REVIEW",
                            "reason": "CANDIDATE_CHANGED",
                            "candidate_created": False,
                        }
                    previous = store.row(c, "assets", prior["asset_id"], project_id)
                    existing_data = store.read_checked(
                        project_id, previous["relative_path"], previous["sha256"]
                    )
                    cal = c.execute(
                        "SELECT scale,evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
                        (project_id, prior["asset_id"]),
                    ).fetchone()
                    if (
                        previous["sha256"] != evidence["source_stl_sha256"]
                        or existing_data != raw
                        or cal is None
                        or cal["scale"] != 1.0
                        or json.loads(cal["evidence_json"]) != evidence
                    ):
                        return {
                            "status": "NEEDS_REVIEW",
                            "reason": "DERIVED_SOURCE_CHANGED",
                            "candidate_created": False,
                        }
                    return {
                        "status": "ALREADY_EXISTS",
                        "project_id": project_id,
                        "asset_id": prior["asset_id"],
                        "revision": expected_revision,
                        "source_kind": "DERIVED_CAD",
                        "unknown_regions": unknown,
                    }
                digest = store.publish(project_id, relative, raw)
                published = True
                c.execute(
                    "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                    (
                        asset_id,
                        project_id,
                        "stl",
                        relative,
                        digest,
                        "Model pro další úpravu.stl",
                        utc(),
                    ),
                )
                c.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                    (
                        asset_id,
                        project_id,
                        1.0,
                        "CAD_EXPORT_MM",
                        utc(),
                        json.dumps(evidence, sort_keys=True, allow_nan=False),
                    ),
                )
                revision = store.bump(c, project_id, expected_revision)
                store.event(
                    c,
                    project_id,
                    "CAD_DERIVED_ASSET_CREATED",
                    {
                        "asset_id": asset_id,
                        "source_candidate_id": candidate_id,
                        "source_step_sha256": evidence["source_step_sha256"],
                        "source_stl_sha256": evidence["source_stl_sha256"],
                    },
                )
        except BaseException:
            if published:
                store.path(project_id, relative).unlink(missing_ok=True)
            raise
        return {
            "status": "CREATED",
            "project_id": project_id,
            "asset_id": asset_id,
            "revision": revision,
            "source_kind": "DERIVED_CAD",
            "source_candidate_id": candidate_id,
            "unknown_regions": unknown,
            "validation": validation,
            "message": "Odvozený model není nové měření; neznámé oblasti zůstávají neznámé.",
        }
    except Conflict:
        raise
    except (Corrupt, KeyError, ValueError, OSError) as exc:
        return {
            "status": "NEEDS_REVIEW",
            "reason": str(exc),
            "candidate_created": False,
        }


def _validate_cleaning_candidate(
    store: Store, project_id: str, candidate_id: str
) -> dict[str, Any]:
    import io
    import json
    import trimesh

    with store.connect() as c:
        rows = c.execute(
            "SELECT kind,relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind IN ('model.step','model.stl','validation.json')",
            (project_id, candidate_id),
        ).fetchall()
    artifacts = {row["kind"]: row for row in rows}
    step_row = artifacts.get("model.step")
    if step_row is None:
        return {"status": "INVALID", "reason": "STEP_ARTIFACT_MISSING"}
    validation_row = artifacts.get("validation.json")
    if validation_row is not None:
        try:
            stored_validation = json.loads(
                store.read_checked(
                    project_id,
                    validation_row["relative_path"],
                    validation_row["sha256"],
                )
            )
        except (ValueError, OSError, TypeError):
            return {
                "status": "INVALID",
                "reason": "CANDIDATE_VALIDATION_METADATA_INVALID",
            }
        if stored_validation.get("surface_representation") == "TESSELLATED_AP242":
            from ..tessellated_step import (
                TessellatedStepError,
                validate_tessellated_step,
            )

            stl_row = artifacts.get("model.stl")
            if (
                stl_row is None
                or stored_validation.get("validation_kind")
                != "TESSELLATED_EXCHANGE_FORMAT"
            ):
                return {
                    "status": "INVALID",
                    "reason": "TESSELLATED_CANDIDATE_ARTIFACTS_MISSING",
                    "step_roundtrip_valid": False,
                    "solid_count": 0,
                }
            geometry_match = stored_validation.get("step_geometry_match")
            if (
                hasattr(store, "verify_checked")
                and stored_validation.get("status") == "OPEN_SURFACE"
                and stored_validation.get("step_roundtrip_valid") is True
                and isinstance(geometry_match, dict)
                and geometry_match.get("matches") is True
                and geometry_match.get("representation") == "TESSELLATED_AP242"
                and geometry_match.get("solid_count") == 0
                and isinstance(geometry_match.get("triangle_count"), int)
                and geometry_match["triangle_count"] > 0
                and isinstance(geometry_match.get("vertex_count"), int)
                and geometry_match["vertex_count"] > 0
                and isinstance(
                    geometry_match.get("max_roundtrip_deviation_mm"), (float, int)
                )
                and math.isfinite(geometry_match["max_roundtrip_deviation_mm"])
                and geometry_match["max_roundtrip_deviation_mm"] >= 0
            ):
                try:
                    store.verify_checked(
                        project_id, step_row["relative_path"], step_row["sha256"]
                    )
                    store.verify_checked(
                        project_id, stl_row["relative_path"], stl_row["sha256"]
                    )
                except (ValueError, OSError, TypeError) as exc:
                    return {
                        "status": "INVALID",
                        "reason": str(exc)[:120],
                        "step_roundtrip_valid": False,
                        "surface_representation": "TESSELLATED_AP242",
                        "solid_count": 0,
                        "certified": False,
                    }
                return {
                    "status": "OPEN_SURFACE",
                    "validation_kind": "TESSELLATED_EXCHANGE_FORMAT",
                    "surface_representation": "TESSELLATED_AP242",
                    "step_roundtrip_valid": True,
                    "step_geometry_match": geometry_match,
                    "brep_valid": None,
                    "solid_count": 0,
                    "volume_mm3": None,
                    "unknown_regions": stored_validation.get("unknown_regions", []),
                    "certified": False,
                    "note": geometry_match.get("note")
                    or "AP242 trojúhelníková plocha; nejde o parametrický B-Rep ani uzavřené těleso.",
                }
            try:
                step_raw = store.read_checked(
                    project_id, step_row["relative_path"], step_row["sha256"]
                )
                stl_raw = store.read_checked(
                    project_id, stl_row["relative_path"], stl_row["sha256"]
                )
                mesh = trimesh.load(
                    io.BytesIO(stl_raw), file_type="stl", force="mesh", process=True
                )
                if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
                    return {
                        "status": "INVALID",
                        "reason": "TESSELLATED_CANDIDATE_MESH_INVALID",
                        "step_roundtrip_valid": False,
                        "solid_count": 0,
                    }
                with tempfile.TemporaryDirectory(
                    prefix="scan2cad-validate-tessellated-"
                ) as tmp:
                    checked = Path(tmp) / "checked.step"
                    checked.write_bytes(step_raw)
                    report = validate_tessellated_step(
                        checked, mesh.vertices, mesh.faces
                    )
                return {
                    "status": "OPEN_SURFACE",
                    "validation_kind": "TESSELLATED_EXCHANGE_FORMAT",
                    "surface_representation": "TESSELLATED_AP242",
                    "step_roundtrip_valid": True,
                    "step_geometry_match": report,
                    "brep_valid": None,
                    "solid_count": 0,
                    "volume_mm3": None,
                    "unknown_regions": stored_validation.get("unknown_regions", []),
                    "certified": False,
                    "note": report["note"],
                }
            except TessellatedStepError as exc:
                return {
                    "status": "INVALID",
                    "reason": str(exc),
                    "step_roundtrip_valid": False,
                    "surface_representation": "TESSELLATED_AP242",
                    "solid_count": 0,
                    "certified": False,
                }
            except (ValueError, OSError, TypeError, ImportError) as exc:
                return {
                    "status": "INVALID",
                    "reason": "TESSELLATED_STEP_VALIDATION_FAILED",
                    "detail": str(exc)[:200],
                    "step_roundtrip_valid": False,
                    "surface_representation": "TESSELLATED_AP242",
                    "solid_count": 0,
                    "certified": False,
                }
    raw = store.read_checked(project_id, step_row["relative_path"], step_row["sha256"])
    import cadquery as cq

    with tempfile.TemporaryDirectory(prefix="scan2cad-validate-") as tmp:
        checked = Path(tmp) / "checked.step"
        checked.write_bytes(raw)
        shape = cq.importers.importStep(str(checked)).val()
        valid = bool(shape.isValid())
        solid_shapes = shape.Solids()
        solids = len(solid_shapes)
        volume = float(shape.Volume()) if solids else None
        pure_solid = (
            valid
            and solids == 1
            and len(shape.Faces()) == len(solid_shapes[0].Faces())
            and math.isfinite(volume)
            and volume > 0
        )
    return {
        "status": "VALID"
        if pure_solid
        else (
            "OPEN_SURFACE"
            if valid and solids == 0 and bool(shape.Faces())
            else "INVALID"
        ),
        "brep_valid": valid,
        "step_roundtrip_valid": valid,
        "solid_count": solids,
        "volume_mm3": volume if pure_solid else None,
        "certified": False,
    }
