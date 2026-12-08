"""Shared validation and confirmation of stored CAD candidates."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
from pathlib import Path
from typing import Any, Mapping, cast

from ..compiler_candidate import (
    COMPILER_ENGINES,
    checked_compiler_lineage_from_store,
    compiler_origin_recorded,
)
from ..contracts import ReconstructionAssessmentPayload
from ..result_quality import (
    build_reconstruction_assessment_from_validation,
    confirm_reconstruction_assessment,
)
from ..store import Conflict, Store


def candidate_validation_response(
    store: Store,
    project_id: str,
    candidate_id: str,
    validation: dict[str, Any],
    *,
    candidate_sha256: str | None = None,
    lineage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bind a fresh geometry check to the exact stored candidate and source."""
    if not isinstance(validation, dict):
        validation = {"status": "INVALID", "reason": "INVALID_CANDIDATE_VALIDATION"}

    if not isinstance(lineage, dict):
        with store.connect() as c:
            lineage_row = c.execute(
                "SELECT relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='lineage.json'",
                (project_id, candidate_id),
            ).fetchone()
        if lineage_row is not None:
            try:
                lineage = json.loads(
                    store.read_checked(
                        project_id, lineage_row["relative_path"], lineage_row["sha256"]
                    )
                )
            except (ValueError, OSError, TypeError, KeyError, IndexError):
                lineage = None

    if compiler_origin_recorded(store, project_id, candidate_id) or (
        isinstance(lineage, dict)
        and (
            "artifact_sha256" in lineage
            or isinstance(lineage.get("engine"), str)
            and lineage["engine"] in COMPILER_ENGINES
        )
    ):
        # Compiler provenance cannot gain scan evidence or approval through a
        # separate validation/confirmation entry point, including MCP.
        lineage = checked_compiler_lineage_from_store(store, project_id, candidate_id)

    with store.connect() as c:
        step_row = c.execute(
            "SELECT relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.step'",
            (project_id, candidate_id),
        ).fetchone()
    if step_row is not None:
        try:
            stored_step_sha256 = step_row["sha256"]
            step_relative_path = step_row["relative_path"]
        except (KeyError, IndexError, TypeError):
            candidate_sha256 = None
        else:
            if candidate_sha256 not in (None, stored_step_sha256):
                candidate_sha256 = None
            else:
                candidate_sha256 = stored_step_sha256
                try:
                    store.verify_checked(
                        project_id, step_relative_path, candidate_sha256
                    )
                except (
                    AttributeError,
                    ValueError,
                    OSError,
                    TypeError,
                    KeyError,
                    IndexError,
                ):
                    candidate_sha256 = None
    else:
        candidate_sha256 = None

    source_asset_id = (
        lineage.get("source_asset_id") if isinstance(lineage, dict) else None
    )
    source_sha256 = lineage.get("source_sha256") if isinstance(lineage, dict) else None
    assessment = None
    if (
        isinstance(source_asset_id, str)
        and source_asset_id
        and isinstance(source_sha256, str)
        and len(source_sha256) == 64
        and isinstance(candidate_sha256, str)
        and len(candidate_sha256) == 64
        and isinstance(lineage, dict)
        and (lineage.get("candidate_id") in (None, candidate_id))
    ):
        try:
            assessment = build_reconstruction_assessment_from_validation(
                validation,
                source_asset_id=source_asset_id,
                source_sha256=source_sha256,
                candidate_id=candidate_id,
                candidate_sha256=candidate_sha256,
                reported_surface=lineage.get("engine")
                == "VERIFIED_SOURCE_OPEN_SURFACE",
            )
        except (ValueError, TypeError):
            assessment = None

    if assessment is not None:
        confirmation_event_type = f"CAD_CANDIDATE_CONFIRMED:{candidate_id}"
        try:
            with store.connect() as c:
                event_row = c.execute(
                    "SELECT payload FROM events WHERE project_id=? AND type=? ORDER BY sequence DESC LIMIT 1",
                    (project_id, confirmation_event_type),
                ).fetchone()
            event = json.loads(event_row["payload"]) if event_row is not None else None
            if (
                isinstance(event, dict)
                and event.get("candidate_id") == candidate_id
                and event.get("candidate_sha256") == assessment["candidate_sha256"]
                and event.get("source_asset_id") == assessment["source_asset_id"]
                and event.get("source_sha256") == assessment["source_sha256"]
                and event.get("assessment_fingerprint")
                == _candidate_assessment_fingerprint(validation, assessment)
            ):
                assessment = confirm_reconstruction_assessment(assessment)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass

    return {
        **validation,
        "result_assessment": assessment,
        "assessment_status": "AVAILABLE"
        if assessment is not None
        else "PROVENANCE_INCOMPLETE",
    }


def _candidate_assessment_fingerprint(
    validation: Mapping[str, Any], assessment: Mapping[str, Any]
) -> str:
    """Hash geometry truth and validator identity, excluding user confirmation."""
    validator_identity = {
        key: validation.get(key)
        for key in (
            "status",
            "validation_method",
            "validation_engine",
            "occt_version",
            "surface_representation",
        )
        if isinstance(validation.get(key), str)
    }
    payload = {
        "assessment": {
            key: value for key, value in assessment.items() if key != "user_confirmed"
        },
        "validator_identity": validator_identity,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def confirm_candidate(
    store: Store,
    project_id: str,
    candidate_id: str,
    *,
    expected_revision: int,
    candidate_sha256: str,
    validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist consent for the exact current candidate and validated solid state."""
    if type(expected_revision) is not int or expected_revision < 0:
        raise Conflict("INVALID_PROJECT_REVISION")
    if not isinstance(candidate_sha256, str) or len(candidate_sha256) != 64:
        raise Conflict("CANDIDATE_HASH_MISMATCH")
    with store.connect() as c:
        step_row = c.execute(
            "SELECT sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.step'",
            (project_id, candidate_id),
        ).fetchone()
    if step_row is None or step_row["sha256"] != candidate_sha256:
        raise Conflict("CANDIDATE_HASH_MISMATCH")
    if validation is None:
        validation = validate_candidate_geometry(store, project_id, candidate_id)
    response = candidate_validation_response(
        store,
        project_id,
        candidate_id,
        validation,
        candidate_sha256=candidate_sha256,
    )
    assessment = response.get("result_assessment")
    if not isinstance(assessment, dict):
        raise Conflict("CANDIDATE_ASSESSMENT_UNAVAILABLE")
    if assessment.get("candidate_sha256") != candidate_sha256:
        raise Conflict("CANDIDATE_HASH_MISMATCH")
    if (
        assessment.get("geometry_status") != "VALID_BREP"
        or assessment.get("validation_status") != "VALID"
        or assessment.get("transport_status") != "STEP_ROUNDTRIP_VALID"
    ):
        raise Conflict("CANDIDATE_NOT_APPROVABLE")

    fingerprint = _candidate_assessment_fingerprint(validation, assessment)
    event_type = f"CAD_CANDIDATE_CONFIRMED:{candidate_id}"
    detail = {
        "candidate_id": candidate_id,
        "candidate_sha256": assessment["candidate_sha256"],
        "source_asset_id": assessment["source_asset_id"],
        "source_sha256": assessment["source_sha256"],
        "assessment_fingerprint": fingerprint,
        "expected_revision": expected_revision,
    }
    with store.transaction() as c:
        project = store.check(c, project_id, expected_revision)
        step_row = c.execute(
            "SELECT relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.step'",
            (project_id, candidate_id),
        ).fetchone()
        if step_row is None or step_row["sha256"] != candidate_sha256:
            raise Conflict("CANDIDATE_HASH_MISMATCH")
        try:
            store.verify_checked(
                project_id, step_row["relative_path"], candidate_sha256
            )
        except (
            AttributeError,
            ValueError,
            OSError,
            TypeError,
            KeyError,
            IndexError,
        ) as exc:
            raise Conflict("CANDIDATE_HASH_MISMATCH") from exc
        store.event(c, project_id, event_type, detail)
        revision = store.bump(c, project_id, project["revision"])

    confirmed = candidate_validation_response(
        store,
        project_id,
        candidate_id,
        validation,
        candidate_sha256=candidate_sha256,
    )
    confirmed_assessment = confirmed.get("result_assessment")
    if (
        not isinstance(confirmed_assessment, dict)
        or confirmed_assessment.get("user_confirmed") is not True
    ):
        raise Conflict("CANDIDATE_CONFIRMATION_NOT_PERSISTED")
    return {**confirmed, "revision": revision}


def validate_candidate_geometry(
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
        shape = cast(cq.Shape, cq.importers.importStep(str(checked)).val())
        valid = bool(shape.isValid())
        solid_shapes = shape.Solids()
        solids = len(solid_shapes)
        volume = float(shape.Volume()) if solids else None
        pure_solid = (
            valid
            and solids == 1
            and len(shape.Faces()) == len(solid_shapes[0].Faces())
            and volume is not None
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
