"""Scan2CAD Studio MCP Server — implements Master Spec v10.0 §33.2 tools.

Provides local-first tool exposure for OpenCode, Antigravity, and MCP clients
to inspect scans, fit primitives, parameterize CAD, and run validated rebuilds.
"""

from __future__ import annotations
import argparse, hashlib, json, math, os, secrets, sqlite3, sys
import logging
from collections.abc import Callable
from typing import Any, Literal, Never, ParamSpec, TypeVar, cast, overload
import tempfile, subprocess
from pathlib import Path
import numpy as np
from numpy.typing import NDArray
from pydantic import ValidationError

from mcp.server.fastmcp import FastMCP, Image
from scan2cad_recovery.store import Conflict, Corrupt, Store, ident, utc
from scan2cad_recovery.data_paths import default_data_dir, resolve_data_dir
from scan2cad_recovery.store_schema import migrate_project_store
from scan2cad_recovery.workflow_attempt_lock import (
    WorkflowAttemptBusy,
    WorkflowAttemptLock,
)
from scan2cad_recovery.cleaning_proposal import (
    cleaning_proposal_sha256,
    validate_cleaning_confirmation,
)

_P = ParamSpec("_P")
_R = TypeVar("_R")

from scan2cad_recovery.importers import (
    MAX_BYTES,
    ScanError,
    file_sha256,
    load_scan,
    scan_intake_metadata,
)
from scan2cad_recovery.path_policy import (
    create_directory_confined,
    open_confined,
    resolve_approved_path,
)
from scan2cad_recovery.upload_guard import UploadRejected, validate_scan_signature
from scan2cad_recovery.reference_photos import (
    ReferencePhotoError,
    inspect_reference_photo,
)
from scan2cad_recovery.candidate_comparison import annotate_candidate_geometry
from scan2cad_recovery.candidate_change import CandidateChangeService
from scan2cad_recovery.compiler_candidate import with_compiler_lineage
from scan2cad_recovery.scale_metadata import (
    detect_declared_units_file,
    reference_is_estimated,
)
from scan2cad_recovery.scale_transfer import SCAN_KINDS, confirmed_scan_scale_source
from scan2cad_recovery.frame_registration import (
    RegistrationError,
    propose_automatic_frame,
    registered_document,
    rigid_matrix,
)
from scan2cad_recovery.multiscan_workflow import (
    propose_multiscan,
    multiscan_asset_provenance,
    multiscan_status as _multiscan_status,
    multiscan_preview as _multiscan_preview,
    multiscan_adjust as _multiscan_adjust,
    confirm_multiscan,
)
from scan2cad_recovery.geometry import plate_proposal
from scan2cad_recovery.sleeve_geometry import sleeve_proposal

try:
    from scan2cad_recovery.cad_worker import build, build_sleeve, BuildError

    CAD_BUILD_AVAILABLE = True
except ModuleNotFoundError as exc:
    if exc.name != "cadquery":
        raise
    CAD_BUILD_AVAILABLE = False

    class BuildError(RuntimeError):  # type: ignore[no-redef]
        pass

    def _cadquery_unavailable(*_args: Any, **_kwargs: Any) -> Never:
        raise BuildError("CADQUERY_UNAVAILABLE")

    build = build_sleeve = _cadquery_unavailable
from scan2cad_recovery.contracts import WorkflowCreateRequest
from scan2cad_recovery.result_quality import build_reconstruction_assessment_from_validation
from scan2cad_recovery.orchestrator import WorkflowContext, choose_next_action
from scan2cad_recovery.worker_environment import sanitized_worker_environment
from scan2cad_recovery.mcp_preview import bound_mcp_preview
from scan2cad_recovery.runtime_identity import runtime_identity
from scan2cad_recovery.services.candidate_source_service import candidate_to_scan
from scan2cad_recovery.services.candidate_validation_service import (
    candidate_validation_response,
    confirm_candidate,
    validate_candidate_geometry,
)

mcp = FastMCP(
    "scan2cad-studio",
    instructions=(
        "Call scan2cad_server_status to confirm the active server build and available capabilities. "
        "For an explicitly requested first model, call scan_to_cad directly; this invocation approves a reviewable draft, not its final use. "
        "Resume by project_id, asset_id, and expected revision. Ask separately only for missing physical scale or a consequential edit. "
        "When scan_to_cad returns SURFACE_TOPOLOGY_REQUIRED, use its persisted question_id/workflow_id; resolve one typed answer and continue the same workflow at RESUME_SCAN_TO_CAD. ADD_SCAN requires a calibrated, confirmed registration merge in this project that includes every source scan already in the workflow. An intentional open-boundary answer produces an open-surface candidate, never a closed solid. Known dimensions become review-only constraints; they never change calibrated geometry automatically. "
        "Use project_list and project_get_context when IDs are unknown. Never infer physical scale from photos or approximate dimensions; ask one focused question. "
        "Read photos with project_read_reference_photo for visual context. For visible text markings, call project_inspect_reference_photo_markings; its local vision output is review-only and never calibrates scale or changes CAD. Photo analysis stays explicit: annotate visible regions and add scan-photo ties with project_annotate_reference_photo, inspect them with project_list_photo_annotations, then use project_estimate_photo_camera_pose to propose a review-only camera pose from checked, calibrated assets. For an explicitly requested overlay, call project_photo_region_projection; inspect visible, occluded, and unknown regions. It never changes geometry or calibrates scale. "
        "Use scan_boundary_preview to inspect open mesh edges before scale is known; its points are a sample, not reconstructed surface. "
        "Use cad_copilot_propose or cad_repair_propose for edits, then get user confirmation before cad_rebuild. Preserve earlier candidates. "
        "Fixture and symmetry tools return proposals: review confidence and unknown regions, ask only when needed, then resume by proposal/question ID. "
        "For uncertain multi-scan alignment, preserve workflow_id, ask the returned question, apply only user-directed rigid adjustments with multiscan_adjust, and confirm only when needs_user_input is false. "
        "Validate with cad_validate before returning exact STEP artifact paths. Call cad_confirm only after the user explicitly approves the freshly validated B-Rep hash; this does not certify manufacturing suitability. Label estimates as estimates; never claim certification."
    ),
)

_logger = logging.getLogger(__name__)

_SERVER_IDENTITY = runtime_identity(Path(__file__))

_MCP_CAPABILITY_TOOLSETS = {
    "project_management": ("project_list", "project_get_context", "project_get_events"),
    "scan_import": ("scan_import", "project_add_scan"),
    "scale_questions": (
        "scan_set_scale",
        "scan_share_scale",
        "question_get_pending",
        "question_resolve",
    ),
    "scan_assessment": ("scan_assess",),
    "scan_reconstruction": (
        "scan_to_cad",
        "reconstruct_arbitrary_object",
        "smart_gpu_reconstruct_scan",
    ),
    "multi_scan_registration": (
        "multiscan_propose",
        "multiscan_preview",
        "multiscan_status",
        "multiscan_adjust",
        "multiscan_confirm",
    ),
    "fixture_removal": (
        "fixture_removal_propose",
        "manual_fixture_cut_suggest",
        "manual_fixture_cut_propose",
        "manual_fixture_region_propose",
    ),
    "symmetry_repair_proposals": ("symmetry_repair_propose",),
    "reference_photos": (
        "project_add_reference_photo",
        "project_read_reference_photo",
        "project_list_reference_photos",
        "project_inspect_reference_photo_markings",
        "project_annotate_reference_photo",
        "project_list_photo_annotations",
        "project_estimate_photo_camera_pose",
        "project_photo_region_projection",
    ),
    "geometry_observations": (
        "project_list_observations",
        "geometry_inspect_region",
        "geometry_fit_plane",
        "geometry_fit_cylinder",
        "geometry_fit_sphere",
        "geometry_compare_pointcloud_deviation",
        "metrology_evaluate_gdt",
        "cad_autotune_parameters",
        "cad_detect_symmetry_and_patterns",
        "cad_extract_section_sketch",
        "geometry_measure_distance",
        "scan_boundary_preview",
    ),
    "frame_registration": ("frame_get", "frame_propose_alignment", "frame_register"),
    "scan_cleaning_review": (
        "scan_cleaning_status",
        "scan_cleaning_resume",
        "scan_cleaning_confirm",
        "scan_cleaning_outliers_preview",
    ),
    "candidate_validation": ("cad_validate", "cad_confirm"),
    "candidate_edits": (
        "cad_copilot_propose",
        "cad_repair_propose",
        "cad_change_preview",
        "cad_change_confirm",
        "cad_change_reject",
        "cad_get_parameters",
        "cad_rebuild",
        "cad_list_candidates",
        "cad_compile_ir",
        "cad_candidate_to_scan",
    ),
    "candidate_export": (
        "cad_get_artifact",
        "cad_export_bundle",
        "cad_export_dxf",
        "cad_export_metrology_report",
    ),
    "constraints": (
        "project_add_constraint",
        "project_list_constraints",
        "constraint_solve",
    ),
    "workflow_resume": (
        "workflow_create",
        "workflow_get_status",
        "workflow_resume",
        "workflow_pause",
        "workflow_cancel",
    ),
    "adaptive_reconstruction": (
        "adaptive_workflow_start",
        "adaptive_workflow_status",
        "adaptive_workflow_resolve",
        "adaptive_workflow_resume",
    ),
}


@mcp.tool()
def scan2cad_server_status() -> dict[str, Any]:
    """Report MCP build identity and release manifest so clients can detect stale server processes."""
    from scan2cad_recovery.release_manifest import get_release_manifest

    manifest = get_release_manifest()
    return {
        **_SERVER_IDENTITY,
        "product_version": manifest["product_version"],
        "engine_version": manifest["engine_version"],
        "channel": manifest["channel"],
        "product_status": manifest["product_status"],
        "metrology_status": manifest["metrology_status"],
        "release_manifest": manifest,
        "capabilities": {
            "cad_build": CAD_BUILD_AVAILABLE,
            **{
                capability: all(callable(globals().get(name)) for name in tool_names)
                for capability, tool_names in _MCP_CAPABILITY_TOOLSETS.items()
            },
        },
    }


def _new_smart_gpu_engine() -> Any:
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    return SmartGPUEngine()


def _with_gpu_admission(
    operation: Callable[_P, _R], *args: _P.args, **kwargs: _P.kwargs
) -> _R:
    from scan2cad_recovery.gpu_scheduler import GPUScheduler

    with GPUScheduler.lease_vram(required_vram_mb=2048):
        return operation(*args, **kwargs)


_store_instance: Store | None = None
_data_dir: Path = default_data_dir()


def get_store() -> Store:
    global _store_instance
    if _store_instance is None:
        _store_instance = Store(_data_dir)
    return _store_instance


def _stored_path(store: Store, project_id: str, relative_path: str) -> Path:
    return store.path(project_id, relative_path)


def _approved_local_path(path: str | Path, *, must_exist: bool = True) -> Path | None:
    roots: list[str | Path] = [_data_dir]
    roots.extend(
        Path(item)
        for item in os.environ.get("SCAN2CAD_ALLOWED_FILE_ROOTS", "").split(os.pathsep)
        if item.strip()
    )
    return resolve_approved_path(path, roots, must_exist=must_exist)


def _open_approved_local_file(path: str | Path) -> int | None:
    approved = _approved_local_path(path)
    if approved is None:
        return None
    roots = [_data_dir]
    roots.extend(
        Path(item)
        for item in os.environ.get("SCAN2CAD_ALLOWED_FILE_ROOTS", "").split(os.pathsep)
        if item.strip()
    )
    for root in roots:
        try:
            return open_confined(approved, root, os.O_RDONLY)
        except (OSError, ValueError):
            continue
    return None


def _stage_approved_scan(source: Path, destination: Path) -> int:
    fd = _open_approved_local_file(source)
    if fd is None:
        raise ScanError("UNAPPROVED_LOCAL_PATH")
    size = 0
    created = False
    try:
        with os.fdopen(fd, "rb") as src, destination.open("xb") as dst:
            created = True
            if os.fstat(src.fileno()).st_size > MAX_BYTES:
                raise ScanError("FILE_SIZE_LIMIT")
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ScanError("FILE_SIZE_LIMIT")
                dst.write(chunk)
        if size == 0:
            raise ScanError("EMPTY_SCAN")
        try:
            validate_scan_signature(
                destination, destination.suffix, max_bytes=MAX_BYTES
            )
        except UploadRejected as exc:
            raise ScanError(str(exc)) from exc
        return size
    except Exception:
        if created:
            destination.unlink(missing_ok=True)
        raise


@mcp.tool()
def scan_import(input_path: str, project_name: str = "") -> dict[str, Any]:
    """Import a local PLY, OBJ or STL scan into a new project and report detected scan bounds."""
    source = _approved_local_path(input_path)
    if source is None:
        return {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
    kind = source.suffix.lower().lstrip(".")
    if kind not in ("ply", "obj", "stl"):
        return {"status": "NEEDS_SUPPORTED_FILE", "supported": ["ply", "obj", "stl"]}
    if not source.is_file():
        return {"status": "FILE_NOT_FOUND", "input_path": str(source)}
    try:
        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-import-") as tmp:
            staged = Path(tmp) / ("input." + kind)
            _stage_approved_scan(source, staged)
            points = load_scan(staged, kind)
            if len(points) == 0:
                return {"status": "EMPTY_SCAN"}
            unit_metadata = detect_declared_units_file(staged, kind)
            intake_metadata = scan_intake_metadata(
                staged, kind, point_count=int(len(points)), unit_metadata=unit_metadata
            )
            store = get_store()
            project_id, asset_id = ident("project"), ident("asset")
            name = (project_name or source.stem).strip()[:120] or "Nový projekt"
            relative = f"raw/{asset_id}.{kind}"
            digest = store.publish(project_id, relative, staged)
    except ScanError as exc:
        if str(exc) == "FILE_SIZE_LIMIT":
            return {"status": "FILE_TOO_LARGE", "limit_bytes": MAX_BYTES}
        return {"status": "INVALID_SCAN", "error": str(exc)}
    except Exception as exc:
        return {"status": "INVALID_SCAN", "error": str(exc)}
    try:
        with store.transaction() as c:
            c.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,1,?)",
                (project_id, name, utc()),
            )
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (asset_id, project_id, kind, relative, digest, source.name, utc()),
            )
            if unit_metadata:
                reference = f"{unit_metadata['source']}: {unit_metadata['declaration']}"
                evidence = {
                    "status": "FILE_METADATA",
                    "method": "EXPLICIT_HEADER_UNITS",
                    "scale_mm_per_source_unit": unit_metadata[
                        "scale_mm_per_source_unit"
                    ],
                    "source_coordinate_unit": unit_metadata["unit"],
                    "calibration_reference": reference,
                    "metadata_source": unit_metadata["source"],
                    "uncertainty": {"status": "UNKNOWN"},
                    "warnings": ["FILE_UNIT_DECLARATION_NOT_INDEPENDENTLY_MEASURED"],
                }
                c.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                    (
                        asset_id,
                        project_id,
                        unit_metadata["scale_mm_per_source_unit"],
                        reference,
                        utc(),
                        json.dumps(evidence, sort_keys=True, allow_nan=False),
                    ),
                )
            store.event(
                c,
                project_id,
                "SCAN_IMPORTED",
                {
                    "asset_id": asset_id,
                    "sha256": digest,
                    "point_count": int(len(points)),
                    "intake_metadata": intake_metadata,
                },
            )
            if unit_metadata:
                store.event(
                    c,
                    project_id,
                    "SCALE_FROM_FILE_METADATA",
                    {"asset_id": asset_id, "unit": unit_metadata["unit"]},
                )
    except BaseException:
        store.path(project_id, relative).unlink(missing_ok=True)
        raise
    bounds = np.asarray(points).max(axis=0) - np.asarray(points).min(axis=0)
    return {
        "status": "IMPORTED",
        "project_id": project_id,
        "asset_id": asset_id,
        "source_path": str(store.path(project_id, relative)),
        "revision": 1,
        "point_count": int(len(points)),
        "bounds_source_units": bounds.tolist(),
        "unit_metadata": unit_metadata,
        "units": unit_metadata["unit"] if unit_metadata else "UNKNOWN",
        "intake_metadata": intake_metadata,
        "scale_mm_per_source_unit": unit_metadata["scale_mm_per_source_unit"]
        if unit_metadata
        else None,
        "next_question": None
        if unit_metadata
        else "Jaké jednotky nebo ověřené měřítko tento sken používá? Bez fyzické reference nelze rozměry bezpečně převést na mm.",
    }


@mcp.tool()
def project_add_scan(
    project_id: str, input_path: str, expected_revision: int
) -> dict[str, Any]:
    """Add another local scan to an existing project using revision-checked storage."""
    source = _approved_local_path(input_path)
    if source is None:
        return {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
    kind = source.suffix.lower().lstrip(".")
    if kind not in ("ply", "obj", "stl"):
        return {"status": "NEEDS_SUPPORTED_FILE", "supported": ["ply", "obj", "stl"]}
    if not source.is_file():
        return {"status": "FILE_NOT_FOUND", "input_path": str(source)}
    try:
        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-add-") as tmp:
            staged = Path(tmp) / ("input." + kind)
            _stage_approved_scan(source, staged)
            points = load_scan(staged, kind)
            if len(points) == 0:
                return {"status": "EMPTY_SCAN"}
            unit_metadata = detect_declared_units_file(staged, kind)
            intake_metadata = scan_intake_metadata(
                staged, kind, point_count=int(len(points)), unit_metadata=unit_metadata
            )
            store = get_store()
            with store.connect() as c:
                store.check(c, project_id, expected_revision)
            asset_id = ident("asset")
            relative = f"raw/{asset_id}.{kind}"
            digest = store.publish(project_id, relative, staged)
        try:
            with store.transaction() as c:
                project = store.check(c, project_id, expected_revision)
                c.execute(
                    "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                    (asset_id, project_id, kind, relative, digest, source.name, utc()),
                )
                if unit_metadata:
                    reference = (
                        f"{unit_metadata['source']}: {unit_metadata['declaration']}"
                    )
                    evidence = {
                        "status": "FILE_METADATA",
                        "method": "EXPLICIT_HEADER_UNITS",
                        "scale_mm_per_source_unit": unit_metadata[
                            "scale_mm_per_source_unit"
                        ],
                        "calibration_reference": reference,
                        "metadata_source": unit_metadata["source"],
                        "uncertainty": {"status": "UNKNOWN"},
                        "warnings": [
                            "FILE_UNIT_DECLARATION_NOT_INDEPENDENTLY_MEASURED"
                        ],
                    }
                    c.execute(
                        "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                        (
                            asset_id,
                            project_id,
                            unit_metadata["scale_mm_per_source_unit"],
                            reference,
                            utc(),
                            json.dumps(evidence, sort_keys=True, allow_nan=False),
                        ),
                    )
                revision = store.bump(c, project_id, project["revision"])
                store.event(
                    c,
                    project_id,
                    "SCAN_IMPORTED",
                    {
                        "asset_id": asset_id,
                        "sha256": digest,
                        "point_count": int(len(points)),
                        "added_to_existing_project": True,
                        "intake_metadata": intake_metadata,
                    },
                )
                if unit_metadata:
                    store.event(
                        c,
                        project_id,
                        "SCALE_FROM_FILE_METADATA",
                        {
                            "asset_id": asset_id,
                            "unit": unit_metadata["unit"],
                        },
                    )
        except BaseException:
            store.path(project_id, relative).unlink(missing_ok=True)
            raise
        bounds = np.asarray(points).max(axis=0) - np.asarray(points).min(axis=0)
        return {
            "status": "IMPORTED",
            "project_id": project_id,
            "asset_id": asset_id,
            "source_path": str(store.path(project_id, relative)),
            "revision": revision,
            "point_count": int(len(points)),
            "bounds_source_units": bounds.tolist(),
            "units": unit_metadata["unit"] if unit_metadata else "UNKNOWN",
            "intake_metadata": intake_metadata,
            "unit_metadata": unit_metadata,
            "scale_mm_per_source_unit": unit_metadata["scale_mm_per_source_unit"]
            if unit_metadata
            else None,
            "next_question": None
            if unit_metadata
            else "Jaké ověřené měřítko tento sken používá?",
        }
    except ScanError as exc:
        if str(exc) == "FILE_SIZE_LIMIT":
            return {"status": "FILE_TOO_LARGE", "limit_bytes": MAX_BYTES}
        return {"status": "INVALID_SCAN", "project_id": project_id, "error": str(exc)}
    except (ValueError, OSError, Conflict, Corrupt) as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def multiscan_propose(
    project_id: str, asset_ids: list[str], expected_revision: int
) -> dict[str, Any]:
    """Align several independent scans and persist a reviewable proposal only."""
    try:
        return propose_multiscan(get_store(), project_id, expected_revision, asset_ids)
    except (ValueError, OSError, Conflict, Corrupt) as exc:
        return {"status": "REFUSED", "error": str(exc), "candidate_created": False}


def _bound_multiscan_preview(
    result: dict[str, Any], limit: int = 128
) -> dict[str, Any]:
    """Keep MCP previews inspectable without dumping thousands of coordinates."""
    bounded = dict(result)
    preview = bounded.get("preview")
    if not isinstance(preview, dict):
        return bounded
    preview = dict(preview)
    points = preview.get("display_points")
    if isinstance(points, list) and len(points) > limit:
        source_count = len(points)
        indices = np.linspace(0, source_count - 1, limit, dtype=np.int64)
        preview["display_points"] = [points[int(index)] for index in indices]
        preview["display_point_count_before_compaction"] = source_count
    if isinstance(preview.get("display_points"), list):
        preview["display_point_count"] = len(preview["display_points"])
    bounded["preview"] = preview
    return bounded


@mcp.tool()
def multiscan_status(project_id: str, workflow_id: str) -> dict[str, Any]:
    """Inspect a project-bound proposal with a bounded preview for review."""
    try:
        store = get_store()
        result = _multiscan_status(store, project_id, workflow_id)
        result.pop("transforms", None)
        if result.get("status") == "REVIEW_REQUIRED":
            preview = _multiscan_preview(store, project_id, workflow_id)
            if preview.get("revision") != result.get("revision"):
                raise Conflict("PROJECT_REVISION_CONFLICT")
            result["preview"] = preview.get("preview")
        return _bound_multiscan_preview(result)
    except (ValueError, OSError, Conflict, Corrupt, KeyError) as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def multiscan_preview(
    project_id: str, workflow_id: str, mode: str = "current"
) -> dict[str, Any]:
    """Return the current, source-verified bounded point preview for a pending alignment."""
    try:
        return _bound_multiscan_preview(
            _multiscan_preview(get_store(), project_id, workflow_id, mode=mode)
        )
    except (ValueError, OSError, Conflict, Corrupt, KeyError) as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def multiscan_adjust(
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    asset_id: str,
    rotation_delta_deg: list[float] | None = None,
    translation_delta: list[float] | None = None,
    reset_to_proposal: bool = False,
) -> dict[str, Any]:
    """Apply a user-directed rigid correction to one scan in a pending multi-scan alignment."""
    try:
        result = _multiscan_adjust(
            get_store(),
            project_id,
            workflow_id,
            expected_revision,
            asset_id,
            rotation_delta_deg,
            translation_delta,
            reset_to_proposal=reset_to_proposal,
        )
        return _bound_multiscan_preview(result)
    except (ValueError, OSError, Conflict, Corrupt, KeyError) as exc:
        return {"status": "REFUSED", "error": str(exc), "candidate_created": False}


@mcp.tool()
def multiscan_confirm(
    project_id: str, workflow_id: str, expected_revision: int, confirmed: bool
) -> dict[str, Any]:
    """Create a new observed-points scan only after explicit confirmation."""
    store = get_store()
    try:
        result = confirm_multiscan(
            store, project_id, workflow_id, expected_revision, confirmed
        )
        if result.get("derived_asset_id"):
            result["source_path"] = str(
                store.path(project_id, f"raw/{result['derived_asset_id']}.ply")
            )
        return result
    except (ValueError, OSError, Conflict, Corrupt, KeyError) as exc:
        return {"status": "REFUSED", "error": str(exc), "candidate_created": False}


@mcp.tool()
def project_add_reference_photo(
    project_id: str, input_path: str, expected_revision: int
) -> dict[str, Any]:
    """Attach a bounded JPEG, PNG, or WebP as visual reference; it never calibrates scale."""
    source = _approved_local_path(input_path)
    if source is None:
        return {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
    try:
        metadata = inspect_reference_photo(source)
        store = get_store()
        digest = file_sha256(source).hex()
        with store.connect() as connection:
            existing = connection.execute(
                "SELECT id FROM reference_photos WHERE project_id=? AND sha256=?",
                (project_id, digest),
            ).fetchone()
            project = connection.execute(
                "SELECT revision FROM projects WHERE id=?", (project_id,)
            ).fetchone()
        if project is None:
            return {"status": "NOT_FOUND", "project_id": project_id}
        if existing:
            return {
                "status": "ALREADY_ATTACHED",
                "project_id": project_id,
                "photo_id": existing["id"],
                "revision": int(project["revision"]),
                "scale_calibrated": False,
            }
        photo_id = ident("photo")
        extension = source.suffix.lower().lstrip(".")
        relative = f"reference_photos/{photo_id}.{extension}"
        with store.transaction() as connection:
            project = store.check(connection, project_id, expected_revision)
            digest = store.publish(project_id, relative, source)
            try:
                connection.execute(
                    "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        photo_id,
                        project_id,
                        relative,
                        digest,
                        metadata["original_name"],
                        metadata["media_type"],
                        metadata["width"],
                        metadata["height"],
                        utc(),
                    ),
                )
                revision = store.bump(connection, project_id, project["revision"])
                store.event(
                    connection,
                    project_id,
                    "REFERENCE_PHOTO_ADDED",
                    {
                        "photo_id": photo_id,
                        "media_type": metadata["media_type"],
                        "width": metadata["width"],
                        "height": metadata["height"],
                    },
                )
            except BaseException:
                store.path(project_id, relative).unlink(missing_ok=True)
                raise
        return {
            "status": "ATTACHED",
            "project_id": project_id,
            "photo_id": photo_id,
            "revision": revision,
            "media_type": metadata["media_type"],
            "width": metadata["width"],
            "height": metadata["height"],
            "original_name": metadata["original_name"],
            "scale_calibrated": False,
        }
    except ReferencePhotoError as exc:
        return {"status": str(exc), "project_id": project_id}
    except (ValueError, OSError, Conflict, Corrupt, KeyError) as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def project_list_reference_photos(project_id: str) -> dict[str, Any]:
    """List attached visual references and their project-scoped preview URLs."""
    store = get_store()
    with store.connect() as connection:
        project = connection.execute(
            "SELECT revision FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if not project:
            return {"status": "NOT_FOUND", "project_id": project_id}
        rows = connection.execute(
            "SELECT id,relative_path,original_name,media_type,width,height,created_at FROM reference_photos "
            "WHERE project_id=? ORDER BY created_at,id",
            (project_id,),
        ).fetchall()
    return {
        "status": "OK",
        "project_id": project_id,
        "revision": int(project["revision"]),
        "reference_photo_count": len(rows),
        "photos": [
            {
                "photo_id": row["id"],
                "original_name": row["original_name"],
                "media_type": row["media_type"],
                "width": row["width"],
                "height": row["height"],
                "source_path": str(
                    _stored_path(store, project_id, row["relative_path"])
                ),
                "created_at": row["created_at"],
            }
            for row in rows
        ],
    }


@mcp.tool()
def project_read_reference_photo(project_id: str, photo_id: str) -> Image:
    """Read one verified image from this project as MCP image content for visual review."""
    store = get_store()
    with store.connect() as connection:
        if (
            connection.execute(
                "SELECT 1 FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            is None
        ):
            raise ValueError("PROJECT_NOT_FOUND")
        row = connection.execute(
            "SELECT relative_path,sha256,media_type FROM reference_photos WHERE project_id=? AND id=?",
            (project_id, photo_id),
        ).fetchone()
    if row is None:
        raise ValueError("REFERENCE_PHOTO_NOT_FOUND")
    image_format = {"image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp"}.get(
        row["media_type"]
    )
    if image_format is None:
        raise ValueError("UNSUPPORTED_REFERENCE_PHOTO_TYPE")
    raw = store.read_checked(project_id, row["relative_path"], row["sha256"])
    return Image(data=raw, format=image_format)


@mcp.tool()
def project_inspect_reference_photo_markings(
    project_id: str,
    photo_id: str,
    model_id: str = "minicpm-v-8b-vision-local",
) -> dict[str, Any]:
    """Read visible markings from a hash-verified reference photo; output is review-only."""
    from .visual_marking_inspector import inspect_visual_markings

    store = get_store()
    with store.connect() as connection:
        if (
            connection.execute(
                "SELECT 1 FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            is None
        ):
            raise ValueError("PROJECT_NOT_FOUND")
        row = connection.execute(
            "SELECT relative_path,sha256,original_name FROM reference_photos WHERE project_id=? AND id=?",
            (project_id, photo_id),
        ).fetchone()
    if row is None:
        raise ValueError("REFERENCE_PHOTO_NOT_FOUND")
    raw = store.read_checked(project_id, row["relative_path"], row["sha256"])
    inspection = inspect_visual_markings(
        raw, model_id=model_id, image_name=row["original_name"]
    )
    return {
        "project_id": project_id,
        "photo_id": photo_id,
        "photo_sha256": row["sha256"],
        "inspection": inspection,
        "project_mutated": False,
    }


@mcp.tool()
def project_annotate_reference_photo(
    project_id: str,
    photo_id: str,
    expected_revision: int,
    region_type: str,
    polygon: list[list[float]],
    note: str = "",
    scan_correspondences: list[dict[str, Any]] | None = None,
    asset_id: str | None = None,
) -> dict[str, Any]:
    """Save an image-only polygon and optional explicit 2D-to-scan ties; no pose is inferred."""
    from .photo_annotations import create_photo_annotation

    try:
        result = create_photo_annotation(
            get_store(),
            project_id,
            photo_id,
            expected_revision,
            region_type,
            polygon,
            note,
            scan_correspondences=scan_correspondences,
            asset_id=asset_id,
        )
        return {"status": "ANNOTATED", **result, "geometry_changed": False}
    except Conflict as exc:
        return {"status": "CONFLICT", "error": str(exc)}
    except KeyError as exc:
        return {"status": "NOT_FOUND", "error": str(exc).strip("'")}
    except ValueError as exc:
        return {"status": "REFUSED", "error": str(exc), "geometry_changed": False}
    except Corrupt as exc:
        return {"status": "CONFLICT", "error": str(exc)}


@mcp.tool()
def project_list_photo_annotations(project_id: str, photo_id: str) -> dict[str, Any]:
    """List immutable image-space regions with explicit no-projection status."""
    from .photo_annotations import list_photo_annotations

    try:
        annotations = list_photo_annotations(get_store(), project_id, photo_id)
    except KeyError as exc:
        return {"status": "NOT_FOUND", "error": str(exc).strip("'")}
    return {
        "status": "OK",
        "project_id": project_id,
        "photo_id": photo_id,
        "annotations": annotations,
        "projection_status": "NOT_REGISTERED",
        "geometry_changed": False,
    }


@mcp.tool()
def project_estimate_photo_camera_pose(
    project_id: str,
    photo_id: str,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict[str, Any]:
    """Propose a review-only camera pose from checked ties and an optional confirmed multi-scan registration."""
    from .photo_pose_review import estimate_photo_pose_for_review

    try:
        return estimate_photo_pose_for_review(
            get_store(),
            project_id,
            photo_id,
            expected_revision=expected_revision,
            asset_id=asset_id,
            registration_workflow_id=registration_workflow_id,
        )
    except Conflict as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}
    except KeyError as exc:
        return {
            "status": "NOT_FOUND",
            "error": str(exc).strip("'"),
            "geometry_changed": False,
        }
    except ValueError as exc:
        return {"status": "REFUSED", "error": str(exc), "geometry_changed": False}
    except Corrupt as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}


@mcp.tool()
def project_get_confirmed_photo_camera_pose(
    project_id: str,
    photo_id: str,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict[str, Any]:
    """Return a confirmed photo pose for the current revision; never trust cached IDs."""
    from .photo_pose_review import active_photo_pose_confirmation

    try:
        return active_photo_pose_confirmation(
            get_store(),
            project_id,
            photo_id,
            expected_revision=expected_revision,
            asset_id=asset_id,
            registration_workflow_id=registration_workflow_id,
        )
    except Conflict as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}
    except KeyError as exc:
        return {
            "status": "NOT_FOUND",
            "error": str(exc).strip("'"),
            "geometry_changed": False,
        }
    except ValueError as exc:
        return {"status": "REFUSED", "error": str(exc), "geometry_changed": False}
    except Corrupt as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}


@mcp.tool()
def project_confirm_photo_camera_pose(
    project_id: str,
    photo_id: str,
    expected_revision: int,
    pose_review_sha256: str,
    user_confirmed: bool,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict[str, Any]:
    """Confirm a specific hash/revision-bound photo camera pose before face projection."""
    from .photo_pose_review import confirm_photo_pose

    try:
        return confirm_photo_pose(
            get_store(),
            project_id,
            photo_id,
            expected_revision=expected_revision,
            pose_review_sha256=pose_review_sha256,
            user_confirmed=user_confirmed,
            asset_id=asset_id,
            registration_workflow_id=registration_workflow_id,
        )
    except Conflict as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}
    except KeyError as exc:
        return {
            "status": "NOT_FOUND",
            "error": str(exc).strip("'"),
            "geometry_changed": False,
        }
    except ValueError as exc:
        return {"status": "REFUSED", "error": str(exc), "geometry_changed": False}
    except Corrupt as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}


@mcp.tool()
def project_photo_region_projection(
    project_id: str,
    photo_id: str,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
    confirmed_pose_workflow_id: str | None = None,
) -> dict[str, Any]:
    """Project annotated photo regions onto verified scan faces for review; never edits geometry."""
    from .photo_projection import propose_project_photo_regions

    try:
        return propose_project_photo_regions(
            get_store(),
            project_id,
            photo_id,
            expected_revision=expected_revision,
            asset_id=asset_id,
            registration_workflow_id=registration_workflow_id,
            confirmed_pose_workflow_id=confirmed_pose_workflow_id,
        )
    except Conflict as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}
    except KeyError as exc:
        return {
            "status": "NOT_FOUND",
            "error": str(exc).strip("'"),
            "geometry_changed": False,
        }
    except ValueError as exc:
        return {"status": "REFUSED", "error": str(exc), "geometry_changed": False}
    except Corrupt as exc:
        return {"status": "CONFLICT", "error": str(exc), "geometry_changed": False}


def _mesh_topology_summary(path: Path, scale_mm_per_source_unit: float | None) -> dict[str, Any]:
    """Report mesh connectivity without classifying or removing any component."""
    if path.suffix.lower() not in {".stl", ".obj", ".ply"}:
        return {"status": "TOPOLOGY_UNAVAILABLE", "reason": "UNSUPPORTED_FORMAT"}
    try:
        import trimesh

        mesh = trimesh.load(str(path), force="mesh", process=False)
        if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
            return {"status": "TOPOLOGY_UNAVAILABLE", "reason": "POINT_CLOUD"}
        source_face_count = int(len(mesh.faces))
        if source_face_count > 2_000_000:
            return {"status": "TOO_COMPLEX", "source_face_count": source_face_count}
        mesh.merge_vertices(digits_vertex=5)
        diagonal = float(np.linalg.norm(mesh.extents))
        area_epsilon = max(diagonal * diagonal * 1e-14, 1e-18)
        degenerate_face_count = int(np.count_nonzero(mesh.area_faces <= area_epsilon))
        components = sorted(
            mesh.split(only_watertight=False),
            key=lambda item: len(item.faces),
            reverse=True,
        )
        scale = scale_mm_per_source_unit
        units = "mm" if scale is not None else "SOURCE_UNITS"
        reported = []
        for index, component in enumerate(components[:8], start=1):
            component_diagonal = float(np.linalg.norm(component.extents))
            component_epsilon = max(
                component_diagonal * component_diagonal * 1e-14, 1e-18
            )
            local_degenerate = int(
                np.count_nonzero(component.area_faces <= component_epsilon)
            )
            reported.append(
                {
                    "component": index,
                    "triangle_count": int(len(component.faces)),
                    "extent": (
                        component.extents * scale
                        if scale is not None
                        else component.extents
                    ).tolist(),
                    "surface_area": float(component.area)
                    * (scale * scale if scale is not None else 1.0),
                    "units": units,
                    "watertight": bool(component.is_watertight),
                    "surface_condition": "DEGENERATE"
                    if local_degenerate == len(component.faces)
                    else "SURFACE",
                    "classification": "UNCLASSIFIED",
                    "automatic_removal": False,
                }
            )
        return {
            "status": "ASSESSED",
            "source_face_count": source_face_count,
            "connected_component_count": len(components),
            "degenerate_face_count": degenerate_face_count,
            "surface_watertight": bool(mesh.is_watertight),
            "units": units,
            "components": reported,
            "unreported_component_count": max(0, len(components) - len(reported)),
            "source_unchanged": True,
            "warning": "Propojené komponenty samy nerozliší díl od stojanu.",
        }
    except Exception:
        return {"status": "TOPOLOGY_UNAVAILABLE", "reason": "MESH_READ_FAILED"}


@mcp.tool()
def scan_assess(project_id: str, asset_id: str = "") -> dict[str, Any]:
    """Inspect a scan; an unclassified calibrated mesh can still produce a reviewable draft.

    When ``draft_available`` is true, ``recommended_action`` names the safe next
    tool. Unknown geometry family is informational for that mesh draft, not a
    reason to stop or ask for dimensions. Missing scale remains a blocker.
    """
    store = get_store()
    with store.connect() as c:
        project = c.execute(
            "SELECT id,revision FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if not project:
            return {"status": "NOT_FOUND", "project_id": project_id}
        if asset_id:
            row = c.execute(
                "SELECT * FROM assets WHERE project_id=? AND id=?",
                (project_id, asset_id),
            ).fetchone()
        else:
            row = c.execute(
                "SELECT * FROM assets WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        if not row:
            return {"status": "NO_SCAN", "project_id": project_id}
        asset = dict(row)
        calibration = c.execute(
            "SELECT scale,reference_id FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, asset["id"]),
        ).fetchone()
    source_path = _stored_path(store, project_id, asset["relative_path"])
    raw = load_scan(source_path, asset["kind"])
    points = np.asarray(raw)
    bounds = (
        (points.max(axis=0) - points.min(axis=0))
        * (float(calibration["scale"]) if calibration else 1.0)
    ).tolist()
    geometry = (
        project_list_observations(project_id, asset["id"]) if calibration else None
    )
    mesh_topology = _mesh_topology_summary(
        source_path,
        float(calibration["scale"]) if calibration else None,
    )
    detected = [
        o
        for o in (geometry or {}).get("observations", [])
        if o.get("type") == "DETECTED_FAMILY"
    ]
    geometry_needs_input = (geometry or {}).get("status") in {
        "NEEDS_USER_INPUT",
        "NEEDS_CLARIFICATION",
    }
    draft_available = bool(calibration and asset["kind"] in {"stl", "obj", "ply"})
    geometry_review = dict(geometry) if isinstance(geometry, dict) else geometry
    if (
        draft_available
        and isinstance(geometry_review, dict)
        and (geometry_needs_input or detected)
    ):
        geometry_review = dict(geometry_review)
        geometry_review["status"] = (
            "DRAFT_AVAILABLE_WITH_GEOMETRY_REVIEW"
            if detected
            else "UNCLASSIFIED_MESH_DRAFT_AVAILABLE"
        )
        geometry_review["optional_question"] = geometry_review.pop(
            "next_question", None
        )
        geometry_review["draft_guidance"] = (
            "Skenovaný povrch lze bezpečně připravit k revizi bez potvrzení parametrického tvaru. "
            "Před parametrickým převodem potvrďte navrženou rodinu. Neznámé a zakryté oblasti "
            "zůstanou neznámé."
            if detected
            else "Rodinu nelze spolehlivě pojmenovat; lze pokračovat návrhem ze skenované plochy. "
            "Neznámé a zakryté oblasti zůstanou neznámé."
        )
    question = (
        "Zadejte ověřené měřítko v mm na jednotku skenu a identifikátor fyzické reference."
        if calibration is None
        else "Nepodařilo se určit podporovanou rodinu. Je to jiné těleso, nebo můžete dodat referenční rozměry?"
        if geometry_needs_input and not draft_available
        else None
    )
    return {
        "status": "ASSESSED",
        "project_id": project_id,
        "asset_id": asset["id"],
        "source_path": str(source_path),
        "point_count": int(len(points)),
        "bounds": bounds,
        "units": "mm" if calibration else "UNKNOWN",
        "scale_mm_per_source_unit": float(calibration["scale"])
        if calibration
        else None,
        "calibration_reference": calibration["reference_id"] if calibration else None,
        "needs_user_input": calibration is None
        or (geometry_needs_input and not draft_available),
        "draft_available": draft_available,
        "recommended_action": "scan_to_cad" if draft_available else None,
        "draft_representation": "SOURCE_DERIVED_MESH" if draft_available else None,
        "geometry_review": geometry_review,
        "geometry_question": (
            "Potvrďte rozpoznanou rodinu geometrie, nebo popište co má model zachovat."
            if calibration and detected
            else None
        ),
        "mesh_topology": mesh_topology,
        "needs_geometry_confirmation": bool(calibration and detected),
        "question": question,
    }


@mcp.tool()
def scan_boundary_preview(project_id: str, asset_id: str = "") -> dict[str, Any]:
    """Inspect sampled open mesh edges without changing the scan or project."""
    store = get_store()
    try:
        with store.connect() as connection:
            project = store.project(connection, project_id)
            asset = _select_asset(store, connection, project_id, asset_id)
            calibration = connection.execute(
                "SELECT scale FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset["id"]),
            ).fetchone()
            raw = _checked_asset_bytes(store, project_id, asset)
        if asset["kind"] not in ("stl", "obj"):
            return {
                "status": "BOUNDARY_UNAVAILABLE",
                "project_id": project_id,
                "asset_id": asset["id"],
                "reason": "MESH_TOPOLOGY_NOT_ANALYZED",
            }
        scale = float(calibration["scale"]) if calibration else 1.0
        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-preview-") as tmp:
            source = Path(tmp) / ("scan." + asset["kind"])
            output = Path(tmp) / "preview.json"
            source.write_bytes(raw)
            env = sanitized_worker_environment()
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.preview_worker",
                "--source",
                str(source),
                "--kind",
                asset["kind"],
                "--scale",
                str(scale),
                "--max-points",
                "100",
                "--output",
                str(output),
                "--workspace-root",
                str(tmp),
            ]
            proc = subprocess.run(
                cmd,
                cwd=str(Path(__file__).resolve().parents[1]),
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=35,
            )
            if (
                proc.returncode != 0
                or not output.is_file()
                or output.stat().st_size > 600_000
            ):
                return {
                    "status": "PREVIEW_REFUSED",
                    "project_id": project_id,
                    "asset_id": asset["id"],
                }
            doc = json.loads(output.read_text(encoding="utf-8"))
        boundary = doc.get("open_boundary")
        if (
            not isinstance(boundary, dict)
            or not isinstance(boundary.get("display_points"), list)
            or len(boundary["display_points"]) > 256
        ):
            return {
                "status": "BOUNDARY_UNAVAILABLE",
                "project_id": project_id,
                "asset_id": asset["id"],
            }
        return {
            "status": "OPEN_BOUNDARY" if boundary["edge_count"] else "NO_OPEN_BOUNDARY",
            "project_id": project_id,
            "asset_id": asset["id"],
            "revision": project["revision"],
            "frame_id": "SCAN_CALIBRATED" if calibration else "SCAN_RAW",
            "units": "mm" if calibration else "source_units",
            "boundary_edge_count": boundary["edge_count"],
            "display_points": boundary["display_points"],
            "source_sha256": asset["sha256"],
            "note": "Vzorek otevřených hran; zakrytý povrch zůstává neznámý.",
        }
    except subprocess.TimeoutExpired:
        return {
            "status": "PREVIEW_TIMEOUT",
            "project_id": project_id,
            "asset_id": asset_id,
        }
    except (KeyError, Corrupt, OSError, ValueError) as exc:
        return {
            "status": "INTEGRITY_ERROR"
            if isinstance(exc, Corrupt)
            else "PREVIEW_REFUSED",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }


@mcp.tool()
def scan_set_scale(
    project_id: str,
    asset_id: str,
    expected_revision: int,
    scale_mm_per_source_unit: float,
    reference_id: str,
    source_coordinate_unit: str = "unknown",
    calibration_uncertainty_mm: float | None = None,
) -> dict[str, Any]:
    """Record a measured physical scale reference; estimates are not calibration."""
    if reference_is_estimated(reference_id):
        return {
            "status": "ESTIMATE_NOT_CALIBRATION",
            "message": "Přibližné rozměry nelze uložit jako kalibraci. Zadejte fyzicky změřenou referenci.",
            "calibration_created": False,
        }
    if (
        not math.isfinite(scale_mm_per_source_unit)
        or scale_mm_per_source_unit <= 0
        or not reference_id.strip()
        or source_coordinate_unit not in {"mm", "cm", "m", "inch", "foot", "unknown"}
        or (
            calibration_uncertainty_mm is not None
            and (
                not math.isfinite(calibration_uncertainty_mm)
                or calibration_uncertainty_mm < 0
            )
        )
    ):
        return {
            "status": "INVALID_CALIBRATION",
            "message": "Měřítko musí být kladné a reference musí být uvedena.",
        }
    store = get_store()
    try:
        with store.transaction() as c:
            project = store.check(c, project_id, expected_revision)
            store.row(c, "assets", asset_id, project_id)
            existing = c.execute(
                "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset_id),
            ).fetchone()
            if existing:
                return {"status": "ALREADY_CALIBRATED", "revision": project["revision"]}
            evidence = {
                "status": "USER_CONFIRMED",
                "method": "USER_DIRECT_SCALE",
                "scale_mm_per_source_unit": scale_mm_per_source_unit,
                "calibration_reference": reference_id.strip(),
                "source_coordinate_unit": source_coordinate_unit,
                "calibration_uncertainty_mm": calibration_uncertainty_mm,
                "uncertainty": (
                    {"status": "KNOWN", "absolute_mm": calibration_uncertainty_mm}
                    if calibration_uncertainty_mm is not None
                    else {"status": "UNKNOWN"}
                ),
                "warnings": ["SINGLE_SCALE_NO_INDEPENDENT_CONSISTENCY_CHECK"],
            }
            c.execute(
                "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                (
                    asset_id,
                    project_id,
                    scale_mm_per_source_unit,
                    reference_id.strip(),
                    utc(),
                    json.dumps(evidence, sort_keys=True, allow_nan=False),
                ),
            )
            revision = store.bump(c, project_id, expected_revision)
            store.event(
                c,
                project_id,
                "SCAN_CALIBRATED",
                {"asset_id": asset_id, "reference_id": reference_id.strip()},
            )
        return {
            "status": "CALIBRATED",
            "revision": revision,
            "scale_mm_per_source_unit": scale_mm_per_source_unit,
            "source_coordinate_unit": source_coordinate_unit,
            "calibration_uncertainty_mm": calibration_uncertainty_mm,
        }
    except Exception as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def scan_share_scale(
    project_id: str,
    source_asset_id: str,
    target_asset_ids: list[str],
    expected_revision: int,
    confirmed: bool,
) -> dict[str, Any]:
    """Copy a confirmed scan scale to new scans only after explicit user confirmation."""
    if not confirmed:
        return {
            "status": "SHARED_SCALE_CONFIRMATION_REQUIRED",
            "calibration_created": False,
        }
    if (
        not isinstance(target_asset_ids, list)
        or not 1 <= len(target_asset_ids) <= 8
        or any(
            not isinstance(asset_id, str) or not asset_id
            for asset_id in target_asset_ids
        )
        or len(set(target_asset_ids)) != len(target_asset_ids)
    ):
        return {"status": "INVALID_TARGETS", "calibration_created": False}
    if source_asset_id in target_asset_ids:
        return {
            "status": "SHARED_SCALE_SOURCE_MUST_BE_DIFFERENT_ASSET",
            "calibration_created": False,
        }
    store = get_store()
    try:
        with store.transaction() as c:
            project = store.check(c, project_id, expected_revision)
            source = c.execute(
                "SELECT a.id,a.kind,cal.scale,cal.reference_id,cal.evidence_json "
                "FROM assets a JOIN calibrations cal "
                "ON cal.asset_id=a.id AND cal.project_id=a.project_id "
                "WHERE a.id=? AND a.project_id=?",
                (source_asset_id, project_id),
            ).fetchone()
            source_scale = confirmed_scan_scale_source(source)
            if source_scale is None:
                return {
                    "status": "SHARED_SCALE_SOURCE_NOT_CONFIRMED_SCAN",
                    "calibration_created": False,
                }
            targets = []
            for asset_id in target_asset_ids:
                target = store.row(c, "assets", asset_id, project_id)
                if str(target["kind"]).lower() not in SCAN_KINDS:
                    return {
                        "status": "SHARED_SCALE_TARGET_NOT_SCAN",
                        "calibration_created": False,
                    }
                if c.execute(
                    "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
                    (project_id, asset_id),
                ).fetchone():
                    return {
                        "status": "CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED",
                        "calibration_created": False,
                    }
                targets.append(asset_id)
            scale, reference = source_scale
            evidence = {
                "status": "USER_CONFIRMED",
                "method": "USER_CONFIRMED_SAME_SCALE_AS",
                "scale_mm_per_source_unit": scale,
                "calibration_reference": reference,
                "same_scale_as_asset_id": source_asset_id,
                "source_coordinate_unit": "unknown",
                "calibration_uncertainty_mm": None,
                "uncertainty": {"status": "UNKNOWN"},
                "warnings": [
                    "SINGLE_SCALE_NO_INDEPENDENT_CONSISTENCY_CHECK",
                    "SAME_SCALE_USER_CONFIRMED_NO_INDEPENDENT_CONSISTENCY_CHECK",
                ],
            }
            for asset_id in targets:
                c.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) "
                    "VALUES(?,?,?,?,?,?)",
                    (
                        asset_id,
                        project_id,
                        scale,
                        reference,
                        utc(),
                        json.dumps(evidence, sort_keys=True, allow_nan=False),
                    ),
                )
                store.event(
                    c,
                    project_id,
                    "SCALE_CONFIRMED",
                    {
                        "asset_id": asset_id,
                        "reference_id": reference,
                        "scale": scale,
                        "method": "USER_CONFIRMED_SAME_SCALE_AS",
                        "same_scale_as_asset_id": source_asset_id,
                    },
                )
            revision = store.bump(c, project_id, expected_revision)
        return {
            "status": "USER_CONFIRMED",
            "revision": revision,
            "scale_mm_per_source_unit": scale,
            "reference_id": reference,
            "method": "USER_CONFIRMED_SAME_SCALE_AS",
            "source_asset_id": source_asset_id,
            "target_asset_ids": targets,
        }
    except Exception as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def frame_propose_alignment(project_id: str, asset_id: str = "") -> dict[str, Any]:
    """Suggest PCA alignment for a calibrated scan; proposal never changes the project."""
    store = get_store()
    try:
        with store.connect() as connection:
            asset = _select_asset(store, connection, project_id, asset_id)
            calibration = connection.execute(
                "SELECT scale FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset["id"]),
            ).fetchone()
            if calibration is None:
                return {
                    "status": "NEEDS_CALIBRATION",
                    "project_id": project_id,
                    "asset_id": asset["id"],
                    "question": "Jaké je ověřené měřítko skenu?",
                }
            scale = float(calibration["scale"])
        raw = _checked_asset_bytes(store, project_id, asset)
        with tempfile.TemporaryDirectory(prefix="scan2cad-frame-proposal-") as tmp:
            source = Path(tmp) / ("scan." + asset["kind"])
            source.write_bytes(raw)
            points_mm = load_scan(source, asset["kind"]) * scale
        proposal = propose_automatic_frame(points_mm)
        return {
            "status": proposal["status"],
            "project_id": project_id,
            "asset_id": asset["id"],
            "source_sha256": asset["sha256"],
            "registration_id": None,
            "method": proposal["method"],
            "rotation_deg": proposal["rotation_deg"],
            "translation_mm": proposal["translation_mm"],
            "matrix": proposal["matrix"],
            "centroid_mm": proposal["centroid_mm"],
            "variance_explained": proposal["variance_explained"],
            "requires_user_confirmation": True,
            "message": "Návrh podle rozložení bodů. Osa a znaménko mohou být nejednoznačné; zkontrolujte je vůči fyzické referenci. Návrh nic nemění.",
        }
    except KeyError as exc:
        return {
            "status": "NOT_FOUND",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }
    except (Corrupt, RegistrationError, ValueError) as exc:
        return {
            "status": "REFUSED",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }


@mcp.tool()
def frame_register(
    project_id: str,
    asset_id: str,
    expected_revision: int,
    rotation_deg: list[float],
    translation_mm: list[float],
    reference_id: str,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    """Persist one immutable scan-to-part frame after explicit user confirmation."""
    if user_confirmed is not True:
        return {
            "status": "CONFIRMATION_REQUIRED",
            "project_id": project_id,
            "asset_id": asset_id,
            "message": "Registraci uložím až po výslovném potvrzení uživatele.",
        }
    if (
        type(expected_revision) is not int
        or expected_revision < 0
        or not isinstance(reference_id, str)
        or not 3 <= len(reference_id.strip()) <= 120
    ):
        return {
            "status": "INVALID_REGISTRATION",
            "message": "Ověřte revizi a identifikátor fyzické reference.",
        }
    try:
        matrix = rigid_matrix(rotation_deg, translation_mm)
    except (RegistrationError, TypeError) as exc:
        return {"status": "INVALID_REGISTRATION", "error": str(exc)}

    store = get_store()
    relative = None
    try:
        with store.transaction() as connection:
            project = store.check(connection, project_id, expected_revision)
            asset = store.row(connection, "assets", asset_id, project_id)
            calibration = connection.execute(
                "SELECT * FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset_id),
            ).fetchone()
            if calibration is None:
                return {
                    "status": "NEEDS_CALIBRATION",
                    "project_id": project_id,
                    "asset_id": asset_id,
                }
            _checked_asset_bytes(store, project_id, asset)
            existing = connection.execute(
                "SELECT 1 FROM registrations WHERE asset_id=?", (asset_id,)
            ).fetchone()
            if existing:
                doc, digest = registered_document(
                    store,
                    connection,
                    project_id,
                    asset_id,
                    asset["sha256"],
                    float(calibration["scale"]),
                )
                return {
                    "status": "ALREADY_REGISTERED",
                    "revision": project["revision"],
                    "registration": doc,
                    "sha256": digest,
                }
            registration_id = ident("reg")
            document = {
                "registration_id": registration_id,
                "source_asset_id": asset_id,
                "source_sha256": asset["sha256"],
                "source_frame_id": "SCAN_CALIBRATED",
                "target_frame_id": "PART_LOCAL",
                "scale_mm_per_source_unit": float(calibration["scale"]),
                "method": "USER_SPECIFIED_XYZ_EULER_V1",
                "rotation_deg": list(rotation_deg),
                "translation_mm": list(translation_mm),
                "matrix": matrix,
                "reference_id": reference_id.strip(),
                "status": "USER_CONFIRMED",
                "revision": expected_revision + 1,
                "source": "USER_DEFINED",
                "uncertainty": {
                    "status": "UNKNOWN",
                    "reason": "NO_INDEPENDENT_REGISTRATION",
                },
                "warnings": ["NOT_INDEPENDENTLY_REGISTERED", "NO_OBSERVABILITY_MAP"],
            }
            content = (
                json.dumps(document, sort_keys=True, allow_nan=False) + "\n"
            ).encode("utf-8")
            relative = f"registrations/{registration_id}.json"
            digest = store.publish(project_id, relative, content)
            connection.execute(
                "INSERT INTO registrations(asset_id,id,project_id,relative_path,sha256,source_sha256,scale,reference_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    asset_id,
                    registration_id,
                    project_id,
                    relative,
                    digest,
                    asset["sha256"],
                    float(calibration["scale"]),
                    reference_id.strip(),
                    utc(),
                ),
            )
            revision = store.bump(connection, project_id, expected_revision)
            store.event(
                connection,
                project_id,
                "PART_LOCAL_FRAME_USER_CONFIRMED",
                {
                    "registration_id": registration_id,
                    "asset_id": asset_id,
                    "sha256": digest,
                    "reference_id": reference_id.strip(),
                    "revision": revision,
                },
            )
        return {
            **document,
            "registration_status": document["status"],
            "status": "REGISTERED",
            "sha256": digest,
            "revision": revision,
        }
    except Conflict as exc:
        if relative is not None:
            store.path(project_id, relative).unlink(missing_ok=True)
        return {
            "status": "REVISION_CONFLICT",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }
    except Corrupt as exc:
        if relative is not None:
            store.path(project_id, relative).unlink(missing_ok=True)
        return {
            "status": "INTEGRITY_ERROR",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }
    except Exception as exc:
        if relative is not None:
            store.path(project_id, relative).unlink(missing_ok=True)
        return {
            "status": "REFUSED",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }


@mcp.tool()
def frame_get(project_id: str, asset_id: str) -> dict[str, Any]:
    """Read and verify the immutable registered part-local frame for one asset."""
    store = get_store()
    try:
        with store.connect() as connection:
            asset = store.row(connection, "assets", asset_id, project_id)
            calibration = connection.execute(
                "SELECT scale FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset_id),
            ).fetchone()
            if calibration is None:
                return {
                    "status": "NEEDS_CALIBRATION",
                    "project_id": project_id,
                    "asset_id": asset_id,
                }
            _checked_asset_bytes(store, project_id, asset)
            document, digest = registered_document(
                store,
                connection,
                project_id,
                asset_id,
                asset["sha256"],
                float(calibration["scale"]),
            )
        if document is None:
            return {
                "status": "NOT_REGISTERED",
                "project_id": project_id,
                "asset_id": asset_id,
            }
        return {
            **document,
            "registration_status": document["status"],
            "status": "REGISTERED",
            "sha256": digest,
        }
    except KeyError as exc:
        return {
            "status": "NOT_FOUND",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }
    except Corrupt as exc:
        return {
            "status": "INTEGRITY_ERROR",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }


def _select_asset(
    store: Store,
    connection: sqlite3.Connection,
    project_id: str,
    asset_id: str,
) -> dict[str, Any]:
    store.project(connection, project_id)
    if asset_id:
        return store.row(connection, "assets", asset_id, project_id)
    row = connection.execute(
        "SELECT * FROM assets WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    if row is None:
        raise KeyError("NO_ASSET")
    return dict(row)


def _checked_asset_bytes(
    store: Store, project_id: str, asset: dict[str, Any]
) -> bytes:
    return store.read_checked(project_id, asset["relative_path"], asset["sha256"])


def _get_project_asset(
    store: Store, project_id: str, asset_id: str = ""
) -> tuple[dict[str, Any], Path, float]:
    with store.connect() as c:
        proj = c.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if not proj:
            raise ValueError(f"Project '{project_id}' not found")
        if asset_id:
            asset = c.execute(
                "SELECT * FROM assets WHERE project_id = ? AND id = ?",
                (project_id, asset_id),
            ).fetchone()
        else:
            asset = c.execute(
                "SELECT * FROM assets WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        if not asset:
            raise ValueError(f"No asset found for project '{project_id}'")
        cal = c.execute(
            "SELECT scale,reference_id FROM calibrations WHERE asset_id = ?",
            (asset["id"],),
        ).fetchone()
        if cal is None:
            raise ValueError(
                "SCALE_UNKNOWN: call scan_assess, then scan_set_scale with a user-confirmed physical reference before millimetre geometry tools."
            )
        if cal["reference_id"] == "CAD_EXPORT_MM":
            raise ValueError(
                "DERIVED_SOURCE_NOT_PHYSICAL_SCAN: use the original scan for scan geometry inspection."
            )
        scale = float(cal["scale"])
        file_path = _stored_path(store, project_id, asset["relative_path"])
        return dict(asset), file_path, scale


@mcp.tool()
def project_list(limit: int = 20) -> dict[str, Any]:
    """List recent projects so an agent can resume work without already knowing a project ID."""
    store = get_store()
    bounded_limit = max(1, min(int(limit), 100))
    with store.connect() as c:
        projects = [
            dict(row)
            for row in c.execute(
                "SELECT id, name, revision, created_at FROM projects "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (bounded_limit,),
            ).fetchall()
        ]
    return {"status": "OK", "projects": projects, "limit": bounded_limit}


@mcp.tool()
def project_get_events(project_id: str, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    """Read recent project events, newest first, so an agent can recover its recent context."""
    store = get_store()
    bounded_limit = max(1, min(int(limit), 500))
    bounded_offset = max(0, int(offset))
    with store.connect() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id, "events": []}
        total = int(
            c.execute(
                "SELECT COUNT(*) FROM events WHERE project_id=?", (project_id,)
            ).fetchone()[0]
        )
        rows = c.execute(
            "SELECT sequence, type, payload, created_at FROM events WHERE project_id=? "
            "ORDER BY sequence DESC LIMIT ? OFFSET ?",
            (project_id, bounded_limit, bounded_offset),
        ).fetchall()
    return {
        "status": "OK",
        "project_id": project_id,
        "events": [
            {
                "sequence": row["sequence"],
                "type": row["type"],
                "detail": json.loads(row["payload"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ],
        "total": total,
        "limit": bounded_limit,
        "offset": bounded_offset,
        "has_more": bounded_offset + len(rows) < total,
    }


@mcp.tool()
def project_get_context(project_id: str) -> dict[str, Any]:
    """Return comprehensive project state: revision, assets, calibration, registration, proposals, artifacts."""
    store = get_store()
    with store.connect() as c:
        p = c.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not p:
            return {"error": f"Project '{project_id}' not found", "status": "NOT_FOUND"}
        assets = [
            dict(r)
            for r in c.execute(
                "SELECT id, kind, original_name, sha256, created_at FROM assets WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        ]
        photos = [
            dict(r)
            for r in c.execute(
                "SELECT id,original_name,media_type,width,height,relative_path,created_at FROM reference_photos WHERE project_id=?",
                (project_id,),
            ).fetchall()
        ]
        cals = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM calibrations WHERE project_id = ?", (project_id,)
            ).fetchall()
        ]
        regs = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM registrations WHERE project_id = ?", (project_id,)
            ).fetchall()
        ]
        props = [
            dict(r)
            for r in c.execute(
                "SELECT id, asset_id, scale, created_at FROM proposals WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        ]
        arts = [
            dict(r)
            for r in c.execute(
                "SELECT id, candidate_id, kind, sha256, created_at FROM artifacts WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        ]
        ev_count = c.execute(
            "SELECT COUNT(*) FROM events WHERE project_id = ?", (project_id,)
        ).fetchone()[0]
        return {
            "status": "OK",
            "project": dict(p),
            "assets": assets,
            "reference_photos": [
                {
                    "photo_id": r["id"],
                    "original_name": r["original_name"],
                    "media_type": r["media_type"],
                    "width": r["width"],
                    "height": r["height"],
                    "source_path": str(
                        _stored_path(store, project_id, r["relative_path"])
                    ),
                    "created_at": r["created_at"],
                }
                for r in photos
            ],
            "calibrations": cals,
            "registrations": regs,
            "proposals": props,
            "artifacts": arts,
            "event_count": ev_count,
        }


@mcp.tool()
def project_list_observations(project_id: str, asset_id: str = "") -> dict[str, Any]:
    """Analyze point cloud and list detected primitive observations (extents, planes, cylinders, holes)."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale
    obs: list[dict[str, Any]] = []

    # Bounding extents
    min_b = np.min(pts, axis=0).tolist()
    max_b = np.max(pts, axis=0).tolist()
    extents = (np.max(pts, axis=0) - np.min(pts, axis=0)).tolist()
    obs.append(
        {
            "type": "BOUNDING_BOX",
            "min": min_b,
            "max": max_b,
            "extents_mm": extents,
            "point_count": len(pts),
        }
    )

    failures: dict[str, str] = {}
    # These are candidate detectors, not probabilistic classifiers. Preserve their
    # review status and never present a fabricated confidence score.
    try:
        p_prop = plate_proposal(pts)
        obs.append(
            {
                "type": "DETECTED_FAMILY",
                "family": p_prop.get("family"),
                "status": p_prop.get("status", "REVIEW_REQUIRED"),
                "confidence": None,
                "details": p_prop.get("parameters", {}),
                "warnings": p_prop.get("warnings", []),
            }
        )
    except Exception as exc:
        failures["PLATE_FOUR_HOLES"] = str(exc)

    # Try sleeve proposal
    try:
        s_prop = sleeve_proposal(pts)
        obs.append(
            {
                "type": "DETECTED_FAMILY",
                "family": s_prop.get("family"),
                "status": s_prop.get("status", "REVIEW_REQUIRED"),
                "confidence": None,
                "details": s_prop.get("parameters", {}),
                "warnings": s_prop.get("warnings", []),
            }
        )
    except Exception as exc:
        failures["COAXIAL_THROUGH_BORE_SLEEVE"] = str(exc)

    detected = [item for item in obs if item["type"] == "DETECTED_FAMILY"]
    return {
        "status": "REVIEW_REQUIRED" if detected else "NEEDS_USER_INPUT",
        "project_id": project_id,
        "asset_id": asset["id"],
        "observations": obs,
        "detector_rejections": failures,
        "next_question": None
        if detected
        else "Nepodařilo se bezpečně určit podporovanou geometrii. Jde o jiné těleso, nebo máte referenční CAD či rozměry?",
    }


@mcp.tool()
def project_list_constraints(project_id: str) -> dict[str, Any]:
    """List only constraints stored for this project."""
    store = get_store()
    with store.connect() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id, "constraints": []}
        rows = c.execute(
            "SELECT * FROM constraints WHERE project_id=? ORDER BY created_at,id",
            (project_id,),
        ).fetchall()
    return {
        "status": "OK",
        "project_id": project_id,
        "constraints": [
            {
                "id": r["id"],
                "type": r["type"],
                "target": r["target"],
                "operator": r["operator"],
                "value": json.loads(r["value"]) if r["value"] else None,
                "source": r["source"],
                "description": r["description"],
                "created_at": r["created_at"],
            }
            for r in rows
        ],
    }


@mcp.tool()
def project_add_constraint(
    project_id: str,
    type: str,
    target: str,
    operator: str = "==",
    value: object = None,
    source: str = "USER_CONFIRMED",
    description: str = "",
) -> dict[str, Any]:
    """Add an explicit project constraint, matching the Studio/API constraint contract."""
    if type not in {"HARD", "SOFT", "RELATIONAL", "TOPOLOGICAL"}:
        return {"status": "INVALID", "error": "Unsupported constraint type."}
    if not isinstance(target, str) or not target.strip() or len(target) > 80:
        return {"status": "INVALID", "error": "Target must contain 1 to 80 characters."}
    if not isinstance(operator, str) or len(operator) > 20:
        return {
            "status": "INVALID",
            "error": "Operator must contain at most 20 characters.",
        }
    if not isinstance(source, str) or len(source) > 80:
        return {
            "status": "INVALID",
            "error": "Source must contain at most 80 characters.",
        }
    if not isinstance(description, str) or len(description) > 200:
        return {
            "status": "INVALID",
            "error": "Description must contain at most 200 characters.",
        }
    try:
        encoded_value = json.dumps(value, allow_nan=False)
    except (TypeError, ValueError):
        return {"status": "INVALID", "error": "Value must be JSON-compatible."}

    store = get_store()
    constraint_id = ident("const")
    created_at = utc()
    with store.transaction() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
        c.execute(
            "INSERT INTO constraints(id, project_id, type, target, operator, value, source, description, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                constraint_id,
                project_id,
                type,
                target.strip(),
                operator,
                encoded_value,
                source,
                description,
                created_at,
            ),
        )
        store.event(
            c,
            project_id,
            "CONSTRAINT_ADDED",
            {
                "constraint_id": constraint_id,
                "type": type,
                "target": target.strip(),
                "operator": operator,
            },
        )
    return {
        "status": "CREATED",
        "constraint": {
            "id": constraint_id,
            "project_id": project_id,
            "type": type,
            "target": target.strip(),
            "operator": operator,
            "value": value,
            "source": source,
            "description": description,
            "created_at": created_at,
        },
    }


@mcp.tool()
def geometry_inspect_region(
    project_id: str,
    asset_id: str = "",
    x_min: float | None = None,
    x_max: float | None = None,
    y_min: float | None = None,
    y_max: float | None = None,
    z_min: float | None = None,
    z_max: float | None = None,
) -> dict[str, Any]:
    """Inspect spatial properties of points inside a coordinate box: count, centroid, covariance, PCA eigenvalues."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale
    mask = np.ones(len(pts), dtype=bool)
    if x_min is not None:
        mask &= pts[:, 0] >= x_min
    if x_max is not None:
        mask &= pts[:, 0] <= x_max
    if y_min is not None:
        mask &= pts[:, 1] >= y_min
    if y_max is not None:
        mask &= pts[:, 1] <= y_max
    if z_min is not None:
        mask &= pts[:, 2] >= z_min
    if z_max is not None:
        mask &= pts[:, 2] <= z_max
    sub = pts[mask]
    if len(sub) < 3:
        return {"status": "EMPTY_REGION", "point_count": len(sub)}
    centroid = np.mean(sub, axis=0).tolist()
    centered = sub - np.mean(sub, axis=0)
    cov = np.cov(centered, rowvar=False)
    eigvals, eigvecs = np.linalg.eigh(cov)
    return {
        "status": "OK",
        "point_count": len(sub),
        "centroid": centroid,
        "pca_eigenvalues": eigvals.tolist(),
        "pca_principal_axis": eigvecs[:, -1].tolist(),
        "extents_mm": (np.max(sub, axis=0) - np.min(sub, axis=0)).tolist(),
    }


@mcp.tool()
def geometry_fit_plane(
    project_id: str, asset_id: str = "", distance_threshold_mm: float = 0.2
) -> dict[str, Any]:
    """Fit a dominant planar primitive to points using SVD: normal, d, inlier ratio, and RMS error."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale
    centroid = np.mean(pts, axis=0)
    centered = pts - centroid
    _, _, vh = np.linalg.svd(centered, full_matrices=False)
    normal = vh[-1]
    d = -float(np.dot(normal, centroid))
    dists = np.abs(np.dot(pts, normal) + d)
    inliers = dists <= distance_threshold_mm
    inlier_count = int(np.sum(inliers))
    rms = (
        float(np.sqrt(np.mean(dists[inliers] ** 2)))
        if inlier_count > 0
        else float(np.sqrt(np.mean(dists**2)))
    )
    return {
        "status": "OK",
        "normal": normal.tolist(),
        "d": d,
        "centroid": centroid.tolist(),
        "inlier_count": inlier_count,
        "total_count": len(pts),
        "inlier_ratio": inlier_count / len(pts),
        "rms_error_mm": rms,
    }


@mcp.tool()
def geometry_fit_cylinder(
    project_id: str, asset_id: str = "", radius_hint_mm: float = 15.0
) -> dict[str, Any]:
    """Fit a cylinder primitive (axis and radius) to the scan geometry."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale

    from scan2cad_recovery.rust_geometry import fit_cylinder_ransac_fast

    cyl = fit_cylinder_ransac_fast(
        pts, distance_threshold=max(0.2, radius_hint_mm * 0.05)
    )
    if cyl is not None:
        return {
            "status": "OK",
            "center": cyl["center"].tolist(),
            "center_xy": [float(cyl["center"][0]), float(cyl["center"][1])],
            "radius_mm": float(cyl["radius"]),
            "height_mm": float(np.max(pts[:, 2]) - np.min(pts[:, 2])),
            "axis_direction": cyl["axis"].tolist(),
            "rms_error_mm": float(cyl["rms_error"]),
            "inlier_count": int(cyl["inlier_count"]),
            "sample_count": len(pts),
        }

    # Check XY circle projection fallback
    x = pts[:, 0]
    y = pts[:, 1]
    m = np.column_stack((2 * x, 2 * y, np.ones(len(x))))
    sol, _, rank, _ = np.linalg.lstsq(m, x * x + y * y, rcond=None)
    if rank < 3:
        return {"status": "DEGENERATE", "error": "Insufficient rank for cylinder fit"}
    cx, cy = sol[:2]
    r2 = sol[2] + cx * cx + cy * cy
    if r2 <= 0:
        return {"status": "INVALID", "error": "Negative fitted radius squared"}
    radius = float(np.sqrt(r2))
    residual = np.abs(np.hypot(x - cx, y - cy) - radius)
    rms = float(np.sqrt(np.mean(residual**2)))
    z_min, z_max = float(np.min(pts[:, 2])), float(np.max(pts[:, 2]))
    return {
        "status": "OK",
        "center_xy": [float(cx), float(cy)],
        "radius_mm": radius,
        "height_mm": z_max - z_min,
        "axis_direction": [0.0, 0.0, 1.0],
        "rms_error_mm": rms,
        "sample_count": len(pts),
    }


@mcp.tool()
def geometry_fit_sphere(
    project_id: str, asset_id: str = "", distance_threshold_mm: float = 0.2
) -> dict[str, Any]:
    """Fit a sphere primitive (center and radius) to the scan geometry using native Rust RANSAC."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale

    from scan2cad_recovery.rust_geometry import fit_sphere_ransac_fast

    res = fit_sphere_ransac_fast(pts, distance_threshold=distance_threshold_mm)
    if res is None:
        return {
            "status": "DEGENERATE",
            "error": "Insufficient inliers or points for sphere fit",
        }

    return {
        "status": "OK",
        "center": res["center"].tolist(),
        "radius_mm": float(res["radius"]),
        "diameter_mm": float(res["radius"] * 2.0),
        "rms_error_mm": float(res["rms_error"]),
        "inlier_count": int(res["inlier_count"]),
        "inlier_percent": round(100.0 * res["inlier_count"] / max(1, len(pts)), 2),
        "sample_count": len(pts),
    }


@mcp.tool()
def geometry_compare_pointcloud_deviation(
    project_id: str,
    asset_id: str = "",
    tolerance_mm: float = 0.1,
) -> dict[str, Any]:
    """Compare scan point cloud against latest compiled CAD candidate mesh and compute metrology deviation stats."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale

    with store.connect() as c:
        row = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND kind='model.stl' ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if not row:
            return {
                "status": "MISSING_CAD",
                "error": "No compiled CAD mesh (model.stl) found in project",
            }
        cad_path = store.path(project_id, row["relative_path"])

    import trimesh

    mesh = trimesh.load(cad_path, force="mesh")
    if not isinstance(mesh, trimesh.Trimesh):
        return {"status": "INVALID_CAD_MESH", "candidate_created": False}
    ref_vertices = np.asarray(mesh.vertices, dtype=np.float64)

    sample_pts = pts
    if len(pts) > 20000:
        rng = np.random.default_rng(42)
        idx = rng.choice(len(pts), size=20000, replace=False)
        sample_pts = pts[idx]

    from scan2cad_recovery.rust_geometry import batch_nearest_deviations_fast

    _, stats = batch_nearest_deviations_fast(
        sample_pts, ref_vertices, tolerance=tolerance_mm
    )
    return {
        "status": "OK",
        "candidate_id": row["candidate_id"],
        "tolerance_mm": tolerance_mm,
        "sample_count": len(sample_pts),
        "total_scan_points": len(pts),
        "cad_vertex_count": len(ref_vertices),
        **stats,
    }


@mcp.tool()
def metrology_evaluate_gdt(
    project_id: str,
    asset_id: str = "",
    position_tolerance_mm: float = 0.15,
    flatness_tolerance_mm: float = 0.05,
) -> dict[str, Any]:
    """Evaluate comprehensive ISO 1101 / ASME Y14.5 GD&T compliance (Flatness, Perpendicularity, True Position with MMC)."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale

    with store.connect() as c:
        cad_row = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND kind='model.cad.json' ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        prop_row = c.execute(
            "SELECT * FROM proposals WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        cad_data = (
            json.loads(
                store.read_checked(
                    project_id, cad_row["relative_path"], cad_row["sha256"]
                )
            )
            if cad_row
            else {}
        )
        prop_data = (
            json.loads(
                store.read_checked(
                    project_id, prop_row["relative_path"], prop_row["sha256"]
                )
            )
            if prop_row
            else {}
        )

    from scan2cad_recovery.gdt_engine import evaluate_full_gdt

    return evaluate_full_gdt(
        scan_points=pts,
        nominal_parameters=cad_data.get("parameters", prop_data.get("parameters", {})),
        measured_parameters=prop_data.get("parameters", cad_data.get("parameters", {})),
        position_tolerance_mm=position_tolerance_mm,
        flatness_tolerance_mm=flatness_tolerance_mm,
    )


@mcp.tool()
def cad_autotune_parameters(
    project_id: str,
    asset_id: str = "",
    grid_step_mm: float = 0.5,
) -> dict[str, Any]:
    """Report that Auto-Tune is unavailable until the selected CAD graph is preserved."""
    return {
        "status": "AUTOTUNE_UNAVAILABLE",
        "candidate_created": False,
        "reason": "FEATURE_GRAPH_PRESERVATION_REQUIRED",
    }


@mcp.tool()
def cad_detect_symmetry_and_patterns(
    project_id: str,
    asset_id: str = "",
    tolerance_mm: float = 0.5,
) -> dict[str, Any]:
    """Detect planar reflection symmetry and circular repetition patterns (bolt circles), synthesizing occluded ghost features and CadQuery arrays."""
    store = get_store()
    asset, path, scale = _get_project_asset(store, project_id, asset_id)
    raw = load_scan(path, asset["kind"])
    pts = raw * scale

    with store.connect() as c:
        prop_row = c.execute(
            "SELECT * FROM proposals WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        prop_data = (
            json.loads(
                store.read_checked(
                    project_id, prop_row["relative_path"], prop_row["sha256"]
                )
            )
            if prop_row
            else {}
        )

    from scan2cad_recovery.symmetry_engine import (
        detect_reflection_symmetry,
        detect_circular_patterns,
        synthesize_symmetry_cadquery,
    )

    sym_res = detect_reflection_symmetry(pts, tolerance_mm=tolerance_mm)

    feature_centers = []
    if prop_data:
        params = prop_data.get("parameters", {})
        pcd = params.get("pitch_circle_diameter", params.get("pitch_x", 0.0))
        if pcd > 5.0:
            rad = pcd / 2.0
            n = int(params.get("hole_count", 4))
            feature_centers = [
                [
                    round(rad * math.cos(i * 2.0 * math.pi / n), 3),
                    round(rad * math.sin(i * 2.0 * math.pi / n), 3),
                    10.0,
                ]
                for i in range(n)
            ]

    pat_res = (
        detect_circular_patterns(feature_centers)
        if feature_centers
        else {
            "is_pattern": False,
            "count": 0,
            "pitch_circle_diameter_mm": 0.0,
            "missing_instances_count": 0,
            "ghost_positions": [],
            "confidence": 0.0,
        }
    )

    cq_script = synthesize_symmetry_cadquery(sym_res, pat_res)
    return {
        "symmetry": sym_res,
        "pattern": pat_res,
        "cadquery_script": cq_script,
    }


@mcp.tool()
def cad_extract_section_sketch(
    project_id: str,
    normal: list[float] = [0.0, 0.0, 1.0],
    offset_d: float = 0.0,
    tolerance_mm: float = 0.05,
) -> dict[str, Any]:
    """Slice 3D mesh with an arbitrary plane and vectorize 2D contour into lines, circular arcs, SVG, and CadQuery sketch code."""
    store = get_store()
    with store.connect() as c:
        cad_row = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND kind='model.stl' ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        asset_row = c.execute(
            "SELECT a.*, cal.scale FROM assets a LEFT JOIN calibrations cal ON a.id=cal.asset_id WHERE a.project_id=? ORDER BY a.created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()

    import io
    import trimesh

    mesh = None

    if cad_row:
        raw_stl = store.read_checked(
            project_id, cad_row["relative_path"], cad_row["sha256"]
        )
        mesh = trimesh.load(io.BytesIO(raw_stl), file_type="stl")
    elif asset_row and asset_row["kind"] in ("mesh_ply", "mesh_stl", "mesh_obj"):
        mesh_path = store.path(project_id, asset_row["relative_path"])
        mesh = trimesh.load(mesh_path)
        scale = float(asset_row["scale"] or 1.0)
        if scale != 1.0:
            mesh.apply_scale(scale)  # type: ignore[no-untyped-call]
    else:
        raise ValueError("TRIANGLE_MESH_MISSING_FOR_SECTION")
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError("TRIANGLE_MESH_UNAVAILABLE_FOR_SECTION")

    from scan2cad_recovery.section_extractor import (
        slice_mesh_with_plane,
        auto_fit_2d_sketch,
        generate_svg_section,
    )

    seg2d, u_ax, v_ax = slice_mesh_with_plane(
        mesh.vertices,
        mesh.faces,
        normal=normal,
        offset_d=offset_d,
        plane_tolerance_mm=tolerance_mm,
    )
    sketch = auto_fit_2d_sketch(seg2d, linear_tolerance_mm=0.2, arc_tolerance_mm=0.3)
    svg_doc = generate_svg_section(sketch["primitives"], sketch.get("extents"))

    return {
        "primitives": sketch["primitives"],
        "line_count": sketch["line_count"],
        "arc_count": sketch["arc_count"],
        "total_perimeter_mm": sketch["total_perimeter_mm"],
        "cadquery_sketch": sketch["cadquery_sketch"],
        "extents": sketch.get("extents"),
        "svg_data": svg_doc,
        "plane": {"normal": normal, "offset_d": offset_d},
    }


@mcp.tool()
def geometry_measure_distance(point1: list[float], point2: list[float]) -> dict[str, Any]:
    """Compute Euclidean 3D distance and vector components between two coordinates."""
    p1 = np.array(point1, dtype=np.float64)
    p2 = np.array(point2, dtype=np.float64)
    delta = p2 - p1
    dist = float(np.linalg.norm(delta))
    return {
        "distance_mm": dist,
        "delta": delta.tolist(),
        "manhattan_mm": float(np.sum(np.abs(delta))),
    }


@mcp.tool()
def cad_list_candidates(project_id: str) -> dict[str, Any]:
    """List generated CAD candidates, parameter revisions, and built artifacts for a project."""
    store = get_store()
    with store.connect() as c:
        artifacts = c.execute(
            "SELECT candidate_id, kind, relative_path, sha256, created_at FROM artifacts WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
        groups: dict[str, list[dict[str, Any]]] = {}
        for a in artifacts:
            item = dict(a)
            groups.setdefault(a["candidate_id"], []).append(item)
        comparisons = annotate_candidate_geometry(
            [
                {
                    "candidate_id": candidate_id,
                    "created_at": min(
                        (item["created_at"] for item in items), default=""
                    ),
                    "artifacts": {
                        item["kind"]: {"sha256": item["sha256"]} for item in items
                    },
                }
                for candidate_id, items in groups.items()
            ]
        )
        return {
            "status": "OK",
            "project_id": project_id,
            "candidates": groups,
            "geometry_comparisons": {
                item["candidate_id"]: item["geometry_comparison"]
                for item in comparisons
            },
        }


@mcp.tool()
def cad_export_dxf(project_id: str, candidate_id: str) -> dict[str, Any]:
    """Create a checked DXF artifact for one validated CAD candidate."""
    store = get_store()
    try:
        model, candidate = _candidate_export_inputs(store, project_id, candidate_id)
    except KeyError as exc:
        return {"status": "NOT_FOUND", "candidate_id": candidate_id, "error": str(exc)}
    except (Corrupt, ValueError) as exc:
        return {
            "status": "INTEGRITY_ERROR",
            "candidate_id": candidate_id,
            "error": str(exc),
        }
    validation = cad_validate(project_id, candidate_id)
    if validation.get("status") != "VALID":
        return {
            "status": "CANDIDATE_NOT_VALIDATED",
            "candidate_id": candidate_id,
            "validation": validation,
        }
    try:
        from .dxf_exporter import export_cad_to_dxf

        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-dxf-") as tmp:
            out = Path(tmp) / "model.dxf"
            export_cad_to_dxf(
                model["family"],
                model.get("parameters", {}),
                out,
            )
            payload = out.read_bytes()
        return _persist_candidate_export(
            store,
            project_id,
            candidate_id,
            "model.dxf",
            "model.dxf",
            payload,
            validation,
        )
    except Exception as exc:
        return {
            "status": "EXPORT_FAILED",
            "candidate_id": candidate_id,
            "format": "DXF",
            "error": str(exc),
        }


@mcp.tool()
def cad_generate_2d_drawing(project_id: str, candidate_id: str) -> dict[str, Any]:
    """Generate engineering 2D technical drawing (ISO 128 multi-view) with SVG/DXF for one candidate."""
    store = get_store()
    try:
        model, candidate = _candidate_export_inputs(store, project_id, candidate_id)
    except KeyError as exc:
        return {"status": "NOT_FOUND", "candidate_id": candidate_id, "error": str(exc)}
    except (Corrupt, ValueError) as exc:
        return {
            "status": "INTEGRITY_ERROR",
            "candidate_id": candidate_id,
            "error": str(exc),
        }
    try:
        from .drawing_generator import TechnicalDrawingGenerator

        gen = TechnicalDrawingGenerator(
            model,
            family=model["family"],
            part_name=f"Part {candidate_id[:8]}",
        )
        dwg = gen.generate_json_drawing()
        svg = gen.render_svg()
        return {
            "status": "DRAWING_GENERATED",
            "project_id": project_id,
            "candidate_id": candidate_id,
            "standard": dwg["standard"],
            "projection": dwg["projection"],
            "dimensions_summary": dwg["dimensions_summary"],
            "views_count": len(dwg["views"]),
            "svg_preview": svg[:500] + "... (truncated)",
        }
    except Exception as exc:
        return {
            "status": "DRAWING_FAILED",
            "candidate_id": candidate_id,
            "error": str(exc),
        }


@mcp.tool()
def cad_export_bundle(project_id: str, candidate_id: str) -> dict[str, Any]:
    """Package the checked candidate deliverables and DXF into a local ZIP artifact."""
    import io
    import zipfile

    store = get_store()
    try:
        model, rows = _candidate_export_inputs(
            store, project_id, candidate_id, include_rows=True
        )
    except KeyError as exc:
        return {"status": "NOT_FOUND", "candidate_id": candidate_id, "error": str(exc)}
    except (Corrupt, ValueError) as exc:
        return {
            "status": "INTEGRITY_ERROR",
            "candidate_id": candidate_id,
            "error": str(exc),
        }
    validation = cad_validate(project_id, candidate_id)
    if validation.get("status") != "VALID":
        return {
            "status": "CANDIDATE_NOT_VALIDATED",
            "candidate_id": candidate_id,
            "validation": validation,
        }
    payloads = {}
    allowed = {
        "model.step",
        "model.stl",
        "model.cad.json",
        "model.py",
        "validation.json",
        "lineage.json",
        "deviation_report.json",
        "deviation_heatmap.ply",
    }
    try:
        for kind, row in rows.items():
            if kind in allowed:
                payloads[kind] = store.read_checked(
                    project_id, row["relative_path"], row["sha256"]
                )
        from .dxf_exporter import export_cad_to_dxf

        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-bundle-") as tmp:
            dxf_path = Path(tmp) / "model.dxf"
            export_cad_to_dxf(
                model["family"],
                model.get("parameters", {}),
                dxf_path,
            )
            payloads["model.dxf"] = dxf_path.read_bytes()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in sorted(payloads):
                archive.writestr(name, payloads[name])
        return _persist_candidate_export(
            store,
            project_id,
            candidate_id,
            "candidate.zip",
            "candidate.zip",
            buffer.getvalue(),
            validation,
        )
    except Exception as exc:
        return {
            "status": "EXPORT_FAILED",
            "candidate_id": candidate_id,
            "format": "ZIP",
            "error": str(exc),
        }


@mcp.tool()
def cad_export_metrology_report(project_id: str, candidate_id: str) -> dict[str, Any]:
    """Export a plain-language deviation report only when scan measurements are stored."""
    from html import escape

    store = get_store()
    try:
        model, _ = _candidate_export_inputs(store, project_id, candidate_id)
    except KeyError as exc:
        return {"status": "NOT_FOUND", "candidate_id": candidate_id, "error": str(exc)}
    except (Corrupt, ValueError) as exc:
        return {
            "status": "INTEGRITY_ERROR",
            "candidate_id": candidate_id,
            "error": str(exc),
        }
    metrology = model.get("metrology")
    if not isinstance(metrology, dict) or not any(
        key in metrology
        for key in (
            "rms_deviation_mm",
            "mean_deviation_mm",
            "max_deviation_mm",
            "max_absolute_deviation_mm",
        )
    ):
        return {
            "status": "NEEDS_METROLOGY_DATA",
            "candidate_id": candidate_id,
            "message": "Kandidát neobsahuje uložené měření odchylek ze skenu.",
        }
    metrics = []
    for key in (
        "rms_deviation_mm",
        "mean_deviation_mm",
        "max_deviation_mm",
        "max_absolute_deviation_mm",
        "point_count",
    ):
        value = metrology.get(key)
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            metrics.append(
                f"<dt>{escape(key.replace('_', ' '))}</dt><dd>{escape(str(value))}</dd>"
            )
    if not metrics:
        return {
            "status": "NEEDS_METROLOGY_DATA",
            "candidate_id": candidate_id,
            "message": "Měřicí data neobsahují použitelnou číselnou hodnotu.",
        }
    html_doc = (
        '<!doctype html><html lang="cs"><meta charset="utf-8"><title>Odchylky kandidáta</title>'
        "<style>body{font:16px system-ui;max-width:760px;margin:48px auto;padding:0 20px;color:#17202a}"
        "dl{display:grid;grid-template-columns:1fr 1fr;gap:12px}dd{margin:0;font-weight:600}</style>"
        f"<h1>Kontrolní přehled odchylek</h1><p>Kandidát <code>{escape(candidate_id)}</code></p>"
        f"<dl>{''.join(metrics)}</dl><p>Tento přehled shrnuje uložená výpočtová data. "
        "Není to fyzické měření ani ISO certifikát.</p></html>"
    ).encode("utf-8")
    validation = cad_validate(project_id, candidate_id)
    if validation.get("status") != "VALID":
        return {
            "status": "CANDIDATE_NOT_VALIDATED",
            "candidate_id": candidate_id,
            "validation": validation,
        }
    return _persist_candidate_export(
        store,
        project_id,
        candidate_id,
        "metrology-report.html",
        "metrology-report.html",
        html_doc,
        validation,
    )


def _candidate_export_inputs(
    store: Store, project_id: str, candidate_id: str, *, include_rows: bool = False
) -> tuple[dict[str, Any], dict[str, Any]]:
    import re

    if not re.fullmatch(r"cad-[a-f0-9]{24}", candidate_id):
        raise KeyError("CANDIDATE_NOT_FOUND")
    with store.connect() as connection:
        store.project(connection, project_id)
        rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=?",
            (project_id, candidate_id),
        ).fetchall()
    by_kind = {row["kind"]: dict(row) for row in rows}
    if (
        "model.cad.json" not in by_kind
        or "model.step" not in by_kind
        or "validation.json" not in by_kind
    ):
        raise KeyError("CANDIDATE_ARTIFACTS_INCOMPLETE")
    raw = store.read_checked(
        project_id,
        by_kind["model.cad.json"]["relative_path"],
        by_kind["model.cad.json"]["sha256"],
    )
    model = json.loads(raw)
    if (
        not isinstance(model, dict)
        or not isinstance(model.get("family"), str)
        or not isinstance(model.get("parameters"), dict)
        or not model["parameters"]
    ):
        raise Corrupt("CANDIDATE_CAD_IR_INVALID")
    return (model, by_kind) if include_rows else (model, by_kind["model.cad.json"])


def _persist_candidate_export(
    store: Store,
    project_id: str,
    candidate_id: str,
    kind: str,
    filename: str,
    payload: bytes,
    validation: dict[str, Any],
) -> dict[str, Any]:
    relative = f"cad/{candidate_id}/{filename}"
    digest = hashlib.sha256(payload).hexdigest()
    with store.transaction() as connection:
        store.project(connection, project_id)
        existing = connection.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind=? ORDER BY created_at DESC LIMIT 1",
            (project_id, candidate_id, kind),
        ).fetchone()
        if existing:
            checked = store.read_checked(
                project_id, existing["relative_path"], existing["sha256"]
            )
            if hashlib.sha256(checked).hexdigest() != digest:
                return {
                    "status": "IMMUTABLE_EXPORT_CONFLICT",
                    "candidate_id": candidate_id,
                    "kind": kind,
                }
            artifact = dict(existing)
        else:
            stored_digest = store.publish(project_id, relative, payload)
            artifact_id = ident("artifact")
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    artifact_id,
                    project_id,
                    candidate_id,
                    kind,
                    relative,
                    stored_digest,
                    utc(),
                ),
            )
            artifact = {
                "id": artifact_id,
                "kind": kind,
                "relative_path": relative,
                "sha256": stored_digest,
            }
    path = _stored_path(store, project_id, artifact["relative_path"])
    return {
        "status": "READY",
        "candidate_status": "CANDIDATE",
        "validation_status": validation["status"],
        "candidate_id": candidate_id,
        "artifact_id": artifact["id"],
        "kind": kind,
        "path": str(path),
        "sha256": artifact["sha256"],
    }


@mcp.tool()
def cad_get_artifact(project_id: str, artifact_id: str) -> dict[str, Any]:
    """Return the verified local path and checksum for a generated CAD deliverable."""
    store = get_store()
    try:
        with store.connect() as c:
            artifact = store.row(c, "artifacts", artifact_id, project_id)
        path = _stored_path(store, project_id, artifact["relative_path"])
        try:
            payload = store.read_checked(
                project_id, artifact["relative_path"], artifact["sha256"]
            )
        except Corrupt as exc:
            if str(exc) == "REFERENCED_FILE_MISSING":
                return {"status": "NOT_FOUND", "artifact_id": artifact_id}
            raise
        if len(payload) > 100_000_000:
            return {"status": "ARTIFACT_TOO_LARGE", "artifact_id": artifact_id}
        digest = hashlib.sha256(payload).hexdigest()
        if digest != artifact["sha256"]:
            return {"status": "INTEGRITY_ERROR", "artifact_id": artifact_id}
        return {
            "status": "READY",
            "artifact_id": artifact_id,
            "kind": artifact["kind"],
            "path": str(path),
            "sha256": artifact["sha256"],
            "candidate_id": artifact["candidate_id"],
        }
    except Exception as exc:
        return {"status": "REFUSED", "error": str(exc)}


@mcp.tool()
def cad_get_parameters(project_id: str, candidate_id: str = "") -> dict[str, Any]:
    """Get editable parameter dictionary for the specified CAD candidate or latest proposal."""
    store = get_store()
    with store.connect() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id, "parameters": {}}
        if candidate_id:
            art = c.execute(
                "SELECT relative_path,sha256 FROM artifacts WHERE project_id = ? AND candidate_id = ? AND kind = 'model.cad.json'",
                (project_id, candidate_id),
            ).fetchone()
            if not art:
                return {
                    "status": "NOT_FOUND",
                    "project_id": project_id,
                    "candidate_id": candidate_id,
                    "parameters": {},
                }
            try:
                raw = store.read_checked(
                    project_id, art["relative_path"], art["sha256"]
                )
                model = json.loads(raw)
            except (Corrupt, OSError, ValueError, json.JSONDecodeError):
                return {
                    "status": "CORRUPT_CANDIDATE",
                    "project_id": project_id,
                    "candidate_id": candidate_id,
                }
            return {
                "status": "OK",
                "candidate_id": candidate_id,
                "parameters": model.get("parameters", {}),
            }
        prop = c.execute(
            "SELECT relative_path,sha256 FROM proposals WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if prop:
            try:
                raw = store.read_checked(
                    project_id, prop["relative_path"], prop["sha256"]
                )
                proposal = json.loads(raw)
            except (Corrupt, OSError, ValueError, json.JSONDecodeError):
                return {"status": "CORRUPT_CANDIDATE", "project_id": project_id}
            return {"status": "OK", "proposal": proposal}
    return {"status": "NOT_FOUND", "parameters": {}}


@mcp.tool()
def cad_copilot_propose(
    project_id: str,
    candidate_id: str,
    message: str,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Consult or propose candidate-bound parameter changes; never builds or mutates a candidate."""
    message = message.strip()
    if not message or len(message) > 1000:
        return {
            "status": "INVALID_REQUEST",
            "message": "Zadání musí mít 1 až 1000 znaků.",
        }
    store = get_store()
    with store.connect() as connection:
        try:
            project = store.project(connection, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
        row = connection.execute(
            "SELECT relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.cad.json'",
            (project_id, candidate_id),
        ).fetchone()
    if not row:
        return {
            "status": "NOT_FOUND",
            "project_id": project_id,
            "candidate_id": candidate_id,
        }

    try:
        cad_ir = json.loads(
            store.read_checked(project_id, row["relative_path"], row["sha256"])
        )
    except (Corrupt, OSError, ValueError, json.JSONDecodeError):
        return {"status": "CORRUPT_CANDIDATE", "candidate_id": candidate_id}

    if expected_revision is None:
        return {
            "status": "NEEDS_REVISION",
            "candidate_id": candidate_id,
            "message": "Při návrhu změny pošlete aktuální expected_revision.",
        }
    if project["revision"] != expected_revision:
        return {"status": "REVISION_CONFLICT", "current_revision": project["revision"]}

    family = cad_ir.get("family")
    required = {
        "PLATE_FOUR_HOLES": {
            "length",
            "width",
            "thickness",
            "hole_diameter",
            "pitch_x",
            "pitch_y",
        },
        "COAXIAL_THROUGH_BORE_SLEEVE": {"outer_radius", "bore_radius", "height"},
    }
    if family not in required:
        return {
            "status": "UNSUPPORTED_FAMILY",
            "family": family,
            "candidate_id": candidate_id,
        }

    from .cad_copilot import CadCopilot

    result = CadCopilot.tune_or_consult(
        user_message=message,
        family=family,
        current_parameters=cad_ir.get("parameters", {}),
        metrology=cad_ir.get("metrology"),
        primitives=cad_ir.get("primitives_detected", []),
    )
    if result.get("action") != "UPDATE_PARAMETERS":
        return {
            "status": "CONSULTATION",
            "candidate_id": candidate_id,
            "reply": result.get("reply", "K tomuto zadání nemám spolehlivý návrh."),
        }

    parameters = result.get("parameters")
    if not isinstance(parameters, dict) or set(parameters) != required[family]:
        return {
            "status": "NEEDS_REVIEW",
            "candidate_id": candidate_id,
            "reply": result.get(
                "reply", "Návrh neobsahuje úplnou sadu podporovaných rozměrů."
            ),
        }
    try:
        parameters = {key: float(parameters[key]) for key in required[family]}
    except (TypeError, ValueError, KeyError):
        return {
            "status": "NEEDS_REVIEW",
            "candidate_id": candidate_id,
            "reply": "Návrh obsahuje neplatný rozměr.",
        }
    if any(
        not math.isfinite(value) or value <= 0 or value > 5000
        for value in parameters.values()
    ):
        return {
            "status": "NEEDS_REVIEW",
            "candidate_id": candidate_id,
            "reply": "Návrh obsahuje rozměr mimo povolený rozsah.",
        }

    proposal = CandidateChangeService(store).propose_change(
        project_id, candidate_id, expected_revision, message, parameters
    )
    return {
        **proposal,
        "candidate_id": candidate_id,
        "reply": result.get("reply", "Připravil jsem návrh změny."),
        "requires_confirmation": True,
        "next_action": "Prohlédněte návrh a výslovně potvrďte novou revizi.",
    }


@mcp.tool()
def cad_change_preview(
    project_id: str, proposal_id: str, expected_revision: int
) -> dict[str, Any]:
    """Preview a persisted candidate change at the exact current project revision."""
    return CandidateChangeService(get_store()).preview_change(
        project_id, proposal_id, expected_revision
    )


@mcp.tool()
def cad_change_confirm(
    project_id: str,
    candidate_id: str,
    expected_revision: int,
    proposal_id: str,
    proposal_sha256: str,
    confirmed: bool,
) -> dict[str, Any]:
    """Build a new immutable candidate only after explicit hash-bound confirmation."""
    def builder(pid: str, revision: int, parameters: dict[str, Any], lineage: dict[str, Any]) -> dict[str, Any]:
        return cast(dict[str, Any], cad_rebuild(
            pid,
            family=lineage["family"],
            parameters=parameters,
            expected_revision=revision,
            candidate_change_lineage=lineage,
        ))

    return CandidateChangeService(get_store()).confirm_change(
        project_id,
        candidate_id,
        expected_revision,
        proposal_id,
        proposal_sha256,
        confirmed,
        builder,
    )


@mcp.tool()
def cad_change_reject(
    project_id: str,
    proposal_id: str,
    proposal_sha256: str,
    expected_revision: int,
) -> dict[str, Any]:
    """Persist dismissal of an exact candidate change proposal."""
    return CandidateChangeService(get_store()).reject_change(
        project_id, proposal_id, proposal_sha256, expected_revision
    )


@mcp.tool()
def cad_repair_propose(family: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """Propose safe corrections to explicit dimensions; never builds or mutates a candidate."""
    from .model_manager import RepairLoop

    result = RepairLoop.repair_parameters(family, parameters)
    result["candidate_modified"] = False
    if result.get("status") == "PROPOSAL":
        result["next_action"] = (
            "Zkontrolujte navržené rozměry a potvrďte je před sestavením kandidáta přes cad_rebuild."
        )
    return result


@mcp.tool()
def cad_rebuild(
    project_id: str,
    family: str = "PLATE_FOUR_HOLES",
    parameters: dict[str, Any] | None = None,
    expected_revision: int | None = None,
    candidate_change_lineage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and persist a CAD candidate from explicit dimensions; never guesses missing values."""
    if parameters is None:
        return {"status": "NEEDS_PARAMETERS", "family": family}
    required = {
        "PLATE_FOUR_HOLES": {
            "length",
            "width",
            "thickness",
            "hole_diameter",
            "pitch_x",
            "pitch_y",
        },
        "COAXIAL_THROUGH_BORE_SLEEVE": {"outer_radius", "bore_radius", "height"},
    }
    if family not in required:
        return {"status": "UNSUPPORTED_FAMILY", "family": family}
    missing = sorted(required[family] - set(parameters))
    if missing:
        return {"status": "NEEDS_PARAMETERS", "family": family, "missing": missing}
    try:
        doc = {key: float(parameters[key]) for key in required[family]}
    except (TypeError, ValueError, KeyError):
        return {"status": "INVALID_PARAMETERS"}
    if any(
        not math.isfinite(value) or value <= 0 or value > 5000 for value in doc.values()
    ):
        return {
            "status": "INVALID_PARAMETERS",
            "message": "Dimensions must be finite, positive, and at most 5000 mm.",
        }
    store = get_store()
    if expected_revision is None:
        return {
            "status": "REVISION_REQUIRED",
            "message": "Pošlete aktuální expected_revision.",
        }
    try:
        with store.connect() as connection:
            store.check(connection, project_id, expected_revision)
    except KeyError:
        return {"status": "NOT_FOUND", "project_id": project_id}
    except Conflict:
        return {"status": "REVISION_CONFLICT", "project_id": project_id}
    import tempfile

    candidate_id = ident("cad")
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp) / "out"
        try:
            res = (
                build_sleeve(doc, td)
                if family == "COAXIAL_THROUGH_BORE_SLEEVE"
                else build(doc, td)
            )
        except (BuildError, ValueError) as exc:
            return {"status": "BUILD_REFUSED", "error": str(exc), "family": family}
        names = (
            "model.step",
            "model.stl",
            "model.cad.json",
            "model.py",
            "validation.json",
        )
        blobs = {
            name: (td / name).read_bytes() for name in names if (td / name).is_file()
        }
        if (
            "model.step" not in blobs
            or "model.cad.json" not in blobs
            or "validation.json" not in blobs
        ):
            return {"status": "BUILD_INCOMPLETE", "family": family}
        ir = json.loads(blobs["model.cad.json"])
        ir["family"] = family
        blobs["model.cad.json"] = (
            json.dumps(ir, sort_keys=True, indent=2) + "\n"
        ).encode()
        lineage = dict(candidate_change_lineage or {})
        lineage.update(
            {
                "candidate_id": candidate_id,
                "family": family,
                "schema_version": 1,
                "status": "USER_CONFIRMED",
                "runtime_identity": _SERVER_IDENTITY,
            }
        )
        lineage.setdefault("engine", "MCP_EXPLICIT_DIMENSION_BUILD_V1")
        lineage.setdefault("source_frame_id", "PARAMETRIC_INPUT")
        blobs["lineage.json"] = (
            json.dumps(lineage, sort_keys=True, allow_nan=False, indent=2) + "\n"
        ).encode()
        written = []
        artifacts = {}
        try:
            with store.transaction() as c:
                project = store.check(c, project_id, expected_revision)
                if candidate_change_lineage is not None:
                    if expected_revision is None:
                        raise Conflict("PROJECT_REVISION_REQUIRED")
                    workflow = store.row(
                        c,
                        "workflows",
                        candidate_change_lineage.get("proposal_id", ""),
                        project_id,
                    )
                    proposal = json.loads(workflow["payload"])
                    proposal_sha = CandidateChangeService._proposal_sha(proposal)
                    if (
                        workflow["type"] != "CANDIDATE_CHANGE"
                        or workflow["status"] != "PROPOSED"
                        or proposal_sha
                        != candidate_change_lineage.get("proposal_sha256")
                        or proposal.get("candidate_id")
                        != candidate_change_lineage.get("parent_candidate_id")
                        or proposal.get("parameters") != doc
                    ):
                        raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
                    parent_ir, parent_lineage, parent_lineage_sha = (
                        CandidateChangeService(store)._candidate(
                            c,
                            project_id,
                            candidate_change_lineage["parent_candidate_id"],
                        )
                    )
                    if parent_lineage_sha != candidate_change_lineage.get(
                        "parent_lineage_sha256"
                    ):
                        raise Conflict("CANDIDATE_CHANGE_PARENT_STALE")
                    if parent_ir.get("family") != family:
                        raise Conflict("CANDIDATE_CHANGE_FAMILY_MISMATCH")
                for name, raw in blobs.items():
                    relative = f"cad/{candidate_id}/{name}"
                    digest = store.publish(project_id, relative, raw)
                    written.append(relative)
                    artifact_id = ident("artifact")
                    c.execute(
                        "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                        (
                            artifact_id,
                            project_id,
                            candidate_id,
                            name,
                            relative,
                            digest,
                            utc(),
                        ),
                    )
                    artifacts[name] = {
                        "id": artifact_id,
                        "sha256": digest,
                        "path": str(store.path(project_id, relative)),
                    }
                revision = store.bump(c, project_id, expected_revision)
                if candidate_change_lineage is not None:
                    c.execute(
                        "UPDATE workflows SET status='CONFIRMED',current_step=?,updated_at=? WHERE id=? AND project_id=? AND status='PROPOSED'",
                        (
                            candidate_id,
                            utc(),
                            candidate_change_lineage["proposal_id"],
                            project_id,
                        ),
                    )
                    store.event(
                        c,
                        project_id,
                        "CAD_REBUILT",
                        {
                            "proposal_id": candidate_change_lineage["proposal_id"],
                            "parent_candidate_id": candidate_change_lineage[
                                "parent_candidate_id"
                            ],
                            "candidate_id": candidate_id,
                            "changed_parameters": candidate_change_lineage[
                                "changed_parameters"
                            ],
                            "validation_status": res.get("status"),
                        },
                    )
                else:
                    store.event(
                        c,
                        project_id,
                        "MCP_CAD_BUILT",
                        {
                            "candidate_id": candidate_id,
                            "family": family,
                            "validation": res.get("status"),
                        },
                    )
        except Exception as exc:
            for relative in written:
                store.path(project_id, relative).unlink(missing_ok=True)
            return {"status": "PERSIST_REFUSED", "error": str(exc)}
        return {
            "status": "BUILT",
            "project_id": project_id,
            "candidate_id": candidate_id,
            "family": family,
            "volume_mm3": res["volume_mm3"],
            "expected_volume_mm3": res["expected_analytic_volume_mm3"],
            "revision": revision,
            "artifacts": artifacts,
            "validation": res,
        }


@mcp.tool()
def cad_confirm(
    project_id: str,
    candidate_id: str,
    candidate_sha256: str,
    expected_revision: int,
) -> dict[str, Any]:
    """Explicitly confirm one freshly validated B-Rep candidate by its exact STEP hash."""
    store = get_store()
    try:
        return confirm_candidate(
            store,
            project_id,
            candidate_id,
            expected_revision=expected_revision,
            candidate_sha256=candidate_sha256,
        )
    except Conflict as exc:
        return {
            "status": "CONFIRMATION_REFUSED",
            "project_id": project_id,
            "candidate_id": candidate_id,
            "reason": str(exc),
        }
    except Exception as exc:
        return {
            "status": "CONFIRMATION_REFUSED",
            "project_id": project_id,
            "candidate_id": candidate_id,
            "reason": str(exc)[:200],
        }


@mcp.tool()
def cad_validate(project_id: str, candidate_id: str = "") -> dict[str, Any]:
    """Read a stored STEP candidate and report actual OCCT validity and solid count."""

    store = get_store()
    with store.connect() as c:
        if candidate_id:
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.step'",
                (project_id, candidate_id),
            ).fetchone()
        else:
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND kind='model.step' ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
    if not row:
        return {
            "status": "NOT_FOUND",
            "project_id": project_id,
            "candidate_id": candidate_id or None,
        }
    try:
        validation = validate_candidate_geometry(
            store, project_id, row["candidate_id"]
        )
        candidate_sha256 = None
        try:
            candidate_sha256 = row["sha256"]
        except (KeyError, IndexError):
            pass
        validation = candidate_validation_response(
            store,
            project_id,
            row["candidate_id"],
            validation,
            candidate_sha256=candidate_sha256,
        )
        unknown_regions = _cad_candidate_unknown_regions(
            store, project_id, row["candidate_id"], validation.get("unknown_regions")
        )
        validation_scope = (
            "AP242 síťový STEP porovnaný s kandidátním STL; otevřený povrch, bez B-Rep tělesa"
            if validation.get("surface_representation") == "TESSELLATED_AP242"
            else "STEP B-Rep topologie a objem; bez tvrzení o fyzické metrologii"
        )
        return {
            **validation,
            **unknown_regions,
            "project_id": project_id,
            "candidate_id": row["candidate_id"],
            "solid_count": validation.get("solid_count"),
            "validation_scope": validation_scope,
        }
    except Exception as exc:
        return {
            "status": "VALIDATION_ERROR",
            "project_id": project_id,
            "candidate_id": row["candidate_id"],
            "error": str(exc),
        }


def _cad_candidate_unknown_regions(
    store: Store,
    project_id: str,
    candidate_id: str,
    fallback_regions: Any = None,
) -> dict[str, Any]:
    reason = "LINEAGE_UNAVAILABLE"
    try:
        with store.connect() as c:
            row = c.execute(
                "SELECT relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='lineage.json'",
                (project_id, candidate_id),
            ).fetchone()
        if row is not None:
            raw = store.read_checked(project_id, row["relative_path"], row["sha256"])
            lineage = json.loads(raw)
            regions = (
                lineage.get("unknown_regions") if isinstance(lineage, dict) else None
            )
            if isinstance(regions, list):
                return {
                    "unknown_regions": regions,
                    "unknown_regions_status": "AVAILABLE",
                    "unknown_regions_source": "LINEAGE",
                }
            reason = "NOT_RECORDED"
    except Exception:
        reason = "LINEAGE_UNAVAILABLE"
    if isinstance(fallback_regions, list):
        return {
            "unknown_regions": fallback_regions,
            "unknown_regions_status": "AVAILABLE",
            "unknown_regions_source": "VALIDATION",
        }
    return {
        "unknown_regions": None,
        "unknown_regions_status": "UNKNOWN",
        "unknown_regions_source": None,
        "unknown_regions_reason": reason,
    }


@mcp.tool()
def question_get_pending(project_id: str, asset_id: str = "") -> dict[str, Any]:
    """Return persisted clarification questions; create a scale question when an asset is uncalibrated."""
    store = get_store()
    with store.connect() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
        asset = (
            c.execute(
                "SELECT id FROM assets WHERE project_id=? AND id=?",
                (project_id, asset_id),
            ).fetchone()
            if asset_id
            else c.execute(
                "SELECT id FROM assets WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        if not asset:
            status = "NOT_FOUND" if asset_id else "NO_SCAN"
            return {
                "status": status,
                "project_id": project_id,
                "asset_id": asset_id or None,
                "pending_questions": [],
            }
        calibrated = c.execute(
            "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, asset["id"]),
        ).fetchone()
        existing_rows = c.execute(
            "SELECT options FROM questions WHERE project_id=? AND status='PENDING' ORDER BY created_at",
            (project_id,),
        ).fetchall()
        has_existing_for_asset = any(
            (json.loads(row["options"]) if row["options"] else {}).get("asset_id")
            == asset["id"]
            for row in existing_rows
        )
    if not calibrated and not has_existing_for_asset:
        qid = ident("question")
        prompt = "Kolik milimetrů odpovídá jedné jednotce skenu a podle jaké fyzické reference?"
        options = {
            "field": "scale_mm_per_source_unit",
            "asset_id": asset["id"],
            "answer_format": {
                "scale_mm_per_source_unit": "number",
                "reference_id": "string",
            },
        }
        with store.transaction() as c:
            project = store.project(c, project_id)
            still_uncalibrated = (
                c.execute(
                    "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
                    (project_id, asset["id"]),
                ).fetchone()
                is None
            )
            prior_rows = c.execute(
                "SELECT options FROM questions WHERE project_id=? AND status='PENDING'",
                (project_id,),
            ).fetchall()
            prior_for_asset = any(
                (json.loads(row["options"]) if row["options"] else {}).get("asset_id")
                == asset["id"]
                for row in prior_rows
            )
            if still_uncalibrated and not prior_for_asset:
                c.execute(
                    "INSERT INTO questions(id,project_id,workflow_id,prompt,status,options,created_at) VALUES(?,?,NULL,?,'PENDING',?,?)",
                    (
                        qid,
                        project_id,
                        prompt,
                        json.dumps(options, sort_keys=True),
                        utc(),
                    ),
                )
                store.event(
                    c,
                    project_id,
                    "CLARIFICATION_REQUESTED",
                    {"question_id": qid, "asset_id": asset["id"]},
                )
    with store.connect() as c:
        rows = c.execute(
            "SELECT * FROM questions WHERE project_id=? AND status='PENDING' ORDER BY created_at",
            (project_id,),
        ).fetchall()
    if asset_id:
        rows = [
            row
            for row in rows
            if (json.loads(row["options"]) if row["options"] else {}).get("asset_id")
            == asset_id
        ]
    return {
        "status": "OK",
        "project_id": project_id,
        "pending_questions": [
            {
                "id": r["id"],
                "prompt": r["prompt"],
                "options": json.loads(r["options"]) if r["options"] else None,
            }
            for r in rows
        ],
    }


@mcp.tool()
def question_resolve(project_id: str, question_id: str, answer: str) -> dict[str, Any]:
    """Persist the answer; scale questions require a confirmed scale and physical reference."""
    store = get_store()
    try:
        payload = json.loads(answer)
    except (TypeError, ValueError):
        payload = None
    with store.transaction() as c:
        try:
            project = store.project(c, project_id)
            question = store.row(c, "questions", question_id, project_id)
        except KeyError:
            return {
                "status": "NOT_FOUND",
                "project_id": project_id,
                "question_id": question_id,
            }
        if question["status"] != "PENDING":
            return {
                "status": "NOT_PENDING",
                "project_id": project_id,
                "question_id": question_id,
            }
        options = json.loads(question["options"]) if question["options"] else {}
        workflow_id = question["workflow_id"]
        surface_answer = None
        resume_scan_asset = None
        workflow = None
        workflow_payload = None
        if options.get("field") == "surface_topology":
            if not workflow_id:
                return {
                    "status": "QUESTION_WORKFLOW_REQUIRED",
                    "project_id": project_id,
                    "question_id": question_id,
                }
            from scan2cad_recovery.question_contracts import (
                validate_surface_question_answer,
            )

            try:
                surface_answer = validate_surface_question_answer(payload)
            except ValueError:
                return {
                    "status": "INVALID_ANSWER",
                    "required": {
                        "intent": [
                            "ADD_SCAN",
                            "KNOWN_DIMENSION",
                            "INTENTIONAL_OPEN_BOUNDARY",
                        ],
                        "KNOWN_DIMENSION": {
                            "feature": ["THICKNESS", "HOLE_DIAMETER"],
                            "value_mm": "finite positive number",
                        },
                        "ADD_SCAN": {
                            "asset_id": "calibrated confirmed merge containing the original scan"
                        },
                        "INTENTIONAL_OPEN_BOUNDARY": {
                            "details": "non-empty description"
                        },
                    },
                }
            workflow = c.execute(
                "SELECT * FROM workflows WHERE id=? AND project_id=?",
                (workflow_id, project_id),
            ).fetchone()
            if not workflow or workflow["status"] != "WAITING_FOR_INPUT":
                return {
                    "status": "WORKFLOW_NOT_WAITING",
                    "project_id": project_id,
                    "workflow_id": workflow_id,
                }
            try:
                workflow_payload = json.loads(workflow["payload"])
                source_asset = store.row(c, "assets", options["asset_id"], project_id)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                return {
                    "status": "WORKFLOW_BINDING_INVALID",
                    "project_id": project_id,
                    "workflow_id": workflow_id,
                }
            source_state = workflow_payload.get("scan_to_cad")
            if (
                source_asset["sha256"] != options.get("asset_sha256")
                or not isinstance(source_state, dict)
                or source_state.get("asset_id") != options["asset_id"]
                or source_state.get("asset_sha256") != options.get("asset_sha256")
            ):
                return {
                    "status": "SOURCE_CHANGED",
                    "project_id": project_id,
                    "workflow_id": workflow_id,
                    "asset_id": options["asset_id"],
                }
            if surface_answer["intent"] == "ADD_SCAN":
                try:
                    scan_asset = store.row(
                        c, "assets", surface_answer["asset_id"], project_id
                    )
                except KeyError:
                    return {
                        "status": "INVALID_ANSWER",
                        "required": {
                            "asset_id": "calibrated confirmed merge containing the original scan"
                        },
                    }
                if not c.execute(
                    "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
                    (project_id, scan_asset["id"]),
                ).fetchone():
                    return {
                        "status": "INVALID_ANSWER",
                        "required": {
                            "asset_id": "calibrated confirmed merge containing the original scan"
                        },
                    }
                try:
                    prior_registration = multiscan_asset_provenance(
                        store,
                        project_id,
                        source_asset,
                    )
                    resumed_registration = multiscan_asset_provenance(
                        store,
                        project_id,
                        dict(scan_asset),
                    )
                except Corrupt as exc:
                    return {
                        "status": "REGISTRATION_INVALID",
                        "reason": str(exc),
                        "workflow_id": workflow_id,
                        "asset_id": scan_asset["id"],
                    }
                prior_source_ids = set(
                    prior_registration["source_asset_ids"]
                    if prior_registration
                    else [source_asset["id"]]
                )
                registered_source_ids = set(
                    resumed_registration["source_asset_ids"]
                    if resumed_registration
                    else []
                )
                if not resumed_registration or not prior_source_ids.issubset(
                    registered_source_ids
                ):
                    return {
                        "status": "REGISTRATION_REQUIRED",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                        "question_id": question_id,
                        "source_asset_id": source_asset["id"],
                        "asset_id": scan_asset["id"],
                        "required": "confirmed calibrated merge containing every source already in this workflow",
                    }
                resume_scan_asset = {
                    "asset_id": scan_asset["id"],
                    "asset_sha256": scan_asset["sha256"],
                }
            else:
                resume_scan_asset = {
                    "asset_id": source_asset["id"],
                    "asset_sha256": source_asset["sha256"],
                }
        if options.get("field") == "scale_mm_per_source_unit":
            if not isinstance(payload, dict):
                return {
                    "status": "INVALID_ANSWER",
                    "required": options["answer_format"],
                }
            try:
                scale = float(payload["scale_mm_per_source_unit"])
                reference = str(payload["reference_id"]).strip()
            except (KeyError, TypeError, ValueError):
                return {
                    "status": "INVALID_ANSWER",
                    "required": options["answer_format"],
                }
            if not math.isfinite(scale) or scale <= 0 or not reference:
                return {
                    "status": "INVALID_ANSWER",
                    "required": options["answer_format"],
                }
            aid = options["asset_id"]
            store.row(c, "assets", aid, project_id)
            if c.execute(
                "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, aid),
            ).fetchone():
                return {"status": "ALREADY_CALIBRATED", "question_id": question_id}
            evidence = json.dumps(
                {
                    "method": "USER_CONFIRMED_REFERENCE",
                    "reference_id": reference,
                    "scale_mm_per_source_unit": scale,
                    "uncertainty": "UNKNOWN",
                },
                sort_keys=True,
            )
            c.execute(
                "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                (aid, project_id, scale, reference, utc(), evidence),
            )
            revision = store.bump(c, project_id, project["revision"])
        else:
            if surface_answer is not None:
                if not isinstance(workflow_payload, dict):
                    return {
                        "status": "WORKFLOW_BINDING_INVALID",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                    }
                resolved = workflow_payload.setdefault("resolved_questions", {})
                provenance = workflow_payload.setdefault("answer_provenance", {})
                resolved[question_id] = surface_answer
                provenance[question_id] = "USER_ASSERTED_NOT_VERIFIED"
                workflow_payload["resume_question_id"] = question_id
                workflow_payload["resume_scan_asset"] = resume_scan_asset
                workflow_payload["next_action"] = "RESUME_SCAN_TO_CAD"
                revision = store.bump(c, project["id"], project["revision"])
                c.execute(
                    "UPDATE workflows SET status='RUNNING',current_step='RESUME_SCAN_TO_CAD',payload=?,updated_at=? "
                    "WHERE id=? AND project_id=? AND status='WAITING_FOR_INPUT'",
                    (
                        json.dumps(workflow_payload, sort_keys=True, allow_nan=False),
                        utc(),
                        workflow_id,
                        project_id,
                    ),
                )
            else:
                revision = project["revision"]
        stored_answer = (
            json.dumps(surface_answer, sort_keys=True, allow_nan=False)
            if surface_answer is not None
            else answer
        )
        c.execute(
            "UPDATE questions SET status='RESOLVED',answer=?,resolved_at=? WHERE id=? AND status='PENDING'",
            (stored_answer, utc(), question_id),
        )
        event_answer = (
            surface_answer if surface_answer is not None else payload or answer
        )
        store.event(
            c,
            project_id,
            "QUESTION_RESOLVED",
            {
                "question_id": question_id,
                "answer": event_answer,
                "answer_provenance": "USER_ASSERTED_NOT_VERIFIED"
                if surface_answer is not None
                else None,
                "workflow_id": workflow_id,
            },
        )
        if workflow_id and surface_answer is None:
            c.execute(
                "UPDATE workflows SET status='RUNNING',updated_at=? WHERE id=? AND status='WAITING_FOR_INPUT'",
                (utc(), workflow_id),
            )
    return {
        "status": "RESOLVED",
        "project_id": project_id,
        "question_id": question_id,
        "answer": surface_answer if surface_answer is not None else payload or answer,
        "workflow_id": workflow_id,
        "next_action": "RESUME_SCAN_TO_CAD" if surface_answer is not None else None,
        "revision": revision,
    }


@mcp.tool()
def workflow_create(
    project_id: str,
    workflow_type: str = "REVERSE_ENGINEERING",
    parameters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a project-bound workflow and persist the orchestrator's next action."""
    try:
        request = WorkflowCreateRequest.model_validate(
            {
                "workflow_type": workflow_type,
                "parameters": {} if parameters is None else parameters,
            }
        )
        json.dumps(request.parameters, sort_keys=True, allow_nan=False)
    except ValidationError as exc:
        errors = [
            {"field": ".".join(str(part) for part in item["loc"]), "code": item["type"]}
            for item in exc.errors()
        ]
        return {
            "status": "INVALID_REQUEST",
            "errors": errors,
            "allowed_workflow_types": [
                "REVERSE_ENGINEERING",
                "DESIGN_AROUND",
                "BATCH_REBUILD",
                "ADAPTIVE_RECONSTRUCTION",
            ],
        }
    except (TypeError, ValueError):
        return {
            "status": "INVALID_REQUEST",
            "message": "Parameters must contain finite JSON values.",
        }

    store = get_store()
    is_adaptive = (
        request.workflow_type == "ADAPTIVE_RECONSTRUCTION"
        or bool(request.parameters.get("adaptive", False))
        or request.parameters.get("mode") == "ADAPTIVE_RECONSTRUCTION"
    )
    if is_adaptive:
        from scan2cad_recovery.adaptive.workflow_service import (
            record_mcp_access,
            start_adaptive_workflow,
        )

        record_mcp_access(
            store, "workflow_create", project_id, scope="adaptive_workflow_start"
        )
        try:
            res = start_adaptive_workflow(
                store,
                project_id,
                request.parameters,
                workflow_type=request.workflow_type,
                run_async=False,
            )
            return {
                "status": "CREATED",
                "workflow_id": res["id"],
                "project_id": project_id,
                "type": request.workflow_type,
                "workflow_status": res["status"],
                "current_step": res["current_step"],
                "next_action": res["next_action"],
                "candidate_id": res.get("candidate_id"),
                "question_id": res.get("question_id"),
                "quality_metrics": res.get("quality_metrics", {}),
            }
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
    with store.transaction() as connection:
        try:
            store.project(connection, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
        calibrated = (
            connection.execute(
                "SELECT 1 FROM calibrations WHERE project_id=? LIMIT 1", (project_id,)
            ).fetchone()
            is not None
        )
        hypotheses = [
            dict(row)
            for row in connection.execute(
                "SELECT id FROM proposals WHERE project_id=?", (project_id,)
            ).fetchall()
        ]
        candidates = [
            dict(row)
            for row in connection.execute(
                "SELECT id, candidate_id, kind FROM artifacts WHERE project_id=?",
                (project_id,),
            ).fetchall()
        ]
        action = choose_next_action(
            WorkflowContext(
                project_id=project_id,
                scale_verified=calibrated,
                hypotheses=hypotheses,
                cad_candidates=candidates,
            )
        )
        workflow_status = "RUNNING" if action != "ASK_USER" else "WAITING_FOR_INPUT"
        workflow_id = ident("wf")
        now = utc()
        stored_payload = json.dumps(
            {"parameters": request.parameters, "next_action": action},
            sort_keys=True,
            allow_nan=False,
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                request.workflow_type,
                workflow_status,
                action,
                stored_payload,
                now,
                now,
            ),
        )
        store.event(
            connection,
            project_id,
            "WORKFLOW_CREATED",
            {
                "workflow_id": workflow_id,
                "type": request.workflow_type,
                "initial_step": action,
                "status": workflow_status,
            },
        )
    return {
        "status": "CREATED",
        "workflow_id": workflow_id,
        "project_id": project_id,
        "type": request.workflow_type,
        "workflow_status": workflow_status,
        "current_step": action,
        "next_action": action,
    }


@mcp.tool()
def workflow_get_status(project_id: str) -> dict[str, Any]:
    """Return persisted workflow records; never invent completion state."""
    store = get_store()
    with store.connect() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
        rows = c.execute(
            "SELECT * FROM workflows WHERE project_id=? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    if not rows:
        return {"status": "NO_WORKFLOW", "project_id": project_id, "workflows": []}

    def bound_preview(value: Any, parent_key: str = "") -> Any:
        """Bound coordinate-heavy preview arrays while preserving review metadata."""
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                result[key] = bound_preview(item, key)
                if (key == "display_points" or key.endswith("_preview")) and isinstance(
                    item, list
                ):
                    points = item
                    is_xyz = len(points) > 64 and all(
                        isinstance(point, (list, tuple))
                        and len(point) == 3
                        and all(
                            isinstance(coord, (int, float))
                            and not isinstance(coord, bool)
                            for coord in point
                        )
                        for point in points[: min(len(points), 32)]
                    )
                    if is_xyz:
                        indices = np.linspace(0, len(points) - 1, 64, dtype=np.int64)
                        result[key] = [points[int(index)] for index in indices]
                        result[f"{key}_original_count"] = len(points)
                        result[f"{key}_truncated"] = True
            return result
        if isinstance(value, list):
            return [bound_preview(item, parent_key) for item in value]
        return value

    return {
        "status": "OK",
        "project_id": project_id,
        "workflows": [
            {
                "id": r["id"],
                "type": r["type"],
                "status": r["status"],
                "current_step": r["current_step"],
                "payload": bound_preview(json.loads(r["payload"])),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ],
    }


@mcp.tool()
def workflow_pause(project_id: str, workflow_id: str | None = None) -> dict[str, Any]:
    """Pause project workflows or target one SMART/adaptive workflow through Studio API."""
    if workflow_id is not None:
        return _control_api_workflow(project_id, workflow_id, "pause")
    return _set_workflow_status(project_id, "RUNNING", "PAUSED", "WORKFLOW_PAUSED")


@mcp.tool()
def workflow_resume(project_id: str, workflow_id: str | None = None) -> dict[str, Any]:
    """Resume project workflows or target one SMART/adaptive workflow through Studio API."""
    if workflow_id is not None:
        return _control_api_workflow(project_id, workflow_id, "resume")
    return _set_workflow_status(project_id, "PAUSED", "RUNNING", "WORKFLOW_RESUMED")


@mcp.tool()
def workflow_cancel(project_id: str, workflow_id: str | None = None) -> dict[str, Any]:
    """Cancel project workflows or target one SMART/adaptive workflow through Studio API."""
    if workflow_id is not None:
        return _control_api_workflow(project_id, workflow_id, "cancel")
    return _set_workflow_status(
        project_id,
        ("RUNNING", "PAUSED", "WAITING_FOR_INPUT", "INTERRUPTED"),
        "CANCELLED",
        "WORKFLOW_CANCELLED",
    )


def _control_api_workflow(project_id: str, workflow_id: str, action: str) -> dict[str, Any]:
    """Use the API-owned lifecycle; never mutate targeted worker state in MCP."""
    if not project_id or not workflow_id:
        return {
            "status": "INVALID_REQUEST",
            "code": "PROJECT_AND_WORKFLOW_ID_REQUIRED",
        }
    endpoint = os.environ.get("SCAN2CAD_API_ENDPOINT")
    token = os.environ.get("SCAN2CAD_SESSION_TOKEN")
    if not endpoint or not token or "\r" in token or "\n" in token:
        return {
            "status": "API_CONTROL_UNAVAILABLE",
            "code": "API_CREDENTIALS_REQUIRED",
        }
    try:
        token.encode("latin-1")
        from scan2cad_recovery.workflow_cli import _endpoint, _redact, _request

        endpoint = _endpoint(endpoint)
    except (UnicodeEncodeError, ValueError):
        return {
            "status": "API_CONTROL_UNAVAILABLE",
            "code": "API_CONFIGURATION_INVALID",
        }

    status_code, status_response = _request(
        endpoint, token, workflow_id, "status", project_id, method="GET"
    )
    if status_code != 0:
        if (
            isinstance(status_response, dict)
            and status_response.get("http_status") == 404
        ):
            return {
                "status": "PROJECT_OR_WORKFLOW_NOT_FOUND",
                "project_id": project_id,
            }
        return {
            "status": "API_CONTROL_FAILED",
            **cast(dict[str, Any], _redact(status_response, token)),
        }
    status_body = status_response.get("body") if isinstance(status_response, dict) else None
    if not isinstance(status_body, dict):
        return {"status": "PROJECT_OR_WORKFLOW_NOT_FOUND", "project_id": project_id}
    status_body = cast(dict[str, Any], status_body)
    if status_body.get("project_id") != project_id:
        return {"status": "PROJECT_OR_WORKFLOW_NOT_FOUND", "project_id": project_id}
    if status_body.get("workflow_id") != workflow_id:
        return {"status": "API_RESPONSE_INVALID", "project_id": project_id}
    workflow_type = status_body.get("type")
    is_smart = workflow_type == "SMART_GPU_RECONSTRUCTION"
    result_code, response = _request(
        endpoint, token, workflow_id, action, None if is_smart else project_id
    )
    if result_code != 0:
        response_body = response.get("body") if isinstance(response, dict) else None
        error = (
            response_body.get("detail", response_body.get("error"))
            if isinstance(response_body, dict)
            else None
        )
        if isinstance(error, dict) and error.get("code") == "WORKFLOW_NOT_ADAPTIVE":
            return {
                "status": "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE",
                "project_id": project_id,
                "workflow_id": workflow_id,
                "type": _redact(workflow_type, token),
            }
        return {
            "status": "API_CONTROL_FAILED",
            "project_id": project_id,
            **cast(dict[str, Any], _redact(response, token)),
        }
    body = response.get("body") if isinstance(response, dict) else None
    if not isinstance(body, dict):
        return {"status": "API_RESPONSE_INVALID", "project_id": project_id}
    body = cast(dict[str, Any], body)
    if body.get("id", body.get("workflow_id")) != workflow_id or not body.get("status"):
        return {"status": "API_RESPONSE_INVALID", "project_id": project_id}
    return {**cast(dict[str, Any], _redact(body, token)), "project_id": project_id}


def _set_workflow_status(
    project_id: str, expected: str | tuple[str, ...], target: str, event: str
) -> dict[str, Any]:
    store = get_store()
    expected_states = (expected,) if isinstance(expected, str) else expected
    lifecycle_types = (
        "REVERSE_ENGINEERING",
        "DESIGN_AROUND",
        "BATCH_REBUILD",
    )
    with store.transaction() as c:
        try:
            store.project(c, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "project_id": project_id}
        placeholders = ",".join("?" for _ in expected_states)
        type_placeholders = ",".join("?" for _ in lifecycle_types)
        rows = c.execute(
            f"SELECT id,payload FROM workflows WHERE project_id=? AND status IN ({placeholders}) "
            f"AND type IN ({type_placeholders})",
            (project_id, *expected_states, *lifecycle_types),
        ).fetchall()
        ids = [
            row["id"]
            for row in rows
            if json.loads(row["payload"]).get("mode") != "ADAPTIVE_RECONSTRUCTION"
        ]
        if not ids:
            return {
                "status": "NO_MATCHING_WORKFLOW",
                "project_id": project_id,
                "expected_status": list(expected_states),
            }
        for row in rows:
            if row["id"] not in ids:
                continue
            payload = json.loads(row["payload"])
            payload.pop("_scan_to_cad_claim", None)
            c.execute(
                "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE project_id=? AND id=?",
                (target, json.dumps(payload, sort_keys=True), utc(), project_id, row["id"]),
            )
        store.event(c, project_id, event, {"workflow_ids": ids})
    return {"status": target, "project_id": project_id, "workflow_ids": ids}


@mcp.tool()
def cad_compile_ir(project_id: str, cad_ir: dict[str, Any]) -> dict[str, Any]:
    """Compile arbitrary CAD IR, persist its STEP/STL candidate, and return verified local artifact paths."""
    from scan2cad_recovery.cad_compiler import CadCompiler, CompilerError
    import tempfile

    try:
        compiler = CadCompiler(cad_ir)
        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-ir-") as tmp:
            report = compiler.export_all(Path(tmp) / "out")
            names = (
                "model.step",
                "model.stl",
                "model.cad.json",
                "model.py",
                "validation.json",
            )
            blobs = {
                name: (Path(tmp) / "out" / name).read_bytes()
                for name in names
                if (Path(tmp) / "out" / name).is_file()
            }
        if (
            "model.step" not in blobs
            or "model.cad.json" not in blobs
            or "validation.json" not in blobs
        ):
            return {"status": "COMPILE_INCOMPLETE", "project_id": project_id}
        store = get_store()
        candidate_id = ident("cad")
        blobs = with_compiler_lineage(
            candidate_id, blobs, engine="CAD_IR_COMPILER_V1"
        )
        artifacts = {}
        written = []
        with store.transaction() as c:
            project = store.project(c, project_id)
            for name, raw in blobs.items():
                relative = f"cad/{candidate_id}/{name}"
                digest = store.publish(project_id, relative, raw)
                written.append(relative)
                artifact_id = ident("artifact")
                c.execute(
                    "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                    (
                        artifact_id,
                        project_id,
                        candidate_id,
                        name,
                        relative,
                        digest,
                        utc(),
                    ),
                )
                artifacts[name] = {
                    "id": artifact_id,
                    "sha256": digest,
                    "path": str(store.path(project_id, relative)),
                }
            revision = store.bump(c, project_id, project["revision"])
            store.event(
                c,
                project_id,
                "MCP_CAD_IR_COMPILED",
                {
                    "candidate_id": candidate_id,
                    "validation_status": report.get("status"),
                },
            )
        return {
            "status": "COMPILED",
            "project_id": project_id,
            "candidate_id": candidate_id,
            "brep_valid": report.get("brep_valid"),
            "solid_count": report.get("solid_count"),
            "volume_mm3": report.get("volume_mm3"),
            "features_count": len(compiler.features),
            "result_feature_id": compiler.result_feature_id,
            "validation": report,
            "revision": revision,
            "artifacts": artifacts,
        }
    except CompilerError as e:
        return {"status": "REFUSED", "error": str(e), "project_id": project_id}
    except Exception as e:
        for relative in locals().get("written", []):
            get_store().path(project_id, relative).unlink(missing_ok=True)
        return {"status": "FAILED", "error": str(e), "project_id": project_id}


@mcp.tool()
def cad_compile_script(project_id: str, script_code: str) -> dict[str, Any]:
    """Disabled: agentic calls must use validated CAD IR via cad_compile_ir."""
    del script_code
    return {
        "status": "RAW_SCRIPT_EXECUTION_DISABLED",
        "project_id": project_id,
        "replacement": "cad_compile_ir",
    }


@mcp.tool()
def constraint_solve(
    parameters: dict[str, Any], constraints: list[dict[str, Any]], cad_ir: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Solve HARD, SOFT, RELATIONAL, and TOPOLOGICAL constraints (§21)."""
    from scan2cad_recovery.constraint_engine import (
        ConstraintSolver,
        Constraint,
        ConstraintConflictError,
    )

    try:
        c_objs = [Constraint.from_dict(c) for c in constraints]
        solver = ConstraintSolver(parameters, c_objs, cad_ir=cad_ir)
        result = solver.solve()
        return {"status": "SOLVED", **result}
    except ConstraintConflictError as e:
        return {"status": "CONFLICT", "error": str(e)}


@mcp.tool()
def reconstruct_arbitrary_object(
    input_path: str, output_dir: str, scale_mm: float | None = None
) -> dict[str, Any]:
    """Reconstruct a scan when its scale is known; otherwise ask for units or a physical reference first."""
    if scale_mm is None:
        return {
            "status": "NEEDS_SCALE",
            "question": "Jaké je ověřené měřítko v mm na jednotku vstupního scanu?",
        }
    if not math.isfinite(scale_mm) or scale_mm <= 0:
        return {"status": "INVALID_SCALE"}
    source = _approved_local_path(input_path)
    destination = _approved_local_path(output_dir, must_exist=False)
    if source is None or destination is None:
        return {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
    from scan2cad_recovery.general_reconstruction import (
        reconstruct_arbitrary_scan,
    )

    try:
        res = _with_gpu_admission(
            reconstruct_arbitrary_scan, source, destination, scale_mm=scale_mm
        )
        return {"status": "SUCCESS", **res}
    except Exception as e:
        return {"status": "ERROR", "error": str(e)}


@mcp.tool()
def smart_gpu_reconstruct_scan(
    input_path: str,
    output_dir: str,
    scale_mm: float | None = None,
    enable_design_intent: bool = True,
) -> dict[str, Any]:
    """Run reconstruction at a confirmed scale; serialize writers to its output directory.

    A `.scan2cad-workflow-locks` directory remains inside the approved
    output directory to fence concurrent MCP calls across processes.
    """
    if scale_mm is None:
        return {
            "status": "NEEDS_SCALE",
            "question": "Jaké je ověřené měřítko v mm na jednotku vstupního scanu?",
        }
    if not math.isfinite(scale_mm) or scale_mm <= 0:
        return {"status": "INVALID_SCALE"}
    source = _approved_local_path(input_path)
    destination = _approved_local_path(output_dir, must_exist=False)
    if source is None or destination is None:
        return {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
    attempt_lock = None
    result = {"status": "ERROR", "error": "OUTPUT_LOCK_FAILED"}
    try:
        roots: list[str | Path] = [_data_dir]
        roots.extend(
            Path(item)
            for item in os.environ.get("SCAN2CAD_ALLOWED_FILE_ROOTS", "").split(
                os.pathsep
            )
            if item.strip()
        )
        with create_directory_confined(destination, roots) as destination:
            destination = _approved_local_path(destination, must_exist=True)
            if destination is None or not destination.is_dir():
                result = {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
            else:
                output_key = "smart-gpu-output:" + os.path.normcase(
                    os.path.normpath(str(destination))
                )
                attempt_lock = WorkflowAttemptLock.acquire(destination, output_key)
                res = _with_gpu_admission(
                    lambda: _new_smart_gpu_engine().process_and_reconstruct(
                        source,
                        destination,
                        scale_mm=scale_mm,
                        enable_design_intent=enable_design_intent,
                    )
                )
                result = {"status": "SUCCESS", **res}
    except WorkflowAttemptBusy:
        result = {"status": "ERROR", "error": "OUTPUT_BUSY"}
    except ValueError as e:
        result = (
            {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
            if str(e) == "UNAPPROVED_LOCAL_PATH"
            else {"status": "ERROR", "error": str(e)}
        )
    except Exception as e:
        result = {"status": "ERROR", "error": str(e)}
    finally:
        if attempt_lock is not None:
            try:
                attempt_lock.release()
            except Exception as e:
                _logger.error(
                    "Could not release SMART output lock for %s: %s",
                    output_dir,
                    e,
                    exc_info=(type(e), e, e.__traceback__),
                )
                result = {
                    "status": "ERROR",
                    "error": f"OUTPUT_LOCK_RELEASE_FAILED:{e}",
                }
    return result


def _persist_surface_topology_question(
    project_id: str,
    asset_id: str,
    expected_revision: int,
    prompt: str,
    workflow_id: str = "",
) -> dict[str, Any]:
    """Bind a localized surface question to an immutable source and resumable workflow."""
    store = get_store()
    reuse_workflow = bool(workflow_id)
    workflow_id = workflow_id or ident("wf")
    question_id = ident("question")
    with store.transaction() as c:
        project = store.project(c, project_id)
        if int(project["revision"]) != expected_revision:
            return {
                "status": "STALE_REVISION",
                "current_revision": int(project["revision"]),
            }
        try:
            asset = store.row(c, "assets", asset_id, project_id)
        except KeyError:
            return {"status": "NOT_FOUND", "asset_id": asset_id}
        existing = c.execute(
            "SELECT q.id,q.workflow_id,q.prompt,q.options,w.status,w.payload "
            "FROM questions q JOIN workflows w ON w.id=q.workflow_id "
            "WHERE q.project_id=? AND q.status='PENDING' ORDER BY q.created_at DESC",
            (project_id,),
        ).fetchall()
        for row in existing:
            existing_options = json.loads(row["options"]) if row["options"] else {}
            existing_payload = json.loads(row["payload"])
            existing_source = existing_payload.get("scan_to_cad")
            if (
                row["status"] == "WAITING_FOR_INPUT"
                and existing_options.get("field") == "surface_topology"
                and existing_options.get("asset_id") == asset_id
                and existing_options.get("asset_sha256") == asset["sha256"]
                and isinstance(existing_source, dict)
                and existing_source.get("asset_id") == asset_id
                and existing_source.get("asset_sha256") == asset["sha256"]
            ):
                return {
                    "workflow_id": row["workflow_id"],
                    "question_id": row["id"],
                    "pending_question": {
                        "id": row["id"],
                        "prompt": row["prompt"],
                        "options": existing_options,
                    },
                }
        options = {
            "field": "surface_topology",
            "asset_id": asset_id,
            "asset_sha256": asset["sha256"],
            "answer_format": {
                "intent": ["ADD_SCAN", "KNOWN_DIMENSION", "INTENTIONAL_OPEN_BOUNDARY"],
                "KNOWN_DIMENSION": {
                    "feature": ["THICKNESS", "HOLE_DIAMETER"],
                    "value_mm": "finite positive number",
                },
                "ADD_SCAN": {
                    "asset_id": "calibrated confirmed merge containing the current scan"
                },
                "INTENTIONAL_OPEN_BOUNDARY": {"details": "non-empty description"},
            },
        }
        workflow_payload: dict[str, Any] = {
            "next_action": "ASK_USER",
            "scan_sources": [],
        }
        now = utc()
        if reuse_workflow:
            workflow = c.execute(
                "SELECT * FROM workflows WHERE id=? AND project_id=?",
                (workflow_id, project_id),
            ).fetchone()
            if (
                not workflow
                or workflow["status"] != "RUNNING"
                or workflow["current_step"] != "RESUME_SCAN_TO_CAD"
            ):
                return {"status": "WORKFLOW_NOT_RESUMABLE", "workflow_id": workflow_id}
            workflow_payload = json.loads(workflow["payload"])
            if not isinstance(workflow_payload, dict):
                return {"status": "WORKFLOW_BINDING_INVALID", "workflow_id": workflow_id}
            prior_source = workflow_payload.get("scan_to_cad")
            if isinstance(prior_source, dict):
                workflow_payload.setdefault("scan_sources", []).append(prior_source)
            workflow_payload["scan_to_cad"] = {
                "asset_id": asset_id,
                "asset_sha256": asset["sha256"],
                "project_revision": expected_revision,
            }
            workflow_payload["next_action"] = "ASK_USER"
            c.execute(
                "UPDATE workflows SET status='WAITING_FOR_INPUT',current_step='ASK_USER',payload=?,updated_at=? "
                "WHERE id=? AND project_id=? AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD'",
                (
                    json.dumps(workflow_payload, sort_keys=True, allow_nan=False),
                    now,
                    workflow_id,
                    project_id,
                ),
            )
        else:
            workflow_payload.update(
                {
                    "scan_to_cad": {
                        "asset_id": asset_id,
                        "asset_sha256": asset["sha256"],
                        "project_revision": expected_revision,
                    },
                }
            )
            c.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,'WAITING_FOR_INPUT','ASK_USER',?,?,?)",
                (
                    workflow_id,
                    project_id,
                    "REVERSE_ENGINEERING",
                    json.dumps(workflow_payload, sort_keys=True, allow_nan=False),
                    now,
                    now,
                ),
            )
        c.execute(
            "INSERT INTO questions(id,project_id,workflow_id,prompt,status,options,created_at) "
            "VALUES(?,?,?,?,'PENDING',?,?)",
            (
                question_id,
                project_id,
                workflow_id,
                prompt,
                json.dumps(options, sort_keys=True, allow_nan=False),
                now,
            ),
        )
        store.event(
            c,
            project_id,
            "CLARIFICATION_REQUESTED",
            {
                "question_id": question_id,
                "workflow_id": workflow_id,
                "asset_id": asset_id,
                "asset_sha256": asset["sha256"],
            },
        )
    return {
        "workflow_id": workflow_id,
        "question_id": question_id,
        "pending_question": {"id": question_id, "prompt": prompt, "options": options},
    }


_SCAN_TO_CAD_FINGERPRINT_REVISION = "scan-to-cad-v1"


def _scan_to_cad_fingerprint(
    *,
    source_asset_id: str,
    source_sha256: str,
    scale_mm_per_source_unit: float,
    calibration_reference_id: str,
    enable_design_intent: bool,
    user_assertions: dict[str, Any],
    review_constraints: list[dict[str, Any]],
    multiscan_provenance: dict[str, Any] | None,
) -> str:
    request = {
        "algorithm_revision": _SCAN_TO_CAD_FINGERPRINT_REVISION,
        "source_asset_id": source_asset_id,
        "source_sha256": source_sha256,
        "scale_mm_per_source_unit": float(scale_mm_per_source_unit),
        "calibration_reference_id": calibration_reference_id,
        "enable_design_intent": bool(enable_design_intent),
        "user_assertions": user_assertions,
        "review_constraints": review_constraints,
        "multiscan_provenance": multiscan_provenance,
    }
    canonical = json.dumps(
        request, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _find_reusable_scan_to_cad_candidate(
    store: Store,
    project_id: str,
    fingerprint: str,
    connection: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    def find(c: sqlite3.Connection) -> dict[str, Any] | None:
        candidates = c.execute(
            "SELECT id,candidate_id,kind,relative_path,sha256 FROM artifacts "
            "WHERE project_id=? AND kind='lineage.json' ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
        for lineage_row in candidates:
            try:
                lineage_bytes = store.read_checked(
                    project_id,
                    lineage_row["relative_path"],
                    lineage_row["sha256"],
                )
                lineage = json.loads(lineage_bytes)
            except (Corrupt, TypeError, ValueError, json.JSONDecodeError):
                continue
            if (
                lineage.get("candidate_id") != lineage_row["candidate_id"]
                or lineage.get("build_fingerprint") != fingerprint
            ):
                continue
            rows = c.execute(
                "SELECT id,kind,relative_path,sha256 FROM artifacts "
                "WHERE project_id=? AND candidate_id=? ORDER BY created_at",
                (project_id, lineage_row["candidate_id"]),
            ).fetchall()
            artifacts = {}
            corrupt = False
            for row in rows:
                try:
                    store.verify_checked(
                        project_id, row["relative_path"], row["sha256"]
                    )
                    path = store.path(project_id, row["relative_path"])
                except Corrupt:
                    corrupt = True
                    break
                artifacts[row["kind"]] = {
                    "id": row["id"],
                    "sha256": row["sha256"],
                    "path": str(path),
                }
            if corrupt or not {
                "model.step",
                "model.cad.json",
                "validation.json",
                "lineage.json",
            }.issubset(artifacts):
                continue
            try:
                validation_relative = next(
                    row["relative_path"]
                    for row in rows
                    if row["kind"] == "validation.json"
                )
                validation_bytes = store.read_checked(
                    project_id,
                    validation_relative,
                    artifacts["validation.json"]["sha256"],
                )
                validation_artifact = json.loads(validation_bytes)
            except (
                Corrupt,
                TypeError,
                ValueError,
                json.JSONDecodeError,
                StopIteration,
            ):
                continue
            return {
                "candidate_id": lineage_row["candidate_id"],
                "lineage": lineage,
                "validation_artifact": validation_artifact,
                "artifacts": artifacts,
            }
        return None

    if connection is not None:
        return find(connection)
    with store.connect() as c:
        return find(c)


class _ReusableScanCandidateFound(Exception):
    candidate: dict[str, Any]

    def __init__(self, candidate: dict[str, Any]) -> None:
        self.candidate = candidate


def _scan_to_cad_reuse_response(
    project_id: str, asset_id: str, revision: int, candidate: dict[str, Any]
) -> dict[str, Any]:
    candidate_id = candidate["candidate_id"]
    validation = cad_validate(project_id, candidate_id)
    return {
        "status": "REVIEW_REQUIRED"
        if validation.get("status") in {"VALID", "OPEN_SURFACE"}
        else "CANDIDATE_INVALID",
        "project_id": project_id,
        "asset_id": asset_id,
        "candidate_id": candidate_id,
        "revision": revision,
        "validation": validation,
        "result_assessment": candidate["lineage"].get("result_assessment"),
        "unknown_regions": candidate["lineage"].get("unknown_regions", []),
        "unknown_region_notes": candidate["lineage"].get("unknown_region_notes", []),
        "multiscan_provenance": candidate["lineage"].get("multiscan_provenance"),
        "simplification_deviation": candidate["lineage"].get(
            "simplification_deviation"
        ),
        "simplification_face_budget": candidate["lineage"].get(
            "simplification_face_budget"
        ),
        "artifacts": candidate["artifacts"],
        "candidate_reused": True,
        "candidate_created": False,
    }


def _scan_to_cad_claim_matches(
    payload: dict[str, Any], token: str | None
) -> bool:
    claim = payload.get("_scan_to_cad_claim")
    return bool(
        token
        and isinstance(claim, dict)
        and isinstance(claim.get("token"), str)
        and secrets.compare_digest(claim["token"], token)
    )


def _claim_scan_to_cad_attempt(
    store: Store, project_id: str, workflow_id: str
) -> str | None:
    token = secrets.token_urlsafe(24)
    with store.transaction() as c:
        row = c.execute(
            "SELECT status,current_step,payload FROM workflows WHERE id=? AND project_id=?",
            (workflow_id, project_id),
        ).fetchone()
        if (
            not row
            or row["status"] != "RUNNING"
            or row["current_step"] != "RESUME_SCAN_TO_CAD"
        ):
            return None
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
        payload["_scan_to_cad_claim"] = {"token": token, "claimed_at": utc()}
        updated = c.execute(
            "UPDATE workflows SET payload=?,updated_at=? WHERE id=? AND project_id=? "
            "AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD' AND payload=?",
            (json.dumps(payload, sort_keys=True), utc(), workflow_id, project_id, row["payload"]),
        )
        return token if updated.rowcount == 1 else None


def _release_scan_to_cad_attempt(
    store: Store, project_id: str, workflow_id: str, token: str
) -> None:
    with store.transaction() as c:
        row = c.execute(
            "SELECT payload FROM workflows WHERE id=? AND project_id=?",
            (workflow_id, project_id),
        ).fetchone()
        if not row:
            return
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError, json.JSONDecodeError):
            return
        if not _scan_to_cad_claim_matches(payload, token):
            return
        payload.pop("_scan_to_cad_claim", None)
        c.execute(
            "UPDATE workflows SET payload=?,updated_at=? WHERE id=? AND project_id=? AND payload=?",
            (json.dumps(payload, sort_keys=True), utc(), workflow_id, project_id, row["payload"]),
        )


def _fail_claimed_scan_to_cad_attempt(
    store: Store,
    project_id: str,
    workflow_id: str,
    token: str,
    failure: dict[str, Any],
    connection: sqlite3.Connection | None = None,
) -> bool:
    def fail(c: sqlite3.Connection) -> bool:
        row = c.execute(
            "SELECT payload FROM workflows WHERE id=? AND project_id=? "
            "AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD'",
            (workflow_id, project_id),
        ).fetchone()
        if not row:
            return False
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError, json.JSONDecodeError):
            return False
        if not _scan_to_cad_claim_matches(payload, token):
            return False
        payload["failure"] = {**failure, "next_action": "CREATE_NEW_WORKFLOW"}
        payload["next_action"] = "CREATE_NEW_WORKFLOW"
        updated = c.execute(
            "UPDATE workflows SET status='FAILED_TERMINAL',current_step='FAILED_TERMINAL',payload=?,updated_at=? "
            "WHERE id=? AND project_id=? AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD' AND payload=?",
            (json.dumps(payload, sort_keys=True), utc(), workflow_id, project_id, row["payload"]),
        )
        if updated.rowcount != 1:
            return False
        store.event(
            c,
            project_id,
            "WORKFLOW_FAILED",
            {
                "workflow_id": workflow_id,
                "error": failure.get("reason_code", "RECONSTRUCTION_ERROR"),
                "next_action": "CREATE_NEW_WORKFLOW",
            },
        )
        return True

    if connection is not None:
        return fail(connection)
    with store.transaction() as c:
        return fail(c)


def _scan_to_cad_impl(
    input_path: str = "",
    project_id: str = "",
    asset_id: str = "",
    expected_revision: int | None = None,
    scale_mm_per_source_unit: float | None = None,
    reference_id: str = "",
    confirm_reconstruction: bool = True,
    enable_design_intent: bool = True,
    reference_photo_paths: list[str] | None = None,
    workflow_id: str = "",
    _attempt_token: str | None = None,
) -> dict[str, Any]:
    """Build a reviewable first CAD draft from a scan; ask only for missing physical scale or other blocking input."""
    if not confirm_reconstruction:
        return {
            "status": "NEEDS_CONFIRMATION",
            "question": "Chcete z tohoto skenu vytvořit CAD kandidáta?",
        }
    if scale_mm_per_source_unit is not None and (
        not math.isfinite(scale_mm_per_source_unit) or scale_mm_per_source_unit <= 0
    ):
        return {"status": "INVALID_SCALE"}
    reference_photo_paths = reference_photo_paths or []
    if len(reference_photo_paths) > 12:
        return {"status": "TOO_MANY_REFERENCE_PHOTOS", "maximum": 12}
    if workflow_id and not project_id:
        return {"status": "WORKFLOW_PROJECT_REQUIRED"}
    try:
        for photo_path in reference_photo_paths:
            approved_photo = _approved_local_path(photo_path)
            if approved_photo is None:
                return {"status": "REFUSED", "error": "UNAPPROVED_LOCAL_PATH"}
            inspect_reference_photo(approved_photo)
    except ReferencePhotoError as exc:
        return {"status": str(exc), "input_path": photo_path}

    store = get_store()
    imported = None
    calibration = None
    multiscan_provenance = None
    resume_answers: dict[str, dict[str, Any]] = {}
    resume_answer: dict[str, Any] | None = None
    resume_question_id = ""
    user_assertions: dict[str, Any] = {}
    review_constraints: list[dict[str, Any]] = []
    resume_asset_sha256 = ""
    if project_id:
        if expected_revision is None:
            return {"status": "REVISION_REQUIRED", "project_id": project_id}
        with store.connect() as c:
            project = c.execute(
                "SELECT revision FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if not project:
                return {"status": "NOT_FOUND", "project_id": project_id}
            current_revision = int(project["revision"])
            if current_revision != expected_revision:
                return {
                    "status": "STALE_REVISION",
                    "project_id": project_id,
                    "expected_revision": expected_revision,
                    "current_revision": current_revision,
                }
            if workflow_id:
                workflow = c.execute(
                    "SELECT * FROM workflows WHERE id=? AND project_id=?",
                    (workflow_id, project_id),
                ).fetchone()
                if (
                    not workflow
                    or workflow["status"] != "RUNNING"
                    or workflow["current_step"] != "RESUME_SCAN_TO_CAD"
                ):
                    return {
                        "status": "WORKFLOW_NOT_RESUMABLE",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                    }
                try:
                    workflow_payload = json.loads(workflow["payload"])
                    resume_question_id = workflow_payload["resume_question_id"]
                    resume_answers = workflow_payload["resolved_questions"]
                    resume_asset = workflow_payload["resume_scan_asset"]
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    return {
                        "status": "WORKFLOW_CONTEXT_INVALID",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                    }
                if (
                    not isinstance(resume_answers, dict)
                    or resume_question_id not in resume_answers
                    or not isinstance(resume_asset, dict)
                    or not isinstance(resume_asset.get("asset_id"), str)
                    or not isinstance(resume_asset.get("asset_sha256"), str)
                ):
                    return {
                        "status": "WORKFLOW_CONTEXT_INVALID",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                    }
                if not _scan_to_cad_claim_matches(workflow_payload, _attempt_token):
                    return {
                        "status": "WORKFLOW_BUSY",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                        "retryable": True,
                    }
                from scan2cad_recovery.question_contracts import (
                    validate_surface_question_answer,
                )

                try:
                    for resolved_id, resolved_answer in resume_answers.items():
                        normalized_answer = validate_surface_question_answer(
                            resolved_answer
                        )
                        user_assertions[resolved_id] = {
                            "answer": normalized_answer,
                            "provenance": "USER_ASSERTED_NOT_VERIFIED",
                        }
                        if normalized_answer["intent"] == "KNOWN_DIMENSION":
                            review_constraints.append(
                                {
                                    "question_id": resolved_id,
                                    "feature": normalized_answer["feature"],
                                    "value_mm": normalized_answer["value_mm"],
                                    "status": "USER_ASSERTED_NOT_VERIFIED",
                                    "application": "REVIEW_ONLY",
                                }
                            )
                    resume_answer = user_assertions[resume_question_id]["answer"]
                except (TypeError, ValueError, KeyError):
                    return {
                        "status": "WORKFLOW_CONTEXT_INVALID",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                    }
                if asset_id and asset_id != resume_asset["asset_id"]:
                    return {
                        "status": "WORKFLOW_ASSET_MISMATCH",
                        "project_id": project_id,
                        "workflow_id": workflow_id,
                    }
                asset_id = resume_asset["asset_id"]
                resume_asset_sha256 = resume_asset["asset_sha256"]
            if asset_id:
                row = c.execute(
                    "SELECT * FROM assets WHERE project_id=? AND id=?",
                    (project_id, asset_id),
                ).fetchone()
            else:
                row = c.execute(
                    "SELECT * FROM assets WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                    (project_id,),
                ).fetchone()
            if not row:
                return {"status": "NO_SCAN", "project_id": project_id}
            asset = dict(row)
            if workflow_id and asset["sha256"] != resume_asset_sha256:
                return {
                    "status": "SOURCE_CHANGED",
                    "project_id": project_id,
                    "workflow_id": workflow_id,
                    "asset_id": asset_id,
                }
            calibration = c.execute(
                "SELECT scale,reference_id FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset["id"]),
            ).fetchone()
        asset_id = asset["id"]
        provenance = _derived_asset_evidence(store, project_id, asset_id)
        if provenance:
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "DERIVED_SOURCE_NOT_PHYSICAL_SCAN",
                "question": "Použijte pro rekonstrukci původní sken nebo pokračujte úpravou modelu.",
                "source_kind": "DERIVED_CAD",
                "unknown_regions": provenance.get("unknown_regions", []),
                "candidate_created": False,
            }
        multiscan_provenance = multiscan_asset_provenance(store, project_id, asset)
        source_path = _stored_path(store, project_id, asset["relative_path"])
        bounds_source_units = None
    else:
        if not input_path:
            return {
                "status": "NEEDS_SCAN",
                "question": "Nahrajte nebo předejte cestu ke skenu.",
            }
        imported = scan_import(input_path)
        if imported.get("status") != "IMPORTED":
            return cast(dict[str, Any], imported)
        project_id = imported["project_id"]
        asset_id = imported["asset_id"]
        expected_revision = imported["revision"]
        source_path = Path(imported["source_path"])
        bounds_source_units = imported["bounds_source_units"]
        with store.connect() as c:
            asset = dict(store.row(c, "assets", asset_id, project_id))
            calibration = c.execute(
                "SELECT scale,reference_id,evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset_id),
            ).fetchone()

    try:
        verified_source = store.read_checked(
            project_id, asset["relative_path"], asset["sha256"]
        )
    except Corrupt:
        return {
            "status": "INTEGRITY_ERROR",
            "project_id": project_id,
            "asset_id": asset_id,
            "revision": expected_revision,
            "candidate_created": False,
        }

    attached_photos: list[dict[str, Any]] = []
    for photo_path in reference_photo_paths:
        photo_result = project_add_reference_photo(
            project_id, photo_path, expected_revision
        )
        if photo_result.get("status") not in ("ATTACHED", "ALREADY_ATTACHED"):
            return {
                **photo_result,
                "project_id": project_id,
                "asset_id": asset_id,
                "revision": expected_revision,
                "photos_attached_before_error": attached_photos,
            }
        expected_revision = int(photo_result["revision"])
        attached_photos.append(
            {
                key: photo_result.get(key)
                for key in (
                    "photo_id",
                    "original_name",
                    "media_type",
                    "width",
                    "height",
                    "status",
                )
            }
        )
    photo_context = project_list_reference_photos(project_id)
    stored_photos = (
        photo_context.get("photos", []) if photo_context.get("status") == "OK" else []
    )

    if calibration is None:
        if scale_mm_per_source_unit is None:
            if bounds_source_units is None:
                with tempfile.TemporaryDirectory(
                    prefix="scan2cad-verified-bounds-"
                ) as tmp:
                    verified_path = Path(tmp) / ("source." + asset["kind"])
                    verified_path.write_bytes(verified_source)
                    raw = load_scan(verified_path, asset["kind"])
                bounds_source_units = (
                    np.asarray(raw).max(axis=0) - np.asarray(raw).min(axis=0)
                ).tolist()
            question_state = question_get_pending(project_id, asset_id)
            pending_question = next(
                (
                    question
                    for question in question_state.get("pending_questions", [])
                    if (question.get("options") or {}).get("field")
                    == "scale_mm_per_source_unit"
                ),
                None,
            )
            if pending_question is None:
                return {
                    "status": "QUESTION_UNAVAILABLE",
                    "project_id": project_id,
                    "asset_id": asset_id,
                    "revision": expected_revision,
                }
            return {
                "status": "NEEDS_USER_INPUT",
                "question": pending_question["prompt"],
                "question_id": pending_question["id"],
                "pending_question": pending_question,
                "project_id": project_id,
                "asset_id": asset_id,
                "revision": expected_revision,
                "bounds_source_units": bounds_source_units,
                "units": "UNKNOWN",
                "reference_photos": stored_photos,
                "photos_attached_this_request": attached_photos,
                "photo_note": "Fotky jsou vizuální podklady; měřítko nepotvrzují.",
            }
        calibrated = scan_set_scale(
            project_id,
            asset_id,
            expected_revision,
            scale_mm_per_source_unit,
            reference_id.strip() or "USER_CONFIRMED_SCALE_VIA_MCP",
        )
        if calibrated.get("status") != "CALIBRATED":
            return {**calibrated, "project_id": project_id, "asset_id": asset_id}
        expected_revision = calibrated["revision"]
        scale = scale_mm_per_source_unit
    else:
        scale = float(calibration["scale"])
        if scale_mm_per_source_unit is not None and not math.isclose(
            scale, scale_mm_per_source_unit, rel_tol=1e-9
        ):
            return {
                "status": "SCALE_CONFLICT",
                "project_id": project_id,
                "asset_id": asset_id,
                "recorded_scale_mm_per_source_unit": scale,
            }

    calibration_reference_id = (
        str(calibration["reference_id"])
        if calibration is not None
        else (reference_id.strip() or "USER_CONFIRMED_SCALE_VIA_MCP")
    )
    request_fingerprint = _scan_to_cad_fingerprint(
        source_asset_id=asset_id,
        source_sha256=asset["sha256"],
        scale_mm_per_source_unit=scale,
        calibration_reference_id=calibration_reference_id,
        enable_design_intent=enable_design_intent,
        user_assertions=user_assertions,
        review_constraints=review_constraints,
        multiscan_provenance=multiscan_provenance,
    )
    reuse_eligible = bool(
        project_id and imported is None and not workflow_id and not attached_photos
    )
    if reuse_eligible:
        reusable = _find_reusable_scan_to_cad_candidate(
            store, project_id, request_fingerprint
        )
        if reusable is not None:
            return _scan_to_cad_reuse_response(
                project_id,
                asset_id,
                expected_revision,
                reusable,
            )

    try:
        candidate_id = ident("cad")
        with tempfile.TemporaryDirectory(prefix="scan2cad-mcp-candidate-") as tmp:
            source_path = Path(tmp) / ("source." + asset["kind"])
            source_path.write_bytes(verified_source)
            stage = Path(tmp) / "out"
            if resume_answer and resume_answer["intent"] == "INTENTIONAL_OPEN_BOUNDARY":
                from scan2cad_recovery.general_reconstruction import prepare_open_surface_draft
                from scan2cad_recovery.reconstruction.errors import GeneralReconstructionError

                try:
                    open_surface = prepare_open_surface_draft(
                        verified_source,
                        asset["kind"],
                        scale,
                        stage,
                    )
                except GeneralReconstructionError as exc:
                    result = {
                        "status": "SURFACE_TOPOLOGY_REQUIRED",
                        "question": str(exc),
                        "user_asserted_open_boundary": resume_answer["details"],
                    }
                else:
                    result = {
                        **open_surface,
                        "status": "OPEN_SURFACE_DRAFT",
                        "user_asserted_open_boundary": resume_answer["details"],
                    }
            else:
                result = None
            try:
                if result is None:
                    result = _with_gpu_admission(
                        lambda: _new_smart_gpu_engine().process_and_reconstruct(
                            source_path,
                            stage,
                            scale_mm=scale,
                            enable_design_intent=enable_design_intent,
                        )
                    )
            except ModuleNotFoundError as exc:
                if exc.name != "torch":
                    raise
                from scan2cad_recovery.general_reconstruction import (
                    prepare_open_surface_draft,
                    reconstruct_arbitrary_scan,
                )
                from scan2cad_recovery.reconstruction.errors import GeneralReconstructionError

                stage = Path(tmp) / "cpu-fallback"
                execution_fallback = {
                    "mode": "CPU_GENERAL_RECONSTRUCTION_FALLBACK",
                    "device": "CPU",
                    "fallback_reason": "SMART_ENGINE_TORCH_MISSING",
                }
                try:
                    cpu_result = _with_gpu_admission(
                        reconstruct_arbitrary_scan,
                        source_path,
                        stage,
                        scale_mm=scale,
                    )
                except GeneralReconstructionError as cpu_exc:
                    if "TOPOLOGY_REQUIRED" in str(cpu_exc):
                        result = {
                            "status": "SURFACE_TOPOLOGY_REQUIRED",
                            "question": "Sken zatím nemá povrchovou síť potřebnou pro bezpečný STEP návrh. Můžete dodat mesh se zachovanou topologií?",
                            "execution": execution_fallback,
                        }
                    elif str(cpu_exc) == "INVALID_CANDIDATE":
                        # The general B-Rep route can reject an open scan even
                        # when its observed mesh is still safe to review. Keep
                        # that source as an explicit surface candidate; never
                        # turn it into a closed solid or discard unknown areas.
                        stage = Path(tmp) / "cpu-open-surface-fallback"
                        open_surface_result = prepare_open_surface_draft(
                            verified_source,
                            asset["kind"],
                            scale,
                            stage,
                        )
                        result = {
                            **open_surface_result,
                            "status": "OPEN_SURFACE_DRAFT",
                            "execution": {
                                "mode": "CPU_OPEN_SURFACE_REVIEW_FALLBACK",
                                "device": "CPU",
                                "fallback_reason": "GENERAL_RECONSTRUCTION_INVALID_CANDIDATE",
                            },
                        }
                    else:
                        raise
                else:
                    is_open_surface = cpu_result.get("candidate_kind") == "OPEN_SURFACE"
                    result = {
                        **cpu_result,
                        "status": "OPEN_SURFACE_DRAFT"
                        if is_open_surface
                        else cpu_result.get("status"),
                        "execution": execution_fallback,
                    }
            if result.get("status") == "OPEN_SURFACE":
                from scan2cad_recovery.general_reconstruction import prepare_open_surface_draft
                from scan2cad_recovery.reconstruction.errors import GeneralReconstructionError

                try:
                    stage = Path(tmp) / "open-draft"
                    draft = prepare_open_surface_draft(
                        verified_source, asset["kind"], scale, stage
                    )
                    result = {
                        "status": "OPEN_SURFACE_DRAFT",
                        "metrology": {},
                        "unknown_regions": draft["unknown_regions"],
                        "observed_open_boundaries": draft.get(
                            "observed_open_boundaries", []
                        ),
                        "surface_representation": draft.get("surface_representation"),
                        "simplification_deviation": draft["simplification_deviation"],
                        "simplification_face_budget": draft.get(
                            "simplification_face_budget"
                        ),
                        "planar_patch_aggregation": draft.get(
                            "planar_patch_aggregation"
                        ),
                        "mesh_preprocessing": draft.get("mesh_preprocessing"),
                    }
                except GeneralReconstructionError:
                    stage = Path(tmp) / "out"
            if result.get("status") in {
                "OPEN_SURFACE",
                "INVALID_GEOMETRY",
                "SURFACE_TOPOLOGY_REQUIRED",
                "REVIEW_REQUIRED",
            }:
                with store.connect() as c:
                    project = c.execute(
                        "SELECT revision FROM projects WHERE id=?", (project_id,)
                    ).fetchone()
                    candidate_revision: int | None = (
                        int(project["revision"]) if project else None
                    )
                if candidate_revision != expected_revision:
                    if workflow_id and _attempt_token:
                        _fail_claimed_scan_to_cad_attempt(
                            store,
                            project_id,
                            workflow_id,
                            _attempt_token,
                            {"reason_code": "PROJECT_REVISION_CONFLICT"},
                        )
                    return {
                        "status": "STALE_REVISION",
                        "project_id": project_id,
                        "expected_revision": expected_revision,
                        "current_revision": candidate_revision,
                    }
                if result["status"] == "REVIEW_REQUIRED":
                    if workflow_id:
                        failure = {
                            key: result[key]
                            for key in (
                                "reason_code",
                                "validation_reason",
                                "message",
                                "question",
                                "maximum_faces",
                            )
                            if key in result
                        }
                        failure["next_action"] = "CREATE_NEW_WORKFLOW"
                        with store.transaction() as c:
                            project_row = c.execute(
                                "SELECT revision FROM projects WHERE id=?", (project_id,)
                            ).fetchone()
                            candidate_revision = (
                                int(project_row["revision"]) if project_row else None
                            )
                            if candidate_revision != expected_revision and _attempt_token is not None:
                                _fail_claimed_scan_to_cad_attempt(
                                    store,
                                    project_id,
                                    workflow_id,
                                    _attempt_token,
                                    {"reason_code": "PROJECT_REVISION_CONFLICT"},
                                    connection=c,
                                )
                                return {
                                    "status": "STALE_REVISION",
                                    "project_id": project_id,
                                    "expected_revision": expected_revision,
                                    "current_revision": candidate_revision,
                                }
                            workflow_row = c.execute(
                                "SELECT payload FROM workflows WHERE id=? AND project_id=? "
                                "AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD'",
                                (workflow_id, project_id),
                            ).fetchone()
                            if not workflow_row:
                                return {
                                    "status": "WORKFLOW_STATE_CHANGED",
                                    "project_id": project_id,
                                    "workflow_id": workflow_id,
                                }
                            try:
                                workflow_payload = json.loads(workflow_row["payload"])
                            except (TypeError, ValueError, json.JSONDecodeError):
                                return {
                                    "status": "WORKFLOW_CONTEXT_INVALID",
                                    "project_id": project_id,
                                    "workflow_id": workflow_id,
                                }
                            if not _scan_to_cad_claim_matches(
                                workflow_payload, _attempt_token
                            ):
                                return {
                                    "status": "WORKFLOW_BUSY",
                                    "project_id": project_id,
                                    "workflow_id": workflow_id,
                                    "retryable": True,
                                }
                            workflow_payload["failure"] = failure
                            workflow_payload["next_action"] = "CREATE_NEW_WORKFLOW"
                            updated = c.execute(
                                "UPDATE workflows SET status='FAILED_TERMINAL',current_step='FAILED_TERMINAL',payload=?,updated_at=? "
                                "WHERE id=? AND project_id=? AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD' AND payload=?",
                                (
                                    json.dumps(workflow_payload, sort_keys=True),
                                    utc(),
                                    workflow_id,
                                    project_id,
                                    workflow_row["payload"],
                                ),
                            )
                            if updated.rowcount != 1:
                                return {
                                    "status": "WORKFLOW_STATE_CHANGED",
                                    "project_id": project_id,
                                    "workflow_id": workflow_id,
                                }
                            store.event(
                                c,
                                project_id,
                                "WORKFLOW_FAILED",
                                {
                                    "workflow_id": workflow_id,
                                    "error": result.get("reason_code", "REVIEW_REQUIRED"),
                                    "next_action": "CREATE_NEW_WORKFLOW",
                                },
                            )
                        return {
                            **result,
                            "project_id": project_id,
                            "asset_id": asset_id,
                            "revision": expected_revision,
                            "workflow_id": workflow_id,
                            "workflow_status": "FAILED_TERMINAL",
                            "next_action": "CREATE_NEW_WORKFLOW",
                        }
                    return {
                        **result,
                        "project_id": project_id,
                        "asset_id": asset_id,
                        "revision": expected_revision,
                    }
                report_path = stage / "validation.json"
                report = (
                    json.loads(report_path.read_text(encoding="utf-8"))
                    if report_path.is_file()
                    else {}
                )
                is_open = result["status"] == "OPEN_SURFACE"
                prompt = (
                    "Podklady neukazují souvislou plochu. Doplňte další sken, zadejte známou tloušťku "
                    "nebo průměr otvoru v mm, případně potvrďte záměrně otevřenou část a popište ji."
                )
                response = {
                    "status": result["status"],
                    "project_id": project_id,
                    "asset_id": asset_id,
                    "revision": expected_revision,
                    "surface_topology": report.get("surface_topology"),
                    "question": result.get("question") or prompt,
                    "message": "Povrch nelze bezpečně potvrdit jako uzavřené těleso.",
                    "reference_photos": stored_photos,
                    "photo_note": "Fotky jsou uložené, při tomto výpočtu nebyly automaticky vyhodnoceny.",
                }
                if result["status"] in {"OPEN_SURFACE", "SURFACE_TOPOLOGY_REQUIRED"}:
                    persisted = _persist_surface_topology_question(
                        project_id,
                        asset_id,
                        expected_revision,
                        prompt,
                        workflow_id,
                    )
                    if persisted.get("status"):
                        return {
                            **persisted,
                            "project_id": project_id,
                            "asset_id": asset_id,
                            "revision": expected_revision,
                        }
                    response.update(persisted)
                    response["question"] = prompt
                    response["next_action"] = "ASK_USER"
                if workflow_id:
                    response["resolved_questions"] = resume_answers
                    response["review_constraints"] = review_constraints
                return response
            names = (
                "model.step",
                "model.stl",
                "model.cad.json",
                "model.py",
                "validation.json",
            )
            blobs = {
                name: (
                    (stage / name)
                    if name == "model.step"
                    else (stage / name).read_bytes()
                )
                for name in names
                if (stage / name).is_file()
            }
            for name in ("deviation_report.json", "deviation_heatmap.ply"):
                if (stage / name).is_file():
                    blobs[name] = (stage / name).read_bytes()
            if not {"model.step", "model.cad.json", "validation.json"}.issubset(blobs):
                return {
                    "status": "BUILD_INCOMPLETE",
                    "project_id": project_id,
                    "asset_id": asset_id,
                    "candidate_id": candidate_id,
                }
            validation_blob = blobs["validation.json"]
            cad_ir_blob = blobs["model.cad.json"]
            step_blob = blobs["model.step"]
            if not isinstance(validation_blob, bytes) or not isinstance(
                cad_ir_blob, bytes
            ) or not isinstance(step_blob, Path):
                return {
                    "status": "BUILD_INCOMPLETE",
                    "project_id": project_id,
                    "asset_id": asset_id,
                    "candidate_id": candidate_id,
                }
            candidate_validation = json.loads(validation_blob)
            candidate_cad_ir = json.loads(cad_ir_blob)
            if user_assertions:
                candidate_validation["user_assertions"] = user_assertions
            if review_constraints:
                candidate_validation["review_constraints"] = review_constraints
            for field in (
                "unknown_regions",
                "observed_open_boundaries",
                "simplification_deviation",
                "simplification_face_budget",
                "planar_patch_aggregation",
                "mesh_preprocessing",
                "execution",
                "surface_representation",
            ):
                value = result.get(field)
                if value is not None and (value or not candidate_validation.get(field)):
                    candidate_validation[field] = value
            if (
                result.get("status") in {"OPEN_SURFACE_DRAFT", "OPEN_SURFACE"}
                or candidate_validation.get("surface_representation") == "OPEN_SURFACE"
            ):
                candidate_validation.setdefault("step_roundtrip_valid", None)
                candidate_validation.setdefault("solid_count", 0)
            blobs["validation.json"] = (
                json.dumps(candidate_validation, indent=2, sort_keys=True) + "\n"
            ).encode()
            reported_surface = (
                result.get("status") in {"OPEN_SURFACE_DRAFT", "OPEN_SURFACE"}
                or candidate_validation.get("surface_representation") == "OPEN_SURFACE"
            )
            result_assessment = build_reconstruction_assessment_from_validation(
                candidate_validation,
                source_asset_id=asset_id,
                source_sha256=asset["sha256"],
                candidate_id=candidate_id,
                candidate_sha256=file_sha256(step_blob).hex(),
                reported_surface=reported_surface,
            )

            lineage = {
                "candidate_id": candidate_id,
                "status": "CANDIDATE_REQUIRES_REVIEW",
                "schema_version": 1,
                "build_fingerprint": request_fingerprint,
                "result_assessment": result_assessment,
                "engine": "VERIFIED_SOURCE_OPEN_SURFACE"
                if result.get("status") == "OPEN_SURFACE_DRAFT"
                else "SMART_GPU_ENGINE_V1",
                "source_asset_id": asset_id,
                "source_sha256": asset["sha256"],
                "family": candidate_cad_ir["family"],
                "surface_representation": (
                    result.get("surface_representation")
                    or candidate_validation.get("surface_representation")
                ),
                "primitives_detected_count": len(result.get("primitives", [])),
                "metrology": result.get("metrology", {}),
                "unknown_regions": result.get("unknown_regions", []),
                "observed_open_boundaries": (
                    result.get("observed_open_boundaries")
                    or candidate_validation.get("observed_open_boundaries", [])
                ),
                "simplification_deviation": result.get("simplification_deviation"),
                "simplification_face_budget": (
                    result.get("simplification_face_budget")
                    or candidate_validation.get("simplification_face_budget")
                ),
                "planar_patch_aggregation": (
                    result.get("planar_patch_aggregation")
                    or candidate_validation.get("planar_patch_aggregation")
                ),
                "mesh_preprocessing": (
                    result.get("mesh_preprocessing")
                    or candidate_validation.get("mesh_preprocessing")
                ),
                "execution": result.get("execution", {}),
                "user_assertions": user_assertions,
                "review_constraints": review_constraints,
            }
            if multiscan_provenance is not None:
                lineage["multiscan_provenance"] = multiscan_provenance
                lineage["unknown_region_notes"] = multiscan_provenance[
                    "unknown_regions"
                ]
            blobs["lineage.json"] = (
                json.dumps(lineage, indent=2, sort_keys=True) + "\n"
            ).encode()
            artifacts: dict[str, dict[str, Any]] = {}
            written: list[str] = []
            try:
                with store.transaction() as c:
                    if reuse_eligible:
                        concurrent_candidate = _find_reusable_scan_to_cad_candidate(
                            store,
                            project_id,
                            request_fingerprint,
                            connection=c,
                        )
                        if concurrent_candidate is not None:
                            raise _ReusableScanCandidateFound(concurrent_candidate)
                    store.check(c, project_id, expected_revision)
                    workflow_row = None
                    workflow_payload = None
                    if workflow_id:
                        workflow_row = c.execute(
                            "SELECT status,current_step,payload FROM workflows WHERE id=? AND project_id=?",
                            (workflow_id, project_id),
                        ).fetchone()
                        if (
                            not workflow_row
                            or workflow_row["status"] != "RUNNING"
                            or workflow_row["current_step"] != "RESUME_SCAN_TO_CAD"
                        ):
                            return {
                                "status": "WORKFLOW_STATE_CHANGED",
                                "project_id": project_id,
                                "workflow_id": workflow_id,
                            }
                        try:
                            workflow_payload = json.loads(workflow_row["payload"])
                        except (TypeError, ValueError, json.JSONDecodeError):
                            return {
                                "status": "WORKFLOW_CONTEXT_INVALID",
                                "project_id": project_id,
                                "workflow_id": workflow_id,
                            }
                        if (
                            workflow_payload.get("resume_question_id")
                            != resume_question_id
                        ):
                            return {
                                "status": "WORKFLOW_CONTEXT_CHANGED",
                                "project_id": project_id,
                                "workflow_id": workflow_id,
                            }
                        if not _scan_to_cad_claim_matches(
                            workflow_payload, _attempt_token
                        ):
                            return {
                                "status": "WORKFLOW_BUSY",
                                "project_id": project_id,
                                "workflow_id": workflow_id,
                                "retryable": True,
                            }
                    for name, data in blobs.items():
                        relative = f"cad/{candidate_id}/{name}"
                        digest = store.publish(project_id, relative, data)
                        written.append(relative)
                        artifact_id = ident("artifact")
                        c.execute(
                            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                            (
                                artifact_id,
                                project_id,
                                candidate_id,
                                name,
                                relative,
                                digest,
                                utc(),
                            ),
                        )
                        artifacts[name] = {
                            "id": artifact_id,
                            "sha256": digest,
                            "path": str(store.path(project_id, relative)),
                        }
                    revision = store.bump(c, project_id, expected_revision)
                    if workflow_id:
                        workflow_payload.update(
                            {
                                "candidate_id": candidate_id,
                                "candidate_revision": revision,
                                "candidate_artifacts": {
                                    name: {"id": item["id"], "sha256": item["sha256"]}
                                    for name, item in artifacts.items()
                                },
                                "next_action": "REVIEW_CAD_CANDIDATE",
                            }
                        )
                        updated = c.execute(
                            "UPDATE workflows SET status='REVIEW_REQUIRED',current_step='candidate_review',payload=?,updated_at=? "
                            "WHERE id=? AND project_id=? AND status='RUNNING' AND current_step='RESUME_SCAN_TO_CAD' AND payload=?",
                            (
                                json.dumps(workflow_payload, sort_keys=True),
                                utc(),
                                workflow_id,
                                project_id,
                                workflow_row["payload"],
                            ),
                        )
                        if updated.rowcount != 1:
                            raise RuntimeError("WORKFLOW_STATE_CHANGED")
                    store.event(
                        c,
                        project_id,
                        "SMART_GPU_CAD_BUILT",
                        {
                            "candidate_id": candidate_id,
                            "asset_id": asset_id,
                            "metrology": result.get("metrology", {}),
                        },
                    )
                    if workflow_id:
                        store.event(
                            c,
                            project_id,
                            "REVERSE_ENGINEERING_CANDIDATE_READY",
                            {
                                "workflow_id": workflow_id,
                                "candidate_id": candidate_id,
                                "next_action": "REVIEW_CAD_CANDIDATE",
                            },
                        )
            except _ReusableScanCandidateFound as reused:
                return _scan_to_cad_reuse_response(
                    project_id,
                    asset_id,
                    expected_revision,
                    reused.candidate,
                )
            except BaseException:
                for relative in written:
                    store.path(project_id, relative).unlink(missing_ok=True)
                raise
        validation = cad_validate(project_id, candidate_id)
        status = (
            "REVIEW_REQUIRED"
            if validation.get("status") in {"VALID", "OPEN_SURFACE"}
            else "CANDIDATE_INVALID"
        )
        return {
            "status": status,
            "project_id": project_id,
            "asset_id": asset_id,
            "candidate_id": candidate_id,
            "revision": revision,
            "candidate_reused": False,
            "candidate_created": True,
            "validation": validation,
            "result_assessment": result_assessment,
            "unknown_regions": result.get("unknown_regions", []),
            "unknown_region_notes": (multiscan_provenance or {}).get(
                "unknown_regions", []
            ),
            "multiscan_provenance": multiscan_provenance,
            "simplification_deviation": result.get("simplification_deviation"),
            "simplification_face_budget": (
                result.get("simplification_face_budget")
                or candidate_validation.get("simplification_face_budget")
            ),
            "planar_patch_aggregation": (
                result.get("planar_patch_aggregation")
                or candidate_validation.get("planar_patch_aggregation")
            ),
            "mesh_preprocessing": (
                result.get("mesh_preprocessing")
                or candidate_validation.get("mesh_preprocessing")
            ),
            "surface_representation": (
                result.get("surface_representation")
                or candidate_validation.get("surface_representation")
            ),
            "execution": result.get("execution", {}),
            "metrology": result.get("metrology", {}),
            "artifacts": artifacts,
            "user_assertions": user_assertions,
            "review_constraints": review_constraints,
            "reference_photos": stored_photos,
            "photos_attached_this_request": attached_photos,
            "photo_note": "Fotky jsou připojené jako vizuální reference; automatický výstup skenu je odhadovaný kandidát.",
            "message": "Kandidáta zkontrolujte a potvrďte, než jej použijete jako finální model.",
        }
    except Exception as exc:
        if workflow_id and _attempt_token:
            _fail_claimed_scan_to_cad_attempt(
                store,
                project_id,
                workflow_id,
                _attempt_token,
                {
                    "reason_code": (
                        "PROJECT_REVISION_CONFLICT"
                        if isinstance(exc, Conflict)
                        else "RECONSTRUCTION_ERROR"
                    ),
                    "message": str(exc),
                },
            )
        return {
            "status": "RECONSTRUCTION_ERROR",
            "project_id": project_id,
            "asset_id": asset_id,
            "error": str(exc),
        }


@mcp.tool()
def scan_to_cad(
    input_path: str = "",
    project_id: str = "",
    asset_id: str = "",
    expected_revision: int | None = None,
    scale_mm_per_source_unit: float | None = None,
    reference_id: str = "",
    confirm_reconstruction: bool = True,
    enable_design_intent: bool = True,
    reference_photo_paths: list[str] | None = None,
    workflow_id: str = "",
) -> dict[str, Any]:
    """Build a reviewable first CAD draft from a scan; ask only for missing physical scale or other blocking input."""
    if not workflow_id or not project_id:
        return _scan_to_cad_impl(
            input_path,
            project_id,
            asset_id,
            expected_revision,
            scale_mm_per_source_unit,
            reference_id,
            confirm_reconstruction,
            enable_design_intent,
            reference_photo_paths,
            workflow_id,
        )

    lock = None
    token = None
    store = get_store()
    try:
        lock = WorkflowAttemptLock.acquire(store.root, workflow_id)
    except WorkflowAttemptBusy:
        return {
            "status": "WORKFLOW_BUSY",
            "project_id": project_id,
            "workflow_id": workflow_id,
            "retryable": True,
            "message": "Another reconstruction attempt is active for this workflow.",
        }
    try:
        token = _claim_scan_to_cad_attempt(store, project_id, workflow_id)
        return _scan_to_cad_impl(
            input_path,
            project_id,
            asset_id,
            expected_revision,
            scale_mm_per_source_unit,
            reference_id,
            confirm_reconstruction,
            enable_design_intent,
            reference_photo_paths,
            workflow_id,
            _attempt_token=token,
        )
    finally:
        try:
            if token:
                _release_scan_to_cad_attempt(store, project_id, workflow_id, token)
        finally:
            lock.release()


@overload
def _cleaning_asset(
    store: Store,
    project_id: str,
    asset_id: str,
    *,
    require_calibration: Literal[True] = True,
) -> tuple[dict[str, Any], float, NDArray[np.float64]]: ...


@overload
def _cleaning_asset(
    store: Store,
    project_id: str,
    asset_id: str,
    *,
    require_calibration: Literal[False],
) -> tuple[dict[str, Any], float | None, NDArray[np.float64]]: ...


def _cleaning_asset(
    store: Store,
    project_id: str,
    asset_id: str,
    *,
    require_calibration: bool = True,
) -> tuple[dict[str, Any], float | None, NDArray[np.float64]]:
    from scan2cad_recovery.importers import load_scan

    with store.connect() as c:
        asset = store.row(c, "assets", asset_id, project_id)
        calibration = c.execute(
            "SELECT scale,reference_id FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, asset_id),
        ).fetchone()
    if calibration is None and require_calibration:
        raise ValueError("CALIBRATION_REQUIRED")
    raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
    with tempfile.TemporaryDirectory(prefix="scan2cad-cleaning-input-") as tmp:
        path = Path(tmp) / ("source." + asset["kind"])
        path.write_bytes(raw)
        points = load_scan(path, asset["kind"])
    scale = float(calibration["scale"]) if calibration is not None else None
    return asset, scale, points


def _cleaning_integrity_error(exc: Exception, project_id: str) -> dict[str, Any]:
    return {
        "status": "INTEGRITY_ERROR",
        "reason": str(exc),
        "project_id": project_id,
        "candidate_created": False,
        "question": "Sken v projektu se změnil nebo chybí. Nahrajte původní soubor znovu.",
    }


def _save_cleaning_workflow(
    store: Store,
    project_id: str,
    expected_revision: int,
    workflow_type: str,
    payload: dict[str, Any],
    status: str,
) -> dict[str, Any]:
    payload = dict(payload)
    payload["proposal_revision"] = expected_revision + 1
    payload["proposal_sha256"] = cleaning_proposal_sha256(payload)
    workflow_id = ident("workflow")
    with store.transaction() as c:
        store.check(c, project_id, expected_revision)
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                workflow_type,
                status,
                "review",
                json.dumps(payload, sort_keys=True),
                utc(),
                utc(),
            ),
        )
        revision = store.bump(c, project_id, expected_revision)
        store.event(
            c,
            project_id,
            "SCAN_CLEANING_PROPOSED",
            {
                "workflow_id": workflow_id,
                "workflow_type": workflow_type,
                "status": status,
            },
        )
    return {
        "workflow_id": workflow_id,
        "revision": revision,
        "proposal_revision": payload["proposal_revision"],
        "proposal_sha256": payload["proposal_sha256"],
    }


def _derived_asset_evidence(
    store: Store, project_id: str, asset_id: str
) -> dict[str, Any] | None:
    with store.connect() as c:
        row = c.execute(
            "SELECT evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, asset_id),
        ).fetchone()
    if row is None:
        return None
    try:
        evidence = json.loads(row["evidence_json"])
    except (TypeError, ValueError):
        raise Corrupt("INVALID_CALIBRATION_EVIDENCE") from None
    if not isinstance(evidence, dict):
        raise Corrupt("INVALID_CALIBRATION_EVIDENCE")
    if evidence.get("method") != "DERIVED_CAD":
        return None
    if (
        not isinstance(evidence.get("unknown_regions"), list)
        or any(not isinstance(region, dict) for region in evidence["unknown_regions"])
        or not isinstance(evidence.get("source_candidate_id"), str)
        or evidence.get("physical_measurement") is not False
        or evidence.get("unit_basis") != "CAD_EXPORT_MM"
        or any(
            not isinstance(evidence.get(k), str)
            or len(evidence[k]) != 64
            or any(ch not in "0123456789abcdef" for ch in evidence[k])
            for k in ("source_step_sha256", "source_stl_sha256")
        )
    ):
        raise Corrupt("INVALID_DERIVED_PROVENANCE")
    return evidence


def _derived_coverage_block(evidence: dict[str, Any] | None) -> dict[str, Any] | None:
    if not evidence or not evidence.get("unknown_regions"):
        return None
    return {
        "status": "NEEDS_CLARIFICATION",
        "reason": "DERIVED_SOURCE_COVERAGE_UNKNOWN",
        "question": "Můžete dodat další sken dříve zakrytých oblastí?",
        "source_kind": "DERIVED_CAD",
        "unknown_regions": evidence["unknown_regions"],
        "candidate_created": False,
    }


def _prepare_reviewed_edit_mesh(
    vertices: NDArray[np.float64],
    faces: NDArray[np.int64],
    *,
    excluded_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from scan2cad_recovery.general_reconstruction import (
        _OPEN_SURFACE_CANDIDATE_FACE_LIMIT,
        _initial_open_surface_face_budget,
    )
    from scan2cad_recovery.mesh_quality_budget import prepare_with_adaptive_face_budget
    from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh

    maximum_faces = max(4, min(_OPEN_SURFACE_CANDIDATE_FACE_LIMIT, len(faces)))
    initial_faces = (
        maximum_faces
        if maximum_faces < 20_000
        else _initial_open_surface_face_budget(len(faces), maximum_faces=maximum_faces)
    )
    if len(faces) > maximum_faces:
        # Match the first-draft path for dense open scans: preserving the exact
        # reviewed mesh is safer than blocking the edit or presenting a lossy
        # approximation. The caller already bounds source meshes to 2M faces.
        from scan2cad_recovery.mesh_acceleration import compact_referenced_vertices

        exact_vertices, exact_faces = compact_referenced_vertices(vertices, faces)
        return {
            "vertices": exact_vertices,
            "faces": exact_faces,
            "deviation": None,
            "source_geometry_preserved": True,
            "face_budget": {
                "initial": initial_faces,
                "used": len(exact_faces),
                "maximum": maximum_faces,
                "refinements": 0,
                "ceiling_reached": True,
                "strategy": "SOURCE_PRESERVED",
            },
        }
    prepared = prepare_with_adaptive_face_budget(
        prepare_reviewed_mesh,
        vertices,
        faces,
        initial_faces=initial_faces,
        maximum_faces=maximum_faces,
        return_best_effort_at_cap=True,
        excluded_regions=excluded_regions if excluded_regions is not None else [],
    )
    if prepared.get("quality_review"):
        # A bad simplification estimate must not force users to discard a safe
        # edit. Keep the exact post-mask triangles and expose the rejected
        # estimate so review can proceed at full resolution.
        if len(faces) > 2_000_000:
            raise ValueError("MESH_TOO_COMPLEX")
        from scan2cad_recovery.mesh_acceleration import compact_referenced_vertices

        exact_vertices, exact_faces = compact_referenced_vertices(vertices, faces)
        return {
            "vertices": exact_vertices,
            "faces": exact_faces,
            "deviation": None,
            "source_geometry_preserved": True,
            "simplification_fallback": {
                "reason": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "deviation": prepared.get("deviation"),
                "certified": False,
            },
            "face_budget": {
                **(prepared.get("face_budget") or {}),
                "used": len(exact_faces),
                "maximum": maximum_faces,
                "strategy": "SOURCE_PRESERVED",
            },
        }
    return {**prepared, "source_geometry_preserved": False}


def _deduplicate_review_mesh(
    vertices: NDArray[np.float64], faces: NDArray[np.int64]
) -> tuple[NDArray[np.float64], NDArray[np.int64], dict[str, Any]]:
    """Reuse the bounded CUDA/PyMeshLab path for review-only mesh operations."""
    from time import perf_counter
    from scan2cad_recovery.mesh_acceleration import (
        deduplicate_mesh,
        prefer_gpu_mesh_deduplication,
    )

    source_vertices = np.asarray(vertices, dtype=np.float64)
    source_faces = np.asarray(faces, dtype=np.int64)
    started = perf_counter()
    prefer_gpu = prefer_gpu_mesh_deduplication(
        source_vertices,
        min_gpu_vertices=1_000_000,
    )
    unique_vertices, unique_faces, backend = deduplicate_mesh(
        source_vertices,
        source_faces,
        prefer_gpu=prefer_gpu,
        min_gpu_vertices=1_000_000,
        min_pymeshlab_vertices=250_000,
    )
    return (
        unique_vertices,
        unique_faces,
        {
            "vertex_deduplication_backend": backend,
            "vertex_deduplication_seconds": perf_counter() - started,
        },
    )


class _BestEffortMeshReview(ValueError):
    def __init__(self, result: dict[str, Any]) -> None:
        super().__init__("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        self.best_effort = result


def _manual_fixture_mesh_review(
    store: Store,
    project_id: str,
    asset: dict[str, Any],
    scale: float,
    payload: dict[str, Any],
    *,
    include_geometry: bool = False,
) -> dict[str, Any]:
    """Review a user-specified cut, bound to the exact source and plane."""
    import io
    import trimesh
    from scan2cad_recovery.scan_cleaning import (
        propose_manual_fixture_cut,
        apply_fixture_mesh_review,
    )

    if asset["kind"] not in ("stl", "obj"):
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "MESH_REQUIRED",
            "candidate_created": False,
        }
    raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
    mesh = trimesh.load(
        io.BytesIO(raw), file_type=asset["kind"], force="mesh", process=False
    )
    if not isinstance(mesh, trimesh.Trimesh) or not 0 < len(mesh.faces) <= 2_000_000:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "MESH_FORMAT_UNAVAILABLE",
            "candidate_created": False,
        }
    vertices, faces, mesh_preprocessing = _deduplicate_review_mesh(
        mesh.vertices, mesh.faces
    )
    vertices *= scale
    cut = propose_manual_fixture_cut(
        vertices,
        faces,
        point=payload["plane_point"],
        normal=payload["plane_normal"],
        removed_side=payload["removed_side"],
        margin=payload.get("margin", 0.0),
        excluded_regions=payload.get("excluded_regions", []),
    )
    selected, uncertain = cut["proposed_faces"], cut["uncertain_faces"]

    def sample(indices: NDArray[np.int64]) -> list[list[float]]:
        if len(indices) > 1024:
            indices = indices[np.linspace(0, len(indices) - 1, 1024, dtype=np.int64)]
        return cast(list[list[float]], vertices[faces[indices]].mean(axis=1).tolist())

    inherited = payload.get("source_provenance") or {}
    unknown_regions = list(cut["unknown_regions"]) + list(
        inherited.get("unknown_regions") or []
    )
    review = {
        "status": cut["status"],
        "reason": cut["reason"],
        "candidate_created": False,
        "confidence": None,
        "confidence_status": "UNKNOWN",
        "removed_face_count": len(selected),
        "uncertain_face_count": len(uncertain),
        "protected_face_count": len(cut["protected_faces"]),
        "removed_preview": sample(selected),
        "uncertain_preview": sample(uncertain),
        "unknown_regions": unknown_regions,
        "source_kind": "DERIVED_CAD" if inherited else "SCAN",
        "uncertainty": cut["uncertainty"]
        + (["Podklad je odvozený CAD model, ne nové měření."] if inherited else []),
        "after_preview": None,
        "mask_sha256": None,
        "mesh_preprocessing": mesh_preprocessing,
    }
    if cut["status"] != "REVIEW_REQUIRED":
        return review
    derived = apply_fixture_mesh_review(
        vertices,
        faces,
        cut,
        selected_faces=selected,
        excluded_regions=payload.get("excluded_regions", []),
    )
    if derived["nonmanifold_edge_count"]:
        review.update(status="NEEDS_CLARIFICATION", reason="NONMANIFOLD_MESH")
        return review
    try:
        prepared = _prepare_reviewed_edit_mesh(
            derived["vertices"],
            derived["faces"],
            excluded_regions=payload.get("excluded_regions", []),
        )
        if prepared.get("quality_review"):
            raise _BestEffortMeshReview(prepared)
    except ValueError as exc:
        if not isinstance(exc, _BestEffortMeshReview):
            raise
        best_effort = exc.best_effort
        preview_vertices = np.asarray(best_effort.get("vertices"), dtype=np.float64)
        preview_faces = np.asarray(best_effort.get("faces"), dtype=np.int64)
        deviation = best_effort.get("deviation")
        if (
            preview_vertices.ndim != 2
            or preview_vertices.shape[1:] != (3,)
            or not np.isfinite(preview_vertices).all()
            or preview_faces.ndim != 2
            or preview_faces.shape[1:] != (3,)
            or not len(preview_faces)
            or np.any(preview_faces < 0)
            or np.any(preview_faces >= len(preview_vertices))
            or not isinstance(deviation, dict)
            or deviation.get("within_limit") is not False
        ):
            raise
        derived.update(
            vertices=preview_vertices,
            faces=preview_faces,
            simplification_deviation=deviation,
        )
        review.update(
            status="NEEDS_CLARIFICATION",
            reason="SIMPLIFICATION_DEVIATION_TOO_HIGH",
            message="Náhled je připravený, ale zjednodušení by mohlo změnit tvar více, než dovoluje bezpečný limit.",
            question="Chcete upravit rovinu řezu, nebo místo ní označit oblast k odebrání?",
            next_step="Původní sken zůstává zachovaný; tento návrh nelze potvrdit.",
            simplification_quality_review={
                "status": "REVIEW_REQUIRED",
                "reason": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "deviation": deviation,
                "candidate_created": False,
            },
        )
        review["simplification_face_budget"] = best_effort.get("face_budget")
    else:
        derived.update(
            vertices=prepared["vertices"],
            faces=prepared["faces"],
            simplification_deviation=prepared["deviation"],
            remaining_geometry_preserved=prepared.get(
                "source_geometry_preserved", False
            ),
            simplification_fallback=prepared.get("simplification_fallback"),
        )
        review["simplification_face_budget"] = prepared.get("face_budget")
        review["remaining_geometry_preserved"] = prepared.get(
            "source_geometry_preserved", False
        )
        if prepared.get("simplification_fallback"):
            review["simplification_fallback"] = prepared["simplification_fallback"]
            review["message"] = (
                "Zjednodušení překročilo bezpečný limit, proto zůstaly zachovány "
                "všechny zbývající naskenované plochy."
            )
    h = hashlib.sha256(b"SCAN2CAD_MANUAL_CUT_V1\0")
    bound = {
        k: payload.get(k)
        for k in (
            "asset_sha256",
            "scale",
            "plane_point",
            "plane_normal",
            "removed_side",
            "margin",
            "excluded_regions",
        )
    }
    if payload.get("source_provenance"):
        bound["source_provenance"] = payload["source_provenance"]
    h.update(json.dumps(bound, sort_keys=True, separators=(",", ":")).encode())
    h.update(np.asarray(selected, dtype="<i8").tobytes())
    h.update(np.asarray(derived["vertices"], dtype="<f8").tobytes())
    h.update(np.asarray(derived["faces"], dtype="<i8").tobytes())
    review["mask_sha256"] = h.hexdigest()
    remaining = derived["faces"]
    pick = np.linspace(0, len(remaining) - 1, min(len(remaining), 1024), dtype=np.int64)
    review["after_preview"] = {
        "remaining_face_count": len(remaining),
        "removed_face_count": len(selected),
        "display_points": derived["vertices"][remaining[pick]].mean(axis=1).tolist(),
        "new_boundary_preview": derived["new_boundary_preview"],
        "new_boundary_edge_count": derived["new_boundary_edge_count"],
        "nonmanifold_edge_count": derived["nonmanifold_edge_count"],
        "deviation": derived["simplification_deviation"],
    }
    if include_geometry:
        review["_derived_mesh"] = derived
    return review


def _manual_fixture_region_mesh_review(
    store: Store,
    project_id: str,
    asset: dict[str, Any],
    scale: float,
    payload: dict[str, Any],
    *,
    include_geometry: bool = False,
) -> dict[str, Any]:
    """Build a revision-bound remove/keep brush preview from an exact mesh source."""
    import io
    import trimesh
    from scan2cad_recovery.scan_cleaning import (
        propose_manual_region_mask,
        apply_fixture_mesh_review,
    )

    if asset["kind"] not in ("stl", "obj"):
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "MESH_REQUIRED",
            "candidate_created": False,
        }
    raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
    mesh = trimesh.load(
        io.BytesIO(raw), file_type=asset["kind"], force="mesh", process=False
    )
    if not isinstance(mesh, trimesh.Trimesh) or not 0 < len(mesh.faces) <= 2_000_000:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "MESH_FORMAT_UNAVAILABLE",
            "candidate_created": False,
        }
    vertices, faces, mesh_preprocessing = _deduplicate_review_mesh(
        mesh.vertices, mesh.faces
    )
    vertices *= scale
    mask = propose_manual_region_mask(
        vertices[faces],
        remove_strokes=payload.get("remove_strokes", []),
        keep_strokes=payload.get("keep_strokes", []),
    )
    selected, uncertain, protected = (
        mask["removed_faces"],
        mask["uncertain_faces"],
        mask["protected_faces"],
    )

    def sample(indices: NDArray[np.int64]) -> list[list[float]]:
        if len(indices) > 1024:
            indices = indices[np.linspace(0, len(indices) - 1, 1024, dtype=np.int64)]
        return cast(list[list[float]], vertices[faces[indices]].mean(axis=1).tolist())

    inherited = payload.get("source_provenance") or {}
    unknown_regions = list(mask.get("unknown_regions", [])) + list(
        inherited.get("unknown_regions") or []
    )
    review = {
        "status": mask["status"],
        "reason": mask["reason"],
        "candidate_created": False,
        "confidence": None,
        "confidence_status": "UNKNOWN",
        "removed_face_count": len(selected),
        "uncertain_face_count": len(uncertain),
        "protected_face_count": len(protected),
        "removed_preview": sample(selected),
        "uncertain_preview": sample(uncertain),
        "unknown_regions": unknown_regions,
        "source_kind": "DERIVED_CAD" if inherited else "SCAN",
        "uncertainty": [
            "Označená plocha je ruční výběr, ne automatické rozpoznání stojanu.",
            "Zakrytý povrch zůstává neznámý a není doplněn.",
        ]
        + (["Podklad je odvozený CAD model, ne nové měření."] if inherited else []),
        "after_preview": None,
        "mask_sha256": None,
        "mesh_preprocessing": mesh_preprocessing,
    }
    if mask["status"] != "REVIEW_REQUIRED":
        return review
    proposal = {**mask, "proposed_faces": selected, "candidate_created": False}
    derived = apply_fixture_mesh_review(
        vertices, faces, proposal, selected_faces=selected
    )
    if derived["nonmanifold_edge_count"]:
        review.update(status="NEEDS_CLARIFICATION", reason="NONMANIFOLD_MESH")
        return review
    if not len(derived["faces"]):
        review.update(status="NEEDS_CLARIFICATION", reason="CUT_REMOVES_ALL_FACES")
        return review
    if not len(derived["faces"]):
        review.update(status="NEEDS_CLARIFICATION", reason="CUT_REMOVES_ALL_FACES")
        return review
    prepared = _prepare_reviewed_edit_mesh(derived["vertices"], derived["faces"])
    derived.update(
        vertices=prepared["vertices"],
        faces=prepared["faces"],
        simplification_deviation=prepared["deviation"],
        remaining_geometry_preserved=prepared.get("source_geometry_preserved", False),
        simplification_fallback=prepared.get("simplification_fallback"),
    )
    review["simplification_face_budget"] = prepared.get("face_budget")
    review["remaining_geometry_preserved"] = prepared.get(
        "source_geometry_preserved", False
    )
    if prepared.get("simplification_fallback"):
        review["simplification_fallback"] = prepared["simplification_fallback"]
        review["message"] = (
            "Zjednodušení překročilo bezpečný limit, proto zůstaly zachovány "
            "všechny zbývající naskenované plochy."
        )
    if prepared.get("quality_review"):
        deviation = prepared.get("deviation")
        review.update(
            status="NEEDS_CLARIFICATION",
            reason="SIMPLIFICATION_DEVIATION_TOO_HIGH",
            message="Náhled zachovává označenou oblast, ale zjednodušení překročilo bezpečný limit odchylky.",
            question="Chcete upravit označenou oblast, nebo dodat podrobnější sken?",
            next_step="Původní sken zůstává zachovaný; tento návrh nelze potvrdit.",
            simplification_quality_review={
                "status": "REVIEW_REQUIRED",
                "reason": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "deviation": deviation,
                "candidate_created": False,
            },
        )
    h = hashlib.sha256(b"SCAN2CAD_MANUAL_REGION_V1\\0")
    bound = {
        k: payload.get(k)
        for k in (
            "asset_sha256",
            "scale",
            "coordinate_frame_id",
            "remove_strokes",
            "keep_strokes",
        )
    }
    if payload.get("source_provenance"):
        bound["source_provenance"] = payload["source_provenance"]
    h.update(json.dumps(bound, sort_keys=True, separators=(",", ":")).encode())
    h.update(np.asarray(selected, dtype="<i8").tobytes())
    h.update(np.asarray(derived["vertices"], dtype="<f8").tobytes())
    h.update(np.asarray(derived["faces"], dtype="<i8").tobytes())
    review["mask_sha256"] = h.hexdigest()
    remaining = derived["faces"]
    pick = np.linspace(0, len(remaining) - 1, min(len(remaining), 1024), dtype=np.int64)
    review["after_preview"] = {
        "remaining_face_count": len(remaining),
        "removed_face_count": len(selected),
        "display_points": derived["vertices"][remaining[pick]].mean(axis=1).tolist(),
        "new_boundary_preview": derived["new_boundary_preview"],
        "new_boundary_edge_count": derived["new_boundary_edge_count"],
        "nonmanifold_edge_count": derived["nonmanifold_edge_count"],
        "deviation": derived["simplification_deviation"],
    }
    if include_geometry:
        review["_derived_mesh"] = derived
    return review


def _manual_fixture_cut_suggest_impl(
    store: Store, project_id: str, asset_id: str, expected_revision: int
) -> dict[str, Any]:
    try:
        from scan2cad_recovery.scan_cleaning import suggest_manual_fixture_cut

        with store.connect() as c:
            store.check(c, project_id, expected_revision)
        asset, scale, points = _cleaning_asset(store, project_id, asset_id)
        result = suggest_manual_fixture_cut(points * scale)
        return {
            **result,
            "project_id": project_id,
            "asset_id": asset_id,
            "coordinate_space": "MM",
            "revision": expected_revision,
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return _cleaning_integrity_error(exc, project_id)
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": str(exc),
            "candidate_created": False,
        }


def _manual_fixture_cut_propose_impl(
    store: Store,
    project_id: str,
    asset_id: str,
    expected_revision: int,
    point: Any,
    normal: Any,
    removed_side: Any,
    margin: Any = 0.0,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    try:
        with store.connect() as c:
            store.check(c, project_id, expected_revision)
        asset, scale, _ = _cleaning_asset(store, project_id, asset_id)
        payload = {
            "kind": "MANUAL_FIXTURE_CUT",
            "asset_id": asset_id,
            "asset_sha256": asset["sha256"],
            "scale": scale,
            "coordinate_space": "MM",
            "calibration_status": "CONFIRMED",
            "plane_point": point,
            "plane_normal": normal,
            "removed_side": removed_side,
            "margin": margin,
            "excluded_regions": excluded_regions or [],
        }
        payload["source_provenance"] = _derived_asset_evidence(
            store, project_id, asset_id
        )
        review = _manual_fixture_mesh_review(store, project_id, asset, scale, payload)
        payload.update(
            proposal_status=review["status"],
            mesh_review=review,
            unknown_regions=review.get("unknown_regions", []),
        )
        saved = _save_cleaning_workflow(
            store,
            project_id,
            expected_revision,
            payload["kind"],
            payload,
            review["status"],
        )
        compact_review = {
            key: value
            for key, value in review.items()
            if key not in ("removed_preview", "uncertain_preview", "after_preview")
        }
        return {
            **compact_review,
            "kind": payload["kind"],
            "project_id": project_id,
            "asset_id": asset_id,
            "coordinate_space": "MM",
            "mesh_review": review,
            **saved,
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return _cleaning_integrity_error(exc, project_id)
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": str(exc),
            "candidate_created": False,
        }


def _manual_fixture_region_propose_impl(
    store: Store,
    project_id: str,
    asset_id: str,
    expected_revision: int,
    remove_strokes: Any,
    keep_strokes: Any = None,
    coordinate_frame_id: str = "SCAN_CALIBRATED",
    source_sha256: str | None = None,
) -> dict[str, Any]:
    try:
        if coordinate_frame_id != "SCAN_CALIBRATED":
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "MANUAL_REGION_FRAME_REQUIRED",
                "candidate_created": False,
            }
        with store.connect() as c:
            store.check(c, project_id, expected_revision)
        asset, scale, _ = _cleaning_asset(store, project_id, asset_id)
        if source_sha256 is not None and source_sha256 != asset["sha256"]:
            return {
                "status": "STALE_SOURCE",
                "reason": "SOURCE_SHA256_MISMATCH",
                "candidate_created": False,
            }
        payload = {
            "kind": "MANUAL_FIXTURE_REGION",
            "asset_id": asset_id,
            "asset_sha256": asset["sha256"],
            "scale": scale,
            "coordinate_space": "MM",
            "coordinate_frame_id": coordinate_frame_id,
            "calibration_status": "CONFIRMED",
            "remove_strokes": remove_strokes,
            "keep_strokes": keep_strokes or [],
        }
        payload["source_provenance"] = _derived_asset_evidence(
            store, project_id, asset_id
        )
        review = _manual_fixture_region_mesh_review(
            store, project_id, asset, scale, payload
        )
        payload.update(
            proposal_status=review["status"],
            mesh_review=review,
            unknown_regions=review.get("unknown_regions", []),
        )
        saved = _save_cleaning_workflow(
            store,
            project_id,
            expected_revision,
            payload["kind"],
            payload,
            review["status"],
        )
        return {
            **review,
            "kind": payload["kind"],
            "project_id": project_id,
            "asset_id": asset_id,
            "coordinate_space": "MM",
            "coordinate_frame_id": coordinate_frame_id,
            "mesh_review": review,
            **saved,
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return _cleaning_integrity_error(exc, project_id)
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": str(exc),
            "candidate_created": False,
        }


def _crop_box_propose_impl(
    store: Store,
    project_id: str,
    asset_id: str,
    expected_revision: int,
    bounds: dict[str, Any],
) -> dict[str, Any]:
    try:
        with store.connect() as c:
            store.check(c, project_id, expected_revision)
        asset, scale, _ = _cleaning_asset(store, project_id, asset_id)
        if not bounds or "min" not in bounds or "max" not in bounds:
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "bounds must specify min and max 3D vectors",
                "candidate_created": False,
            }

        import io
        import trimesh

        raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
        mesh = trimesh.load(
            io.BytesIO(raw),
            file_type=asset["kind"],
            force="mesh" if asset["kind"] in ("stl", "obj") else None,
            process=False,
        )
        pts = mesh.vertices if hasattr(mesh, "vertices") else mesh
        scale_val = scale if scale is not None else 1.0
        pts_mm = np.asarray(pts, dtype=np.float64) * scale_val

        from scan2cad_recovery.scan_cleaning import propose_crop_box

        result = propose_crop_box(
            pts_mm, min_bounds=bounds["min"], max_bounds=bounds["max"]
        )

        payload = {
            "kind": "SPATIAL_CROP_BOX",
            "asset_id": asset_id,
            "asset_sha256": asset["sha256"],
            "scale": scale,
            "coordinate_space": "MM",
            "calibration_status": "CONFIRMED",
            "bounds": result["bounds"],
            "proposal_status": result["status"],
            "total_points": result["total_points"],
            "kept_count": result["kept_count"],
            "removed_count": result["removed_count"],
        }
        saved = _save_cleaning_workflow(
            store,
            project_id,
            expected_revision,
            "SPATIAL_CROP_BOX",
            payload,
            result["status"],
        )
        return {
            **result,
            "kind": "SPATIAL_CROP_BOX",
            "project_id": project_id,
            "asset_id": asset_id,
            "coordinate_space": "MM",
            **saved,
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return _cleaning_integrity_error(exc, project_id)
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": str(exc),
            "candidate_created": False,
        }


def _fixture_mesh_review(
    store: Store,
    project_id: str,
    part: dict[str, Any],
    fixture: dict[str, Any],
    part_scale: float,
    fixture_scale: float,
    proposal: dict[str, Any],
    excluded_regions: list[dict[str, Any]] | None = None,
    *,
    include_geometry: bool = False,
) -> dict[str, Any] | None:
    """Add advisory face-level evidence; this never defines an applied mask."""
    if part["kind"] not in ("stl", "obj") or fixture["kind"] not in ("stl", "obj"):
        return None
    if proposal.get("status") != "REVIEW_REQUIRED":
        return None
    import io
    import trimesh
    from scan2cad_recovery.scan_cleaning import (
        review_fixture_mesh_faces,
        protected_mesh_face_mask,
        apply_fixture_mesh_review,
        prepare_reviewed_mesh,
    )

    # Verify bytes against the stored digest before interpreting topology.
    part_bytes = store.read_checked(project_id, part["relative_path"], part["sha256"])
    fixture_bytes = store.read_checked(
        project_id, fixture["relative_path"], fixture["sha256"]
    )
    try:
        pm = trimesh.load(
            io.BytesIO(part_bytes), file_type=part["kind"], force="mesh", process=False
        )
        fm = trimesh.load(
            io.BytesIO(fixture_bytes),
            file_type=fixture["kind"],
            force="mesh",
            process=False,
        )
        if (
            not isinstance(pm, trimesh.Trimesh)
            or not isinstance(fm, trimesh.Trimesh)
            or not 0 < len(pm.faces) <= 2_000_000
            or not 0 < len(fm.faces) <= 100_000
        ):
            return {"status": "UNAVAILABLE", "reason": "MESH_REVIEW_BUDGET_OR_FORMAT"}
        transform = proposal["registration"]["transform"]
        rotation = np.asarray(transform["rotation"], dtype=np.float64)
        translation = np.asarray(transform["translation"], dtype=np.float64)
        if (
            rotation.shape != (3, 3)
            or translation.shape != (3,)
            or not np.isfinite(rotation).all()
            or not np.isfinite(translation).all()
        ):
            raise ValueError("INVALID_REGISTRATION")
        # STL commonly repeats the same vertex per face. Merge only exactly
        # coincident coordinates and keep face order; no surface is generated.
        part_vertices, part_faces, mesh_preprocessing = _deduplicate_review_mesh(
            pm.vertices,
            pm.faces,
        )
        part_vertices *= part_scale
        part_triangles = part_vertices[part_faces]
        fixture_triangles = (
            np.asarray(fm.triangles, dtype=np.float64) * fixture_scale @ rotation
            + translation
        )
        diagonal = float(np.linalg.norm(np.ptp(part_triangles.reshape(-1, 3), axis=0)))
        review = review_fixture_mesh_faces(
            part_triangles, fixture_triangles, tolerance=max(diagonal * 0.003, 1e-5)
        )
        proposed = review["proposed_faces"]
        uncertain = review["uncertain_faces"]
        protected = protected_mesh_face_mask(part_triangles[proposed], excluded_regions)
        effective = proposed[~protected]
        after_preview = None
        derived = None
        mask_sha256 = None
        if 0 < len(effective) < len(part_faces):
            derived = apply_fixture_mesh_review(
                part_vertices, part_faces, review, selected_faces=effective
            )
            original_count = len(derived["faces"])
            prepared = prepare_reviewed_mesh(
                derived["vertices"], derived["faces"], excluded_regions=excluded_regions
            )
            derived["vertices"] = prepared["vertices"]
            derived["faces"] = prepared["faces"]
            derived["simplification_deviation"] = prepared["deviation"]
            digest = hashlib.sha256(b"SCAN2CAD_REVIEWED_MESH_V2\0")
            digest.update(np.asarray(effective, dtype="<i8").tobytes())
            digest.update(np.asarray(derived["vertices"], dtype="<f8").tobytes())
            digest.update(np.asarray(derived["faces"], dtype="<i8").tobytes())
            mask_sha256 = digest.hexdigest()
            remaining = derived["faces"]
            sample_indices = np.linspace(
                0, len(remaining) - 1, min(len(remaining), 512), dtype=np.int64
            )
            after_preview = {
                "remaining_face_count": len(remaining),
                "removed_face_count": len(effective),
                "remaining_before_simplification": original_count,
                "deviation": prepared["deviation"],
                "display_points": derived["vertices"][remaining[sample_indices]]
                .mean(axis=1)
                .tolist(),
                "new_boundary_edge_count": derived["new_boundary_edge_count"],
                "new_boundary_preview": derived["new_boundary_preview"],
                "nonmanifold_edge_count": derived["nonmanifold_edge_count"],
            }

        def sample_centres(indices: NDArray[np.int64]) -> list[list[float]]:
            if len(indices) > 64:
                indices = indices[np.linspace(0, len(indices) - 1, 64, dtype=np.int64)]
            return cast(list[list[float]], part_triangles[indices].mean(axis=1).tolist())

        summary = {
            "status": "REVIEW_ONLY",
            "face_count": len(part_triangles),
            "proposed_face_count": len(proposed),
            "uncertain_face_count": len(uncertain),
            "protected_face_count": int(np.count_nonzero(protected)),
            "after_preview": after_preview,
            "mesh_preprocessing": mesh_preprocessing,
            "mask_sha256": mask_sha256,
            "unsupported_face_count": len(review["unsupported_faces"]),
            "proposed_face_centres": sample_centres(proposed),
            "uncertain_face_centres": sample_centres(uncertain),
            "search_complete": False,
            "face_mask_applied": False,
            "connectivity": "EXACT_COINCIDENCE_ASSUMED",
        }
        if include_geometry and derived is not None:
            summary["_derived_mesh"] = derived
        return summary
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return {
            "status": "UNAVAILABLE",
            "reason": str(exc) or "MESH_REVIEW_UNAVAILABLE",
        }


def _fixture_removal_propose_impl(
    store: Store,
    project_id: str,
    part_asset_id: str,
    fixture_asset_id: str,
    expected_revision: int,
    excluded_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    try:
        from scan2cad_recovery.scan_cleaning import propose_fixture_removal

        with store.connect() as c:
            store.check(c, project_id, expected_revision)
        part, part_scale, part_points = _cleaning_asset(
            store, project_id, part_asset_id
        )
        fixture, fixture_scale, fixture_points = _cleaning_asset(
            store, project_id, fixture_asset_id
        )
        for asset_id in (part_asset_id, fixture_asset_id):
            blocked = _derived_coverage_block(
                _derived_asset_evidence(store, project_id, asset_id)
            )
            if blocked:
                return {**blocked, "project_id": project_id, "asset_id": asset_id}
        proposal = propose_fixture_removal(
            part_points,
            fixture_points,
            part_scale=part_scale,
            fixture_scale=fixture_scale,
            excluded_regions=excluded_regions,
        )
        mesh_review = _fixture_mesh_review(
            store,
            project_id,
            part,
            fixture,
            part_scale,
            fixture_scale,
            proposal,
            excluded_regions,
        )
        payload = {
            "kind": "FIXTURE_REMOVAL",
            "part_asset_id": part_asset_id,
            "fixture_asset_id": fixture_asset_id,
            "part_sha256": part["sha256"],
            "fixture_sha256": fixture["sha256"],
            "part_scale": part_scale,
            "fixture_scale": fixture_scale,
            "proposal_status": proposal["status"],
            "scale": part_scale,
            "coordinate_space": "MM",
            "calibration_status": "CONFIRMED",
            "proposal_reason": proposal.get("reason"),
            "confidence": proposal.get("confidence"),
            "unknown_regions": proposal.get("unknown_regions", []),
            "registration": proposal.get("registration"),
            "mesh_review": mesh_review,
            "excluded_regions": excluded_regions or [],
        }
        removed_indices = proposal.get("removed_indices", [])
        removed_points = proposal.get("removed_points", [])
        payload["removed_preview"] = [
            {"index": index, "point": removed_points[i]}
            for i, index in enumerate(removed_indices[:50])
        ]
        saved = _save_cleaning_workflow(
            store,
            project_id,
            expected_revision,
            "FIXTURE_REMOVAL",
            payload,
            proposal["status"],
        )
        proposal["removed_indices"] = None
        return {
            **proposal,
            "kind": "FIXTURE_REMOVAL",
            "removed_points": None,
            "mesh_review": mesh_review,
            "removed_preview": payload["removed_preview"],
            "scale_mm_per_source_unit": part_scale,
            "coordinate_space": "MM",
            "calibration_status": "CONFIRMED",
            "removed_count": len(removed_points),
            "project_id": project_id,
            "part_asset_id": part_asset_id,
            "fixture_asset_id": fixture_asset_id,
            **saved,
            "workflow_id": saved["workflow_id"],
            "revision": saved["revision"],
            "question": proposal.get("uncertainty", [None])[0]
            if proposal["status"] != "REVIEW_REQUIRED"
            else None,
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return _cleaning_integrity_error(exc, project_id)
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": str(exc),
            "project_id": project_id,
            "candidate_created": False,
        }


def _cross_mesh_review(
    store: Store,
    project_id: str,
    asset: dict[str, Any],
    scale: float | None,
    proposal: dict[str, Any],
    exclusions: list[dict[str, Any]],
    *,
    include_geometry: bool = False,
) -> dict[str, Any] | None:
    """Bind conservative cross or rotational face evidence to a review."""
    if (
        asset["kind"] not in ("stl", "obj")
        or proposal.get("status") != "REVIEW_REQUIRED"
    ):
        return None
    import io
    import trimesh
    from scan2cad_recovery.scan_cleaning import (
        propose_cross_mesh,
        propose_rotational_mesh,
        prepare_reviewed_mesh,
        validate_cross_against_original,
    )

    raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
    try:
        mesh = trimesh.load(
            io.BytesIO(raw), file_type=asset["kind"], force="mesh", process=False
        )
        if (
            not isinstance(mesh, trimesh.Trimesh)
            or not 0 < len(mesh.faces) <= 2_000_000
        ):
            return {
                "status": "UNAVAILABLE",
                "reason": "MESH_REVIEW_TOO_COMPLEX",
                "candidate_created": False,
            }
        original_vertices, inverse = np.unique(
            np.asarray(mesh.vertices, dtype=np.float64), axis=0, return_inverse=True
        )
        original_vertices *= scale if scale is not None else 1.0
        original_faces = inverse[np.asarray(mesh.faces, dtype=np.int64)]
        prepared = prepare_reviewed_mesh(
            original_vertices,
            original_faces,
            max_faces=20_000,
            excluded_regions=exclusions,
        )
        vertices, faces = prepared["vertices"], prepared["faces"]
        rotational = "axis" in proposal and "cross" not in proposal
        tolerance = (
            max(float(np.linalg.norm(np.ptp(vertices, axis=0))) * 0.0015, 1e-6)
            if rotational
            else proposal["tolerance"]
        )
        if rotational:
            axis = proposal["axis"]
            review = propose_rotational_mesh(
                vertices,
                faces,
                axis_origin=axis["origin"],
                axis_direction=axis["direction"],
                tolerance=tolerance,
                excluded_regions=exclusions,
            )
        else:
            cross = proposal["cross"]
            review = propose_cross_mesh(
                vertices,
                faces,
                cross_origin=cross["origin"],
                normal_u=cross["normals"][0],
                normal_v=cross["normals"][1],
                tolerance=tolerance,
                excluded_regions=exclusions,
            )
        added = review.pop("added_triangles")
        source_indices = review.pop("source_face_indices")
        original_check = None
        needs_full_resolution = bool(review.get("requires_full_resolution"))
        if (
            prepared["deviation"] is not None
            and len(added)
            and not needs_full_resolution
        ):
            original_check = validate_cross_against_original(
                original_vertices,
                original_faces,
                vertices,
                faces,
                added,
                source_indices,
                excluded_regions=exclusions,
            )
            safe = original_check["safe_added_indices"]
            added, source_indices = added[safe], source_indices[safe]
            if not len(added):
                review["reason"] = "ORIGINAL_SUPPORT_NOT_CONFIRMED"
        sample: NDArray[np.int64] = (
            np.linspace(0, len(added) - 1, min(len(added), 128), dtype=np.int64)
            if len(added)
            else np.empty(0, dtype=np.int64)
        )
        deviation = prepared["deviation"]
        if deviation is not None and scale is None:
            deviation = dict(deviation)
            deviation["max_source_units"] = deviation.pop("max_mm")
        summary = {
            **review,
            "added_face_count": len(added),
            "added_preview": added[sample].mean(axis=1).tolist() if len(added) else [],
            "original_face_count": len(original_faces),
            "simplification_deviation": deviation,
            "original_support_complete": False,
            "original_unsupported_count": original_check["unsupported_count"]
            if original_check
            else 0,
            "original_overlap_count": original_check["overlap_count"]
            if original_check
            else 0,
            "mask_sha256": None,
            "after_preview": None,
            "unknown_regions": [
                {"reason": "UNOBSERVED_SOURCE_SURFACE", "status": "UNKNOWN"}
            ],
            "uncertainty": "Odpovídající plochy jsou pouze odhad; chybějící povrch zůstává neznámý.",
        }
        if len(added):
            summary["unknown_regions"].append(
                {
                    "reason": "INFERRED_ROTATIONAL_SURFACE"
                    if rotational
                    else "INFERRED_CROSS_SURFACE",
                    "status": "ESTIMATED",
                    "min": added.reshape(-1, 3).min(axis=0).tolist(),
                    "max": added.reshape(-1, 3).max(axis=0).tolist(),
                }
            )
        if needs_full_resolution and prepared["deviation"] is not None:
            summary["reason"] = "FULL_RESOLUTION_SUPPORT_REQUIRED"
            return summary
        if (
            not len(added)
            or scale is None
            or float(proposal.get("confidence") or 0) < 0.8
        ):
            if scale is None:
                summary["reason"] = "CALIBRATION_REQUIRED"
            elif len(added):
                summary["reason"] = (
                    "ROTATIONAL_SYMMETRY_WEAK" if rotational else "CROSS_SYMMETRY_WEAK"
                )
            return summary
        # No inferred triangle may overlap another inferred triangle's box.
        # This can reject adjacent safe patches; it never asserts they are clear.
        if len(added) > 1:
            from scipy.spatial import cKDTree  # type: ignore[import-untyped]

            lower, upper = added.min(axis=1), added.max(axis=1)
            centers = (lower + upper) * 0.5
            radii = np.linalg.norm((upper - lower) * 0.5, axis=1)
            tree = cKDTree(centers)
            max_radius = float(radii.max())
            epsilon = max(float(np.linalg.norm(np.ptp(vertices, axis=0))) * 1e-8, 1e-10)
            for i in range(len(added)):
                neighbors = tree.query_ball_point(
                    centers[i], float(radii[i]) + max_radius + epsilon
                )
                if len(neighbors) > 5000:
                    summary["reason"] = "ADDED_FACE_OVERLAP_AMBIGUOUS"
                    return summary
                neighbors = [j for j in neighbors if j > i]
                if neighbors and np.any(
                    np.all(lower[neighbors] <= upper[i] + epsilon, axis=1)
                    & np.all(upper[neighbors] >= lower[i] - epsilon, axis=1)
                ):
                    summary["reason"] = "ADDED_FACE_OVERLAP_AMBIGUOUS"
                    return summary
        original = vertices[faces]
        all_triangles = np.concatenate((original, added), axis=0)
        combined_vertices, inverse = np.unique(
            all_triangles.reshape(-1, 3), axis=0, return_inverse=True
        )
        combined_faces = inverse.reshape(-1, 3)
        if len(combined_faces) > 25_000 or len(
            np.unique(np.sort(combined_faces, axis=1), axis=0)
        ) != len(combined_faces):
            summary["reason"] = "MESH_TOPOLOGY_AMBIGUOUS"
            return summary
        combined = trimesh.Trimesh(
            vertices=combined_vertices, faces=combined_faces, process=False
        )
        counts = np.bincount(combined.edges_unique_inverse)
        if np.any(counts > 2):
            summary["reason"] = "NONMANIFOLD_MESH"
            return summary
        boundary = combined.edges_unique[counts == 1]
        digest = hashlib.sha256(
            b"SCAN2CAD_REVIEWED_ROTATIONAL_MESH_V1\0"
            if rotational
            else b"SCAN2CAD_REVIEWED_CROSS_MESH_V1\0"
        )
        bound = {
            "asset_sha256": asset["sha256"],
            "scale": scale,
            "tolerance": tolerance,
            "excluded_regions": exclusions,
        }
        if rotational:
            bound["axis"] = {"origin": axis["origin"], "direction": axis["direction"]}
        else:
            bound["cross"] = {"origin": cross["origin"], "normals": cross["normals"]}
        digest.update(
            json.dumps(
                bound, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        )
        digest.update(np.asarray(source_indices, dtype="<i8").tobytes())
        digest.update(np.asarray(combined_vertices, dtype="<f8").tobytes())
        digest.update(np.asarray(combined_faces, dtype="<i8").tobytes())
        selected = np.linspace(
            0, len(combined_faces) - 1, min(len(combined_faces), 512), dtype=np.int64
        )
        boundary_sample = (
            boundary[
                np.linspace(
                    0, len(boundary) - 1, min(len(boundary), 128), dtype=np.int64
                )
            ]
            if len(boundary)
            else boundary
        )
        summary.update(
            {
                "status": "REVIEW_REQUIRED",
                "reason": "USER_CONFIRMATION_REQUIRED",
                "mask_sha256": digest.hexdigest(),
                "after_preview": {
                    "remaining_face_count": len(combined_faces),
                    "added_face_count": len(added),
                    "original_face_count": len(original_faces),
                    "deviation": deviation,
                    "display_points": combined_vertices[combined_faces[selected]]
                    .mean(axis=1)
                    .tolist(),
                    "added_preview": summary["added_preview"],
                    "new_boundary_preview": combined_vertices[boundary_sample]
                    .mean(axis=1)
                    .tolist(),
                    "boundary_edge_count": len(boundary),
                },
            }
        )
        if include_geometry:
            summary["_derived_mesh"] = {
                "vertices": combined_vertices,
                "faces": combined_faces,
                "boundary_edge_count": len(boundary),
                "nonmanifold_edge_count": 0,
                "new_boundary_edge_count": None,
                "added_face_count": len(added),
                "simplification_deviation": deviation,
            }
        return summary
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return {"status": "UNAVAILABLE", "reason": str(exc), "candidate_created": False}


def _mirror_mesh_review(
    store: Store,
    project_id: str,
    asset: dict[str, Any],
    scale: float | None,
    proposal: dict[str, Any],
    exclusions: list[dict[str, Any]],
    *,
    include_geometry: bool = False,
) -> dict[str, Any] | None:
    """Build a bounded review of inferred faces, tied to exact geometry."""
    if (
        asset["kind"] not in ("stl", "obj")
        or proposal.get("status") != "REVIEW_REQUIRED"
    ):
        return None
    import io
    import trimesh
    from scan2cad_recovery.scan_cleaning import (
        propose_mirror_mesh,
        prepare_reviewed_mesh,
        validate_mirror_against_original,
    )

    raw = store.read_checked(project_id, asset["relative_path"], asset["sha256"])
    try:
        mesh = trimesh.load(
            io.BytesIO(raw), file_type=asset["kind"], force="mesh", process=False
        )
        if (
            not isinstance(mesh, trimesh.Trimesh)
            or not 0 < len(mesh.faces) <= 2_000_000
        ):
            return {"status": "UNAVAILABLE", "reason": "MESH_FORMAT_UNAVAILABLE"}
        vertices, inverse = np.unique(
            np.asarray(mesh.vertices, dtype=np.float64), axis=0, return_inverse=True
        )
        vertices *= scale if scale is not None else 1.0
        faces = inverse[np.asarray(mesh.faces, dtype=np.int64)]
        original_vertices, original_faces = vertices, faces
        original_face_count = len(faces)
        prepared = prepare_reviewed_mesh(
            vertices, faces, max_faces=20_000, excluded_regions=exclusions
        )
        vertices, faces = prepared["vertices"], prepared["faces"]
        plane = proposal["plane"]
        review = propose_mirror_mesh(
            vertices,
            faces,
            plane_point=plane["point"],
            plane_normal=plane["normal"],
            excluded_regions=exclusions,
        )
        added = review.pop("added_triangles", np.empty((0, 3, 3)))
        source_indices = review.pop("source_face_indices", np.empty(0, dtype=np.int64))
        original_support = review.get("support_ratio", 0.0)
        if prepared["deviation"] is not None and len(added):
            checked = validate_mirror_against_original(
                original_vertices,
                original_faces,
                vertices,
                faces,
                added,
                plane_point=plane["point"],
                plane_normal=plane["normal"],
                excluded_regions=exclusions,
            )
            added = added[checked["safe_added_indices"]]
            source_indices = source_indices[checked["safe_added_indices"]]
            original_support = checked["support_ratio"]
            review["original_overlap_face_count"] = checked["overlap_face_count"]
            if not len(added):
                review.update(
                    {"status": "NEEDS_REVIEW", "reason": "NO_UNAMBIGUOUS_MISSING_FACES"}
                )
            elif original_support < 0.7 or checked["supported_face_count"] < 2:
                review.update(
                    {
                        "status": "PREVIEW_ONLY",
                        "reason": "SYMMETRY_EVIDENCE_WEAK_ON_ORIGINAL",
                    }
                )
        count = len(added)
        sample: NDArray[np.int64] = (
            np.linspace(0, count - 1, min(count, 128), dtype=np.int64)
            if count
            else np.empty(0, dtype=np.int64)
        )
        deviation = prepared["deviation"]
        if deviation is not None and scale is None:
            deviation = dict(deviation)
            deviation["max_source_units"] = deviation.pop("max_mm")
        summary = {
            **review,
            "added_face_count": count,
            "added_preview": added[sample].mean(axis=1).tolist() if count else [],
            "original_face_count": original_face_count,
            "simplification_deviation": deviation,
            "original_support_ratio": original_support,
            "connectivity": "EXACT_COINCIDENCE_ASSUMED",
            "after_preview": None,
            "mask_sha256": None,
        }
        if review["status"] == "REVIEW_REQUIRED" and scale is None:
            summary.update({"status": "PREVIEW_ONLY", "reason": "CALIBRATION_REQUIRED"})
        elif review["status"] == "REVIEW_REQUIRED" and len(faces) + count > 25_000:
            summary.update({"status": "PREVIEW_ONLY", "reason": "MESH_TOO_COMPLEX"})
        elif review["status"] == "REVIEW_REQUIRED":
            all_triangles = np.concatenate((vertices[faces], added), axis=0)
            combined_vertices, combined_inverse = np.unique(
                all_triangles.reshape(-1, 3), axis=0, return_inverse=True
            )
            combined_faces = combined_inverse.reshape(-1, 3)
            combined = trimesh.Trimesh(
                vertices=combined_vertices, faces=combined_faces, process=False
            )
            edge_counts = np.bincount(combined.edges_unique_inverse)
            boundary = combined.edges_unique[edge_counts == 1]
            nonmanifold = int(np.count_nonzero(edge_counts > 2))
            if nonmanifold:
                summary.update({"status": "PREVIEW_ONLY", "reason": "NONMANIFOLD_MESH"})
            else:
                digest = hashlib.sha256(b"SCAN2CAD_REVIEWED_MIRROR_MESH_V1\0")
                digest.update(np.asarray(source_indices, dtype="<i8").tobytes())
                digest.update(np.asarray(combined_vertices, dtype="<f8").tobytes())
                digest.update(np.asarray(combined_faces, dtype="<i8").tobytes())
                sampled = np.linspace(
                    0,
                    len(combined_faces) - 1,
                    min(len(combined_faces), 512),
                    dtype=np.int64,
                )
                boundary_sample = (
                    boundary[
                        np.linspace(
                            0,
                            len(boundary) - 1,
                            min(len(boundary), 128),
                            dtype=np.int64,
                        )
                    ]
                    if len(boundary)
                    else boundary
                )
                summary["mask_sha256"] = digest.hexdigest()
                summary["after_preview"] = {
                    "remaining_face_count": len(combined_faces),
                    "added_face_count": count,
                    "original_face_count": original_face_count,
                    "deviation": deviation,
                    "display_points": combined_vertices[combined_faces[sampled]]
                    .mean(axis=1)
                    .tolist(),
                    "added_preview": summary["added_preview"],
                    "new_boundary_preview": combined_vertices[boundary_sample]
                    .mean(axis=1)
                    .tolist(),
                    "boundary_edge_count": len(boundary),
                }
                if include_geometry:
                    summary["_derived_mesh"] = {
                        "vertices": combined_vertices,
                        "faces": combined_faces,
                        "boundary_edge_count": len(boundary),
                        "nonmanifold_edge_count": nonmanifold,
                        "new_boundary_edge_count": None,
                        "added_face_count": count,
                        "simplification_deviation": deviation,
                    }
        return summary
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return {
            "status": "UNAVAILABLE",
            "reason": str(exc) or "MESH_REVIEW_UNAVAILABLE",
        }


def _symmetry_repair_propose_impl(
    store: Store,
    project_id: str,
    asset_id: str,
    mode: str,
    expected_revision: int,
    gizmo: str = "cross",
    plane_point: list[float] | None = None,
    plane_normal: list[float] | None = None,
    axis_origin: list[float] | None = None,
    axis_direction: list[float] | None = None,
    excluded_regions: list[dict[str, Any]] | None = None,
    cross_origin: list[float] | None = None,
    normal_u: list[float] | None = None,
    normal_v: list[float] | None = None,
) -> dict[str, Any]:
    try:
        from scan2cad_recovery.scan_cleaning import (
            propose_mirror_completion,
            propose_rotational_symmetry,
            propose_mirror_cross,
        )

        with store.connect() as c:
            store.check(c, project_id, expected_revision)
        asset, scale, raw_points = _cleaning_asset(
            store,
            project_id,
            asset_id,
            require_calibration=False,
        )
        provenance = _derived_asset_evidence(store, project_id, asset_id)
        blocked = _derived_coverage_block(provenance)
        if blocked:
            return {**blocked, "project_id": project_id, "asset_id": asset_id}
        points = raw_points * (scale if scale is not None else 1.0)
        exclusions = list(excluded_regions or [])
        if mode == "MIRROR_PLANE":
            proposal = propose_mirror_completion(
                points,
                plane_point=plane_point,
                plane_normal=plane_normal,
                excluded_regions=exclusions,
            )
            payload = {
                "kind": mode,
                "plane_point": proposal.get("plane", {}).get("point"),
                "plane_normal": proposal.get("plane", {}).get("normal"),
                "excluded_regions": exclusions,
            }
            samples = proposal.get("added_points", [])
            proposal["added_points"] = None
            proposal["added_count"] = len(samples)
            mesh_review = _mirror_mesh_review(
                store, project_id, asset, scale, proposal, exclusions
            )
            if mesh_review is not None:
                proposal["mesh_review"] = mesh_review
                payload["mesh_review"] = mesh_review
        elif mode == "MIRROR_CROSS":
            proposal = propose_mirror_cross(
                points,
                cross_origin=cross_origin,
                normal_u=normal_u,
                normal_v=normal_v,
                excluded_regions=exclusions,
            )
            cross = proposal["cross"]
            payload = {
                "kind": mode,
                "cross_origin": cross["origin"],
                "normal_u": cross["normals"][0],
                "normal_v": cross["normals"][1],
                "excluded_regions": exclusions,
            }
            mesh_review = _cross_mesh_review(
                store, project_id, asset, scale, proposal, exclusions
            )
            if mesh_review is not None:
                proposal["mesh_review"] = mesh_review
                payload["mesh_review"] = mesh_review
                proposal["unknown_regions"] = mesh_review.get(
                    "unknown_regions", proposal.get("unknown_regions", [])
                )
        elif mode == "ROTATIONAL_AXIS":
            proposal = propose_rotational_symmetry(
                points,
                gizmo=gizmo,
                axis_origin=axis_origin,
                axis_direction=axis_direction,
                excluded_regions=exclusions,
                auto_adjust=axis_origin is None and axis_direction is None,
            )
            payload = {
                "kind": mode,
                "gizmo": gizmo,
                "axis_origin": proposal.get("axis", {}).get("origin", axis_origin),
                "axis_direction": proposal.get("axis", {}).get(
                    "direction", axis_direction
                ),
                "excluded_regions": exclusions,
            }
            mesh_review = _cross_mesh_review(
                store, project_id, asset, scale, proposal, exclusions
            )
            if mesh_review is not None:
                proposal["mesh_review"] = mesh_review
                payload["mesh_review"] = mesh_review
                proposal["unknown_regions"] = mesh_review.get(
                    "unknown_regions", proposal.get("unknown_regions", [])
                )
        else:
            return {
                "status": "INVALID_MODE",
                "allowed_modes": ["MIRROR_PLANE", "MIRROR_CROSS", "ROTATIONAL_AXIS"],
            }
        payload.update(
            {
                "asset_id": asset_id,
                "asset_sha256": asset["sha256"],
                "scale": scale,
                "coordinate_space": "MM" if scale is not None else "SOURCE_UNITS",
                "calibration_status": "CONFIRMED"
                if scale is not None
                else "UNCONFIRMED",
                "proposal_status": proposal["status"],
                "confidence": proposal.get("confidence"),
                "unknown_regions": proposal.get("unknown_regions", []),
            }
        )
        if proposal.get("question"):
            payload["question"] = proposal["question"]
        saved = _save_cleaning_workflow(
            store,
            project_id,
            expected_revision,
            "SYMMETRY_REPAIR",
            payload,
            proposal["status"],
        )
        return {
            **proposal,
            "kind": mode,
            "project_id": project_id,
            "asset_id": asset_id,
            **saved,
            "workflow_id": saved["workflow_id"],
            "revision": saved["revision"],
            "scale_mm_per_source_unit": scale,
            "coordinate_space": payload["coordinate_space"],
            "calibration_status": payload["calibration_status"],
            "candidate_created": False,
            "question": proposal.get("question"),
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return _cleaning_integrity_error(exc, project_id)
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": str(exc),
            "project_id": project_id,
            "candidate_created": False,
        }


def _scan_cleaning_status_impl(
    store: Store, project_id: str, workflow_id: str
) -> dict[str, Any]:
    with store.connect() as c:
        project = c.execute(
            "SELECT revision FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if project is None:
            return {"status": "NOT_FOUND", "project_id": project_id}
        row = c.execute(
            "SELECT * FROM workflows WHERE id=? AND project_id=?",
            (workflow_id, project_id),
        ).fetchone()
        if row is None:
            return {"status": "NOT_FOUND", "project_id": project_id}
        payload = json.loads(row["payload"])
        artifacts = []
        if payload.get("candidate_id"):
            artifacts = [
                dict(item)
                for item in c.execute(
                    "SELECT id,kind,relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=?",
                    (project_id, payload["candidate_id"]),
                )
            ]
    return {
        "status": row["status"],
        "workflow_id": workflow_id,
        "project_id": project_id,
        "revision": int(project["revision"]),
        "proposal": payload,
        "artifacts": artifacts,
    }


def _symmetry_calibration_changed(payload: dict[str, Any], scale: float | None) -> bool:
    # Plane points, axis origins and exclusions are stored in the coordinate
    # space of the reviewed proposal. A new calibration changes that space.
    if "scale" not in payload:
        return True
    reviewed = payload["scale"]
    if reviewed is None or scale is None:
        return reviewed is not None or scale is not None
    return not math.isclose(reviewed, scale, rel_tol=1e-12, abs_tol=0.0)


def _symmetry_calibration_review(
    workflow_id: str, project_id: str, revision: int
) -> dict[str, Any]:
    return {
        "status": "NEEDS_REVIEW",
        "reason": "CALIBRATION_CHANGED",
        "workflow_id": workflow_id,
        "project_id": project_id,
        "revision": revision,
        "candidate_created": False,
        "question": "Měřítko se změnilo. Vytvořte nový návrh a znovu zkontrolujte osu nebo rovinu i chráněné oblasti.",
    }


def _cached_manual_fixture_resume(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    """Reuse an unchanged manual mesh review after cheap source checks."""
    if payload.get("kind") not in ("MANUAL_FIXTURE_CUT", "MANUAL_FIXTURE_REGION"):
        return None
    if (
        not payload.get("proposal_sha256")
        or payload.get("proposal_revision") != expected_revision
        or cleaning_proposal_sha256(payload) != payload.get("proposal_sha256")
    ):
        return None
    review = payload.get("mesh_review")
    if not isinstance(review, dict) or review.get("status") != payload.get(
        "proposal_status"
    ):
        return None
    asset_id = payload.get("asset_id")
    if not isinstance(asset_id, str):
        return None
    try:
        with store.connect() as c:
            asset = store.row(c, "assets", asset_id, project_id)
            calibration = c.execute(
                "SELECT scale FROM calibrations WHERE project_id=? AND asset_id=?",
                (project_id, asset_id),
            ).fetchone()
            store.read_checked(project_id, asset["relative_path"], asset["sha256"])
    except (Corrupt, KeyError, OSError, ValueError) as exc:
        result = _cleaning_integrity_error(exc, project_id)
        result.update(workflow_id=workflow_id, asset_id=asset_id)
        return result
    if asset["sha256"] != payload.get("asset_sha256"):
        return {
            "status": "STALE_SOURCE",
            "workflow_id": workflow_id,
            "asset_id": asset_id,
            "candidate_created": False,
        }
    if calibration is None:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "CALIBRATION_REQUIRED",
            "workflow_id": workflow_id,
            "asset_id": asset_id,
            "candidate_created": False,
        }
    scale = float(calibration["scale"])
    if _symmetry_calibration_changed(payload, scale):
        return _symmetry_calibration_review(workflow_id, project_id, expected_revision)
    if _derived_asset_evidence(store, project_id, asset_id) != payload.get(
        "source_provenance"
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "SOURCE_PROVENANCE_CHANGED",
            "workflow_id": workflow_id,
            "asset_id": asset_id,
            "candidate_created": False,
        }
    return {
        **review,
        "mesh_review": review,
        "kind": payload["kind"],
        "workflow_id": workflow_id,
        "project_id": project_id,
        "asset_id": asset_id,
        "revision": expected_revision,
        "proposal_revision": payload["proposal_revision"],
        "proposal_sha256": payload["proposal_sha256"],
        "scale_mm_per_source_unit": scale,
        "coordinate_space": payload.get("coordinate_space", "MM"),
        "calibration_status": payload.get("calibration_status", "CONFIRMED"),
        "candidate_created": False,
        "question": payload.get("question"),
        "clarification_answer": payload.get("clarification_answer"),
    }


def _scan_cleaning_resume_impl(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    plane_point: list[float] | None = None,
    plane_normal: list[float] | None = None,
    axis_origin: list[float] | None = None,
    axis_direction: list[float] | None = None,
    excluded_regions: list[dict[str, Any]] | None = None,
    cross_origin: list[float] | None = None,
    normal_u: list[float] | None = None,
    normal_v: list[float] | None = None,
    clarification_answer: str | None = None,
    remove_strokes: list[dict[str, Any]] | None = None,
    keep_strokes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        row = c.execute(
            "SELECT * FROM workflows WHERE id=? AND project_id=?",
            (workflow_id, project_id),
        ).fetchone()
        if row is None:
            return {"status": "NOT_FOUND", "workflow_id": workflow_id}
        payload = json.loads(row["payload"])
        if row["status"] not in (
            "REVIEW_REQUIRED",
            "NEEDS_CLARIFICATION",
            "NEEDS_REVIEW",
        ):
            return {
                "status": row["status"],
                "kind": payload.get("kind"),
                "workflow_id": workflow_id,
                "asset_id": payload.get("asset_id"),
                "revision": expected_revision,
            }
    if clarification_answer is not None:
        if (
            not isinstance(clarification_answer, str)
            or not clarification_answer.strip()
        ):
            return {
                "status": "INVALID_ANSWER",
                "workflow_id": workflow_id,
                "candidate_created": False,
            }
        clarification_answer = clarification_answer.strip()
        if len(clarification_answer) > 2000:
            return {
                "status": "INVALID_ANSWER",
                "reason": "ANSWER_TOO_LONG",
                "workflow_id": workflow_id,
                "candidate_created": False,
            }
        payload["clarification_answer"] = clarification_answer
    if plane_point is not None:
        payload["plane_point"] = plane_point
    if plane_normal is not None:
        payload["plane_normal"] = plane_normal
    if axis_origin is not None:
        payload["axis_origin"] = axis_origin
    if axis_direction is not None:
        payload["axis_direction"] = axis_direction
    if excluded_regions is not None:
        payload["excluded_regions"] = excluded_regions
    if all(
        value is None
        for value in (
            plane_point,
            plane_normal,
            axis_origin,
            axis_direction,
            excluded_regions,
            cross_origin,
            normal_u,
            normal_v,
            clarification_answer,
            remove_strokes,
            keep_strokes,
        )
    ):
        cached = _cached_manual_fixture_resume(
            store,
            project_id,
            workflow_id,
            expected_revision,
            payload,
        )
        if cached is not None:
            return cached
    try:
        if payload["kind"] not in ("MANUAL_FIXTURE_CUT", "MANUAL_FIXTURE_REGION"):
            source_ids = (
                [payload.get("part_asset_id"), payload.get("fixture_asset_id")]
                if payload["kind"] == "FIXTURE_REMOVAL"
                else [payload.get("asset_id")]
            )
            for source_id in filter(None, source_ids):
                blocked = _derived_coverage_block(
                    _derived_asset_evidence(store, project_id, source_id)
                )
                if blocked:
                    return {
                        **blocked,
                        "workflow_id": workflow_id,
                        "asset_id": source_id,
                    }
        if payload["kind"] == "MANUAL_FIXTURE_CUT":
            asset, scale, _ = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "workflow_id": workflow_id}
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            if _derived_asset_evidence(store, project_id, asset["id"]) != payload.get(
                "source_provenance"
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "SOURCE_PROVENANCE_CHANGED",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
            review = _manual_fixture_mesh_review(
                store, project_id, asset, scale, payload
            )
            payload.update(
                proposal_status=review["status"],
                mesh_review=review,
                unknown_regions=review.get("unknown_regions", []),
            )
            proposal = {**review, "mesh_review": review}
        elif payload["kind"] == "MANUAL_FIXTURE_REGION":
            asset, scale, _ = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {
                    "status": "STALE_SOURCE",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            if _derived_asset_evidence(store, project_id, asset["id"]) != payload.get(
                "source_provenance"
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "SOURCE_PROVENANCE_CHANGED",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
            if remove_strokes is not None:
                payload["remove_strokes"] = remove_strokes
            if keep_strokes is not None:
                payload["keep_strokes"] = keep_strokes
            review = _manual_fixture_region_mesh_review(
                store, project_id, asset, scale, payload
            )
            payload.update(
                proposal_status=review["status"],
                mesh_review=review,
                unknown_regions=review.get("unknown_regions", []),
            )
            proposal = {**review, "mesh_review": review}
        elif payload["kind"] == "FIXTURE_REMOVAL":
            part, part_scale, part_points = _cleaning_asset(
                store, project_id, payload["part_asset_id"]
            )
            fixture, fixture_scale, fixture_points = _cleaning_asset(
                store, project_id, payload["fixture_asset_id"]
            )
            if (
                part["sha256"] != payload["part_sha256"]
                or fixture["sha256"] != payload["fixture_sha256"]
            ):
                return {"status": "STALE_SOURCE", "workflow_id": workflow_id}
            from scan2cad_recovery.scan_cleaning import propose_fixture_removal

            proposal = propose_fixture_removal(
                part_points,
                fixture_points,
                part_scale=part_scale,
                fixture_scale=fixture_scale,
                excluded_regions=payload.get("excluded_regions", []),
            )
            mesh_review = _fixture_mesh_review(
                store,
                project_id,
                part,
                fixture,
                part_scale,
                fixture_scale,
                proposal,
                payload.get("excluded_regions", []),
            )
            removed_points = proposal.get("removed_points", [])
            removed_indices = proposal.get("removed_indices", [])
            preview = [
                {"index": index, "point": removed_points[i]}
                for i, index in enumerate(removed_indices[:50])
            ]
            payload.update(
                {
                    "part_scale": part_scale,
                    "fixture_scale": fixture_scale,
                    "proposal_status": proposal["status"],
                    "confidence": proposal.get("confidence"),
                    "unknown_regions": proposal.get("unknown_regions", []),
                    "registration": proposal.get("registration"),
                    "removed_preview": preview,
                    "mesh_review": mesh_review,
                }
            )
            removed_count = len(removed_points)
            proposal["removed_indices"] = None
            proposal.update(
                {
                    "removed_points": None,
                    "removed_points_preview": preview,
                    "mesh_review": mesh_review,
                    "removed_preview": preview,
                    "removed_count": removed_count,
                }
            )
        elif payload["kind"] == "MIRROR_PLANE":
            asset, review_scale, raw = _cleaning_asset(
                store,
                project_id,
                payload["asset_id"],
                require_calibration=False,
            )
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "workflow_id": workflow_id}
            if _symmetry_calibration_changed(payload, review_scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            payload.update(
                {
                    "plane_point": plane_point or payload.get("plane_point"),
                    "plane_normal": plane_normal or payload.get("plane_normal"),
                }
            )
            payload["excluded_regions"] = (
                excluded_regions
                if excluded_regions is not None
                else payload.get("excluded_regions", [])
            )
            from scan2cad_recovery.scan_cleaning import propose_mirror_completion

            proposal = propose_mirror_completion(
                raw * (review_scale if review_scale is not None else 1.0),
                plane_point=payload.get("plane_point"),
                plane_normal=payload.get("plane_normal"),
                excluded_regions=payload["excluded_regions"],
            )
            added = proposal.get("added_points", [])
            proposal.update({"added_points": None, "added_count": len(added)})
            mesh_review = _mirror_mesh_review(
                store, project_id, asset, review_scale, proposal, payload["excluded_regions"]
            )
            if mesh_review is not None:
                proposal["mesh_review"] = mesh_review
                payload["mesh_review"] = mesh_review
            else:
                payload.pop("mesh_review", None)
            payload.update(
                {
                    "proposal_status": proposal["status"],
                    "confidence": proposal.get("confidence"),
                    "plane_point": proposal.get("plane", {}).get("point"),
                    "plane_normal": proposal.get("plane", {}).get("normal"),
                }
            )
        elif payload["kind"] == "MIRROR_CROSS":
            asset, review_scale, raw = _cleaning_asset(
                store, project_id, payload["asset_id"], require_calibration=False
            )
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "workflow_id": workflow_id}
            if _symmetry_calibration_changed(payload, review_scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            for key, value in (
                ("cross_origin", cross_origin),
                ("normal_u", normal_u),
                ("normal_v", normal_v),
            ):
                if value is not None:
                    payload[key] = value
            payload["excluded_regions"] = (
                excluded_regions
                if excluded_regions is not None
                else payload.get("excluded_regions", [])
            )
            from scan2cad_recovery.scan_cleaning import propose_mirror_cross

            proposal = propose_mirror_cross(
                raw * (review_scale if review_scale is not None else 1.0),
                cross_origin=payload["cross_origin"],
                normal_u=payload["normal_u"],
                normal_v=payload["normal_v"],
                excluded_regions=payload["excluded_regions"],
            )
            mesh_review = _cross_mesh_review(
                store, project_id, asset, review_scale, proposal, payload["excluded_regions"]
            )
            if mesh_review is not None:
                proposal["mesh_review"] = mesh_review
                payload["mesh_review"] = mesh_review
                proposal["unknown_regions"] = mesh_review.get(
                    "unknown_regions", proposal.get("unknown_regions", [])
                )
            else:
                payload.pop("mesh_review", None)
            cross = proposal["cross"]
            payload.update(
                {
                    "proposal_status": proposal["status"],
                    "confidence": proposal.get("confidence"),
                    "cross_origin": cross["origin"],
                    "normal_u": cross["normals"][0],
                    "normal_v": cross["normals"][1],
                    "unknown_regions": proposal.get("unknown_regions", []),
                }
            )
        else:
            asset, review_scale, raw = _cleaning_asset(
                store,
                project_id,
                payload["asset_id"],
                require_calibration=False,
            )
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "workflow_id": workflow_id}
            if _symmetry_calibration_changed(payload, review_scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            payload.update(
                {
                    "axis_origin": axis_origin or payload.get("axis_origin"),
                    "axis_direction": axis_direction or payload.get("axis_direction"),
                    "excluded_regions": excluded_regions
                    if excluded_regions is not None
                    else payload.get("excluded_regions", []),
                }
            )
            from scan2cad_recovery.scan_cleaning import propose_rotational_symmetry

            proposal = propose_rotational_symmetry(
                raw * (review_scale if review_scale is not None else 1.0),
                gizmo=payload.get("gizmo", "cross"),
                axis_origin=payload.get("axis_origin"),
                axis_direction=payload.get("axis_direction"),
                excluded_regions=payload["excluded_regions"],
                auto_adjust=False,
            )
            mesh_review = _cross_mesh_review(
                store, project_id, asset, review_scale, proposal, payload["excluded_regions"]
            )
            if mesh_review is not None:
                proposal["mesh_review"] = mesh_review
                payload["mesh_review"] = mesh_review
                proposal["unknown_regions"] = mesh_review.get(
                    "unknown_regions", proposal.get("unknown_regions", [])
                )
            else:
                payload.pop("mesh_review", None)
            payload.update(
                {
                    "proposal_status": proposal["status"],
                    "confidence": proposal.get("confidence"),
                    "axis_origin": proposal.get("axis", {}).get(
                        "origin", payload.get("axis_origin")
                    ),
                    "axis_direction": proposal.get("axis", {}).get(
                        "direction", payload.get("axis_direction")
                    ),
                    "unknown_regions": proposal.get("unknown_regions", []),
                }
            )
        if proposal.get("question"):
            payload["question"] = proposal["question"]
        else:
            payload.pop("question", None)
        payload["proposal_revision"] = expected_revision + 1
        payload["proposal_sha256"] = cleaning_proposal_sha256(payload)
        with store.transaction() as c:
            store.check(c, project_id, expected_revision)
            c.execute(
                "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=? AND project_id=?",
                (
                    payload["proposal_status"],
                    json.dumps(payload, sort_keys=True),
                    utc(),
                    workflow_id,
                    project_id,
                ),
            )
            revision = store.bump(c, project_id, expected_revision)
            store.event(
                c,
                project_id,
                "SCAN_CLEANING_RESUMED",
                {"workflow_id": workflow_id, "status": payload["proposal_status"]},
            )
        return {
            **proposal,
            "kind": payload["kind"],
            "workflow_id": workflow_id,
            "project_id": project_id,
            "asset_id": payload.get("asset_id"),
            "revision": revision,
            "proposal_revision": payload["proposal_revision"],
            "proposal_sha256": payload["proposal_sha256"],
            "scale_mm_per_source_unit": payload.get("scale", payload.get("part_scale")),
            "coordinate_space": payload.get(
                "coordinate_space",
                "MM" if payload["kind"] == "FIXTURE_REMOVAL" else "SOURCE_UNITS",
            ),
            "calibration_status": payload.get(
                "calibration_status",
                "CONFIRMED" if payload["kind"] == "FIXTURE_REMOVAL" else "UNCONFIRMED",
            ),
            "candidate_created": False,
            "question": proposal.get("question"),
            "clarification_answer": payload.get("clarification_answer"),
        }
    except Conflict:
        raise
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "workflow_id": workflow_id,
            "reason": str(exc),
        }


def _build_reviewed_fixture_mesh_candidate(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    payload: dict[str, Any],
    part: dict[str, Any],
    fixture: dict[str, Any],
    part_scale: float,
    fixture_scale: float,
    proposal: dict[str, Any],
    mesh_mask_sha256: str,
) -> dict[str, Any]:
    saved_review = payload.get("mesh_review") or {}
    if (
        not saved_review.get("mask_sha256")
        or mesh_mask_sha256 != saved_review["mask_sha256"]
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "MESH_REVIEW_MISMATCH",
            "candidate_created": False,
        }
    review = (
        _fixture_mesh_review(
            store,
            project_id,
            part,
            fixture,
            part_scale,
            fixture_scale,
            proposal,
            payload.get("excluded_regions", []),
            include_geometry=True,
        )
        or {}
    )
    if review.get("mask_sha256") != mesh_mask_sha256 or "_derived_mesh" not in review:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "MESH_REVIEW_CHANGED",
            "candidate_created": False,
        }
    derived = review["_derived_mesh"]
    return _build_reviewed_mesh_candidate(
        store,
        project_id,
        workflow_id,
        expected_revision,
        payload,
        proposal,
        mesh_mask_sha256,
        derived,
        "FIXTURE_REMOVAL",
        [
            {"asset_id": part["id"], "sha256": part["sha256"]},
            {"asset_id": fixture["id"], "sha256": fixture["sha256"]},
        ],
        {"removed_face_count": len(derived["removed_face_indices"])},
    )


def _build_reviewed_mesh_candidate(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    payload: dict[str, Any],
    proposal: dict[str, Any],
    mesh_mask_sha256: str,
    derived: dict[str, Any],
    operation: str,
    source_assets: list[dict[str, Any]],
    operation_details: dict[str, Any],
) -> dict[str, Any]:
    import trimesh
    from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan
    from scan2cad_recovery.gpu_scheduler import GPUScheduler

    if derived["nonmanifold_edge_count"]:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "NONMANIFOLD_MESH",
            "question": "Síť má nejednoznačné spoje. Můžete dodat opravený sken těchto míst?",
            "candidate_created": False,
        }
    ordinary_face_limit = 25_000
    if len(derived["faces"]) > ordinary_face_limit and not derived.get(
        "remaining_geometry_preserved"
    ):
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "MESH_TOO_COMPLEX",
            "question": "Tento export zatím zvládne nejvýše 25 000 ploch. Můžete dodat jednodušší síť se zachovanými detaily?",
            "candidate_created": False,
        }
    if len(derived["faces"]) > 2_000_000:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "MESH_TOO_COMPLEX",
            "question": "Tento export zvládne nejvýše 2 000 000 ploch. Můžete dodat jednodušší síť se zachovanými detaily?",
            "candidate_created": False,
        }
    candidate_id = ident("cad")
    with tempfile.TemporaryDirectory(prefix="scan2cad-mesh-candidate-") as tmp:
        source = Path(tmp) / "reviewed.stl"
        reviewed_mesh = trimesh.Trimesh(
            vertices=derived["vertices"], faces=derived["faces"], process=False
        )
        reviewed_mesh.export(source)
        reloaded = trimesh.load(source, file_type="stl", force="mesh", process=True)
        if not isinstance(reloaded, trimesh.Trimesh):
            return {
                "status": "NEEDS_REVIEW",
                "reason": "MESH_EXPORT_CHANGED_TOPOLOGY",
                "candidate_created": False,
            }
        if (
            len(reloaded.faces) != len(reviewed_mesh.faces)
            or reloaded.euler_number != reviewed_mesh.euler_number
        ):
            return {
                "status": "NEEDS_REVIEW",
                "reason": "MESH_EXPORT_CHANGED_TOPOLOGY",
                "candidate_created": False,
            }
        reloaded_edges = np.bincount(reloaded.edges_unique_inverse)
        if (
            int(np.count_nonzero(reloaded_edges == 1)) != derived["boundary_edge_count"]
            or int(np.count_nonzero(reloaded_edges > 2))
            != derived["nonmanifold_edge_count"]
        ):
            return {
                "status": "NEEDS_REVIEW",
                "reason": "MESH_EXPORT_CHANGED_TOPOLOGY",
                "candidate_created": False,
            }
        displacement = float(
            np.max(np.abs(reloaded.triangles - reviewed_mesh.triangles))
        )
        diagonal = float(np.linalg.norm(np.ptp(reviewed_mesh.vertices, axis=0)))
        if not math.isfinite(displacement) or displacement > max(1e-8, diagonal * 1e-7):
            return {
                "status": "NEEDS_REVIEW",
                "reason": "MESH_EXPORT_CHANGED_GEOMETRY",
                "candidate_created": False,
            }
        stage = Path(tmp) / "out"
        face_count = len(reloaded.faces)
        max_faces_reconstruct = max(ordinary_face_limit, min(face_count, 320_000))
        # Ordinary reviewed meshes fall below the reconstruction GPU thresholds.
        admission = (
            GPUScheduler.cpu_scope()
            if face_count <= ordinary_face_limit
            else GPUScheduler.lease_vram(required_vram_mb=2048)
        )
        with admission:
            result = reconstruct_arbitrary_scan(
                source,
                stage,
                scale_mm=1.0,
                sewing_tolerance=1e-6,
                max_faces=max_faces_reconstruct,
                planar_patch_tolerance_mm=0.0
                if derived.get("remaining_geometry_preserved")
                else None,
            )
        if result.get("status") != "SUCCESS" or result.get("candidate_kind") not in (
            "SOLID",
            "OPEN_SURFACE",
        ):
            return {"status": "CANDIDATE_INVALID", "candidate_created": False}
        names = (
            "model.step",
            "model.stl",
            "model.cad.json",
            "model.py",
            "validation.json",
        )
        blobs = {
            name: (stage / name).read_bytes()
            for name in names
            if (stage / name).is_file()
        }
        if not set(names).issubset(blobs):
            return {"status": "BUILD_INCOMPLETE", "candidate_created": False}
        validation_document = json.loads(blobs["validation.json"])
        if result["candidate_kind"] == "OPEN_SURFACE":
            validation_document["status"] = "OPEN_SURFACE"
        validation_document["certified"] = False
        blobs["validation.json"] = (
            json.dumps(validation_document, indent=2, sort_keys=True) + "\n"
        ).encode()
        cad_family = json.loads(blobs["model.cad.json"]).get(
            "family", "GENERAL_ARBITRARY_BREP"
        )
        lineage = {
            "candidate_id": candidate_id,
            "schema_version": 1,
            "engine": {
                "FIXTURE_REMOVAL": "REVIEWED_FIXTURE_MESH",
                "MANUAL_FIXTURE_CUT": "REVIEWED_MANUAL_CUT",
                "MIRROR_CROSS": "REVIEWED_CROSS_MESH",
                "ROTATIONAL_AXIS": "REVIEWED_ROTATIONAL_MESH",
            }.get(operation, "REVIEWED_MIRROR_MESH"),
            "family": cad_family,
            "status": "USER_CONFIRMED",
            "repair_workflow_id": workflow_id,
            "source_assets": source_assets,
            "mesh_mask_sha256": mesh_mask_sha256,
            "excluded_regions": payload.get("excluded_regions", []),
            **operation_details,
            "new_boundary_edge_count": derived["new_boundary_edge_count"],
            "simplification_deviation": derived.get("simplification_deviation"),
            "stl_coordinate_rounding_max_mm": displacement,
            "unknown_regions": proposal.get("unknown_regions", []),
            "user_confirmed": True,
            "deviation_note": "No calibrated deviation or certification.",
        }
        if payload.get("source_provenance"):
            lineage["upstream_provenance"] = payload["source_provenance"]
        blobs["lineage.json"] = (
            json.dumps(lineage, sort_keys=True, indent=2) + "\n"
        ).encode()
        written, artifacts = [], {}
        try:
            with store.transaction() as c:
                store.check(c, project_id, expected_revision)
                row = c.execute(
                    "SELECT status,payload FROM workflows WHERE id=? AND project_id=?",
                    (workflow_id, project_id),
                ).fetchone()
                current = json.loads(row["payload"]) if row else {}
                if (
                    not row
                    or row["status"] != "REVIEW_REQUIRED"
                    or current.get("candidate_id")
                    or (current.get("mesh_review") or {}).get("mask_sha256")
                    != mesh_mask_sha256
                ):
                    raise ValueError("MESH_REVIEW_CHANGED")
                for name, data in blobs.items():
                    relative = f"cad/{candidate_id}/{name}"
                    digest = store.publish(project_id, relative, data)
                    written.append(relative)
                    artifact_id = ident("artifact")
                    c.execute(
                        "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                        (
                            artifact_id,
                            project_id,
                            candidate_id,
                            name,
                            relative,
                            digest,
                            utc(),
                        ),
                    )
                    artifacts[name] = {
                        "id": artifact_id,
                        "path": str(store.path(project_id, relative)),
                        "sha256": digest,
                    }
                revision = store.bump(c, project_id, expected_revision)
                current.update(
                    {
                        "candidate_id": candidate_id,
                        "candidate_revision": revision,
                        "artifacts": artifacts,
                    }
                )
                c.execute(
                    "UPDATE workflows SET status=?,current_step=?,payload=?,updated_at=? WHERE id=? AND project_id=?",
                    (
                        "REVIEW_REQUIRED",
                        "candidate_review",
                        json.dumps(current, sort_keys=True),
                        utc(),
                        workflow_id,
                        project_id,
                    ),
                )
                store.event(
                    c,
                    project_id,
                    "SCAN_CLEANING_CANDIDATE_BUILT",
                    {
                        "workflow_id": workflow_id,
                        "candidate_id": candidate_id,
                        "operation": operation,
                    },
                )
        except BaseException:
            for relative in written:
                store.path(project_id, relative).unlink(missing_ok=True)
            raise
    validation = validate_candidate_geometry(store, project_id, candidate_id)
    usable = validation.get("status") in ("VALID", "OPEN_SURFACE")
    return {
        "status": "REVIEW_REQUIRED" if usable else "CANDIDATE_INVALID",
        "project_id": project_id,
        "workflow_id": workflow_id,
        "candidate_id": candidate_id,
        "revision": revision,
        "candidate_created": True,
        "validation": validation,
        "artifacts": artifacts if usable else {},
        "unknown_regions": proposal.get("unknown_regions", []),
        "simplification_deviation": derived.get("simplification_deviation"),
        "deviation_status": "NOT_COMPUTED",
        "step_path": artifacts["model.step"]["path"] if usable else None,
        "message": "Otevřený povrch zůstává neznámý."
        if validation.get("status") == "OPEN_SURFACE"
        else "Model vyžaduje kontrolu; nejedná se o certifikované měření.",
    }


def _confirm_statistical_outlier_cleaning(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    payload: dict[str, Any],
    retained_indices: list[int] | None = None,
) -> dict[str, Any]:
    from scan2cad_recovery.importers import write_binary_ply
    from scan2cad_recovery.scan_cleaning import (
        protected_point_mask,
        propose_statistical_outlier_removal,
    )

    asset, scale, raw = _cleaning_asset(
        store, project_id, payload["asset_id"], require_calibration=False
    )
    if asset["sha256"] != payload.get("asset_sha256"):
        return {
            "status": "STALE_SOURCE",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    if _derived_asset_evidence(store, project_id, asset["id"]) != payload.get(
        "source_provenance"
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "SOURCE_PROVENANCE_CHANGED",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    if scale != payload.get("scale"):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "CALIBRATION_CHANGED",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }

    protected_indices = payload.get("protected_indices", [])
    if (
        not isinstance(protected_indices, list)
        or len(protected_indices) > 50_000
        or any(
            isinstance(index, bool)
            or not isinstance(index, int)
            or index < 0
            or index >= len(raw)
            for index in protected_indices
        )
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "PROTECTED_INDICES_CHANGED",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    protected = np.zeros(len(raw), dtype=bool)
    if protected_indices:
        protected[np.asarray(protected_indices, dtype=np.int64)] = True
    factor = float(scale) if scale is not None else 1.0
    try:
        protected |= protected_point_mask(
            raw * factor, payload.get("protected_regions", [])
        )
    except ValueError:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "PROTECTED_REGIONS_CHANGED",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    proposal = propose_statistical_outlier_removal(
        raw * factor,
        nb_neighbors=payload["nb_neighbors"],
        std_ratio=payload["std_ratio"],
        protected_mask=protected,
    )
    proposed_removed = np.asarray(proposal.get("removed_indices", []), dtype=np.int64)
    proposed_mask = np.zeros(len(raw), dtype=bool)
    proposed_mask[proposed_removed] = True
    mask_digest = hashlib.sha256(np.packbits(proposed_mask).tobytes()).hexdigest()
    if (
        proposal.get("status") != "REVIEW_REQUIRED"
        or not len(proposed_removed)
        or mask_digest != payload.get("removal_mask_sha256")
        or len(proposed_removed) != payload.get("removed_count")
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "PROPOSAL_CHANGED",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    retained_indices = retained_indices or []
    previewed = {
        item["index"]
        for item in payload.get("removed_preview", [])
        if isinstance(item, dict) and isinstance(item.get("index"), int)
    }
    if (
        not isinstance(retained_indices, list)
        or any(
            isinstance(index, bool) or not isinstance(index, int)
            for index in retained_indices
        )
        or not set(retained_indices).issubset(previewed)
    ):
        return {
            "status": "INVALID_MASK_EDIT",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    removed = proposed_removed[
        ~np.isin(proposed_removed, np.asarray(retained_indices, dtype=np.int64))
    ]
    if not len(removed):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "EMPTY_REMOVAL_MASK",
            "workflow_id": workflow_id,
            "candidate_created": False,
        }
    keep = np.ones(len(raw), dtype=bool)
    keep[removed] = False
    applied_mask = np.zeros(len(raw), dtype=bool)
    applied_mask[removed] = True
    applied_mask_digest = hashlib.sha256(
        np.packbits(applied_mask).tobytes()
    ).hexdigest()

    with store.connect() as c:
        source_row = store.row(c, "assets", asset["id"], project_id)
        calibration = c.execute(
            "SELECT scale,reference_id,evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, asset["id"]),
        ).fetchone()
    derived_id = ident("asset")
    relative_path = f"raw/{derived_id}.ply"
    published = False
    try:
        with tempfile.TemporaryDirectory(prefix="scan2cad-cleaned-source-") as temp_dir:
            staged = Path(temp_dir) / "cleaned.ply"
            write_binary_ply(
                staged,
                raw[keep],
                [
                    f"derived cleaning workflow {workflow_id}",
                    f"source asset {asset['id']} sha256 {asset['sha256']}",
                    f"removed points {len(removed)}",
                ],
            )
            data = staged.read_bytes()
        source_calibration = None
        if calibration is not None:
            try:
                source_calibration = (
                    json.loads(calibration["evidence_json"])
                    if calibration["evidence_json"]
                    else None
                )
            except (TypeError, ValueError):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "CALIBRATION_EVIDENCE_INVALID",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
        lineage = {
            "method": "DERIVED_CLEANING",
            "operation": "STATISTICAL_OUTLIER_REMOVAL",
            "workflow_id": workflow_id,
            "source_asset_id": asset["id"],
            "source_sha256": asset["sha256"],
            "proposal_sha256": payload["proposal_sha256"],
            "removal_mask_sha256": mask_digest,
            "applied_mask_sha256": applied_mask_digest,
            "retained_indices": retained_indices,
            "removed_count": int(len(removed)),
            "physical_measurement": False,
        }
        if calibration is not None:
            lineage["source_calibration_evidence"] = source_calibration
        with store.transaction() as c:
            store.check(c, project_id, expected_revision)
            current = c.execute(
                "SELECT status,payload FROM workflows WHERE id=? AND project_id=?",
                (workflow_id, project_id),
            ).fetchone()
            if current is None or current["status"] != "REVIEW_REQUIRED":
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "WORKFLOW_CHANGED",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
            current_payload = json.loads(current["payload"])
            if current_payload.get("proposal_sha256") != payload.get("proposal_sha256"):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "PROPOSAL_CHANGED",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
            digest = store.publish(project_id, relative_path, data)
            published = True
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    derived_id,
                    project_id,
                    "ply",
                    relative_path,
                    digest,
                    f"{source_row['original_name']} (cleaned)",
                    utc(),
                ),
            )
            if calibration is not None:
                derived_calibration = json.dumps(
                    lineage, sort_keys=True, allow_nan=False
                )
                c.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) "
                    "VALUES(?,?,?,?,?,?)",
                    (
                        derived_id,
                        project_id,
                        calibration["scale"],
                        calibration["reference_id"],
                        utc(),
                        derived_calibration,
                    ),
                )
            revision = store.bump(c, project_id, expected_revision)
            payload.update(
                {
                    "derived_asset_id": derived_id,
                    "derived_sha256": digest,
                    "confirmation_revision": revision,
                    "removed_count": int(len(removed)),
                }
            )
            c.execute(
                "UPDATE workflows SET status='CONFIRMED',current_step='complete',payload=?,updated_at=? "
                "WHERE id=? AND project_id=?",
                (json.dumps(payload, sort_keys=True), utc(), workflow_id, project_id),
            )
            store.event(
                c,
                project_id,
                "SCAN_CLEANING_SOURCE_CREATED",
                {
                    "workflow_id": workflow_id,
                    "asset_id": derived_id,
                    "source_asset_id": asset["id"],
                    "source_sha256": asset["sha256"],
                    "derived_sha256": digest,
                    "removed_count": int(len(removed)),
                    "removal_mask_sha256": mask_digest,
                    "applied_mask_sha256": applied_mask_digest,
                    "retained_indices": retained_indices,
                },
            )
    except BaseException:
        if published:
            store.path(project_id, relative_path).unlink(missing_ok=True)
        raise
    return {
        "status": "DERIVED_SOURCE_CREATED",
        "project_id": project_id,
        "workflow_id": workflow_id,
        "source_asset_id": asset["id"],
        "derived_asset_id": derived_id,
        "relative_path": relative_path,
        "sha256": digest,
        "removed_count": int(len(removed)),
        "revision": revision,
        "candidate_created": False,
    }


def _scan_cleaning_confirm_impl(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    confirmed: bool,
    retained_indices: list[int] | None = None,
    axis_origin: list[float] | None = None,
    axis_direction: list[float] | None = None,
    mesh_mask_sha256: str | None = None,
    proposal_sha256: str | None = None,
) -> dict[str, Any]:
    if not confirmed:
        return {
            "status": "NEEDS_CONFIRMATION",
            "workflow_id": workflow_id,
            "project_id": project_id,
            "candidate_created": False,
        }
    with store.connect() as c:
        project = store.check(c, project_id, expected_revision)
        row = c.execute(
            "SELECT * FROM workflows WHERE id=? AND project_id=?",
            (workflow_id, project_id),
        ).fetchone()
        if row is None:
            return {"status": "NOT_FOUND", "workflow_id": workflow_id}
        payload = json.loads(row["payload"])
        confirmation_error = validate_cleaning_confirmation(
            payload,
            proposal_sha256,
            expected_revision,
        )
        if confirmation_error:
            return {**confirmation_error, "workflow_id": workflow_id}
        if row["status"] != "REVIEW_REQUIRED":
            return {
                "status": row["status"],
                "workflow_id": workflow_id,
                "question": "Nejprve vyřešte zobrazenou nejistotu.",
                "candidate_created": False,
            }
        if payload.get("kind") == "STATISTICAL_OUTLIER_REMOVAL":
            return _confirm_statistical_outlier_cleaning(
                store,
                project_id,
                workflow_id,
                expected_revision,
                payload,
                retained_indices or [],
            )
    try:
        from scan2cad_recovery.importers import write_binary_ply
        from scan2cad_recovery.scan_cleaning import (
            apply_fixture_removal,
            apply_mirror_completion,
            apply_rotational_completion,
            propose_fixture_removal,
            propose_mirror_completion,
            propose_rotational_symmetry,
        )

        if payload["kind"] not in ("MANUAL_FIXTURE_CUT", "MANUAL_FIXTURE_REGION"):
            source_ids = (
                [payload.get("part_asset_id"), payload.get("fixture_asset_id")]
                if payload["kind"] == "FIXTURE_REMOVAL"
                else [payload.get("asset_id")]
            )
            for source_id in filter(None, source_ids):
                blocked = _derived_coverage_block(
                    _derived_asset_evidence(store, project_id, source_id)
                )
                if blocked:
                    return {
                        **blocked,
                        "workflow_id": workflow_id,
                        "asset_id": source_id,
                    }
        if payload["kind"] == "MANUAL_FIXTURE_CUT":
            asset, scale, _ = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "candidate_created": False}
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            if _derived_asset_evidence(store, project_id, asset["id"]) != payload.get(
                "source_provenance"
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "SOURCE_PROVENANCE_CHANGED",
                    "candidate_created": False,
                }
            saved = payload.get("mesh_review") or {}
            if (
                retained_indices
                or not mesh_mask_sha256
                or mesh_mask_sha256 != saved.get("mask_sha256")
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "MESH_REVIEW_MISMATCH",
                    "candidate_created": False,
                }
            review = _manual_fixture_mesh_review(
                store, project_id, asset, scale, payload, include_geometry=True
            )
            if (
                review.get("mask_sha256") != mesh_mask_sha256
                or "_derived_mesh" not in review
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "MESH_REVIEW_CHANGED",
                    "candidate_created": False,
                }
            derived = review.pop("_derived_mesh")
            return _build_reviewed_mesh_candidate(
                store,
                project_id,
                workflow_id,
                expected_revision,
                payload,
                review,
                mesh_mask_sha256,
                derived,
                "MANUAL_FIXTURE_CUT",
                [{"asset_id": asset["id"], "sha256": asset["sha256"]}],
                {
                    "removed_face_count": review["removed_face_count"],
                    "plane_point": payload["plane_point"],
                    "plane_normal": payload["plane_normal"],
                    "removed_side": payload["removed_side"],
                    "margin": payload["margin"],
                },
            )
        elif payload["kind"] == "MANUAL_FIXTURE_REGION":
            asset, scale, _ = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "candidate_created": False}
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            if _derived_asset_evidence(store, project_id, asset["id"]) != payload.get(
                "source_provenance"
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "SOURCE_PROVENANCE_CHANGED",
                    "candidate_created": False,
                }
            saved = payload.get("mesh_review") or {}
            if (
                retained_indices
                or not mesh_mask_sha256
                or mesh_mask_sha256 != saved.get("mask_sha256")
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "MESH_REVIEW_MISMATCH",
                    "candidate_created": False,
                }
            review = _manual_fixture_region_mesh_review(
                store, project_id, asset, scale, payload, include_geometry=True
            )
            if (
                review.get("mask_sha256") != mesh_mask_sha256
                or "_derived_mesh" not in review
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "MESH_REVIEW_CHANGED",
                    "candidate_created": False,
                }
            derived = review.pop("_derived_mesh")
            return _build_reviewed_mesh_candidate(
                store,
                project_id,
                workflow_id,
                expected_revision,
                payload,
                review,
                mesh_mask_sha256,
                derived,
                "MANUAL_FIXTURE_REGION",
                [{"asset_id": asset["id"], "sha256": asset["sha256"]}],
                {
                    "removed_face_count": review["removed_face_count"],
                    "remove_strokes": payload["remove_strokes"],
                    "keep_strokes": payload["keep_strokes"],
                },
            )
        elif payload["kind"] == "FIXTURE_REMOVAL":
            part, part_scale, raw = _cleaning_asset(
                store, project_id, payload["part_asset_id"]
            )
            fixture, fixture_scale, fixture_raw = _cleaning_asset(
                store, project_id, payload["fixture_asset_id"]
            )
            if (
                part["sha256"] != payload["part_sha256"]
                or fixture["sha256"] != payload["fixture_sha256"]
            ):
                return {"status": "STALE_SOURCE", "candidate_created": False}
            if not (
                math.isclose(part_scale, payload["part_scale"], rel_tol=1e-12)
                and math.isclose(fixture_scale, payload["fixture_scale"], rel_tol=1e-12)
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "CALIBRATION_CHANGED",
                    "candidate_created": False,
                }
            proposal = propose_fixture_removal(
                raw,
                fixture_raw,
                part_scale=part_scale,
                fixture_scale=fixture_scale,
                excluded_regions=payload.get("excluded_regions", []),
            )
            if proposal["status"] != "REVIEW_REQUIRED":
                return {
                    "status": proposal["status"],
                    "reason": proposal.get("reason"),
                    "candidate_created": False,
                }
            if mesh_mask_sha256 is not None:
                if retained_indices:
                    return {
                        "status": "NEEDS_REVIEW",
                        "reason": "POINT_AND_FACE_MASK_CONFLICT",
                        "candidate_created": False,
                    }
                return _build_reviewed_fixture_mesh_candidate(
                    store,
                    project_id,
                    workflow_id,
                    expected_revision,
                    payload,
                    part,
                    fixture,
                    part_scale,
                    fixture_scale,
                    proposal,
                    mesh_mask_sha256,
                )
            retained = set(retained_indices or ())
            previewed = {item["index"] for item in payload.get("removed_preview", [])}
            if not retained.issubset(previewed):
                return {"status": "INVALID_MASK_EDIT", "candidate_created": False}
            selected = [
                index for index in proposal["removed_indices"] if index not in retained
            ]
            if not selected:
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "EMPTY_REMOVAL_MASK",
                    "candidate_created": False,
                }
            derived, removed = apply_fixture_removal(raw, proposal, selected)
            derived *= part_scale
            operation = "FIXTURE_REMOVAL"
            sources = [
                {"asset_id": part["id"], "sha256": part["sha256"]},
                {"asset_id": fixture["id"], "sha256": fixture["sha256"]},
            ]
            operation_details = {
                "removed_points": len(removed),
                "excluded_regions": payload.get("excluded_regions", []),
                "unknown_regions": proposal.get("unknown_regions", []),
                "registration": proposal.get("registration"),
            }
        elif payload["kind"] == "MIRROR_PLANE":
            asset, scale, raw = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "candidate_created": False}
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            source = raw * scale
            proposal = propose_mirror_completion(
                source,
                plane_point=payload.get("plane_point"),
                plane_normal=payload.get("plane_normal"),
                excluded_regions=payload.get("excluded_regions", []),
            )
            if proposal["status"] != "REVIEW_REQUIRED":
                return {
                    "status": proposal["status"],
                    "question": proposal.get("question"),
                    "candidate_created": False,
                }
            if mesh_mask_sha256 is not None:
                saved = payload.get("mesh_review") or {}
                if (
                    not saved.get("mask_sha256")
                    or mesh_mask_sha256 != saved["mask_sha256"]
                ):
                    return {
                        "status": "NEEDS_REVIEW",
                        "reason": "MESH_REVIEW_MISMATCH",
                        "candidate_created": False,
                    }
                review = (
                    _mirror_mesh_review(
                        store,
                        project_id,
                        asset,
                        scale,
                        proposal,
                        payload.get("excluded_regions", []),
                        include_geometry=True,
                    )
                    or {}
                )
                if (
                    review.get("mask_sha256") != mesh_mask_sha256
                    or "_derived_mesh" not in review
                ):
                    return {
                        "status": "NEEDS_REVIEW",
                        "reason": "MESH_REVIEW_CHANGED",
                        "candidate_created": False,
                    }
                return _build_reviewed_mesh_candidate(
                    store,
                    project_id,
                    workflow_id,
                    expected_revision,
                    payload,
                    proposal,
                    mesh_mask_sha256,
                    review["_derived_mesh"],
                    "MIRROR_PLANE",
                    [{"asset_id": asset["id"], "sha256": asset["sha256"]}],
                    {
                        "added_face_count": review["added_face_count"],
                        "plane": proposal["plane"],
                        "symmetry_support_ratio": review["support_ratio"],
                        "original_symmetry_support_ratio": review[
                            "original_support_ratio"
                        ],
                        "support_search_complete": False,
                    },
                )
            derived = apply_mirror_completion(source, proposal, confirmed=True)
            operation = "MIRROR_PLANE"
            sources = [{"asset_id": asset["id"], "sha256": asset["sha256"]}]
            operation_details = {
                "plane": proposal["plane"],
                "excluded_regions": payload.get("excluded_regions", []),
                "added_points": len(derived) - len(source),
            }
        elif payload["kind"] == "MIRROR_CROSS":
            asset, scale, raw = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "candidate_created": False}
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            saved = payload.get("mesh_review") or {}
            if not saved.get("mask_sha256"):
                return {
                    "status": "NEEDS_CLARIFICATION",
                    "reason": "CROSS_MESH_REVIEW_REQUIRED",
                    "question": "Můžete dodat síťový sken s dostatečně zachycenými souměrnými částmi?",
                    "candidate_created": False,
                }
            if (
                retained_indices
                or not mesh_mask_sha256
                or mesh_mask_sha256 != saved.get("mask_sha256")
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "MESH_REVIEW_MISMATCH",
                    "candidate_created": False,
                }
            from scan2cad_recovery.scan_cleaning import propose_mirror_cross

            proposal = propose_mirror_cross(
                raw * scale,
                cross_origin=payload["cross_origin"],
                normal_u=payload["normal_u"],
                normal_v=payload["normal_v"],
                excluded_regions=payload.get("excluded_regions", []),
            )
            if proposal["status"] != "REVIEW_REQUIRED":
                return {
                    "status": proposal["status"],
                    "question": proposal.get("question"),
                    "candidate_created": False,
                }
            review = (
                _cross_mesh_review(
                    store,
                    project_id,
                    asset,
                    scale,
                    proposal,
                    payload.get("excluded_regions", []),
                    include_geometry=True,
                )
                or {}
            )
            if (
                review.get("mask_sha256") != mesh_mask_sha256
                or "_derived_mesh" not in review
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "MESH_REVIEW_CHANGED",
                    "candidate_created": False,
                }
            proposal["unknown_regions"] = review["unknown_regions"]
            return _build_reviewed_mesh_candidate(
                store,
                project_id,
                workflow_id,
                expected_revision,
                payload,
                proposal,
                mesh_mask_sha256,
                review["_derived_mesh"],
                "MIRROR_CROSS",
                [{"asset_id": asset["id"], "sha256": asset["sha256"]}],
                {
                    "added_face_count": review["added_face_count"],
                    "cross": proposal["cross"],
                    "confidence_estimate": proposal.get("confidence"),
                    "support_search_complete": False,
                },
            )
        else:
            asset, scale, raw = _cleaning_asset(store, project_id, payload["asset_id"])
            if asset["sha256"] != payload["asset_sha256"]:
                return {"status": "STALE_SOURCE", "candidate_created": False}
            if _symmetry_calibration_changed(payload, scale):
                return _symmetry_calibration_review(
                    workflow_id, project_id, expected_revision
                )
            source = raw * scale
            origin = payload.get("axis_origin")
            direction = payload.get("axis_direction")
            if axis_origin is not None and not np.allclose(
                axis_origin, origin, atol=1e-8, rtol=0
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "AXIS_CHANGE_REQUIRES_NEW_PREVIEW",
                    "candidate_created": False,
                }
            if axis_direction is not None and not np.allclose(
                axis_direction, direction, atol=1e-8, rtol=0
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "AXIS_CHANGE_REQUIRES_NEW_PREVIEW",
                    "candidate_created": False,
                }
            proposal = propose_rotational_symmetry(
                source,
                gizmo=payload.get("gizmo", "cross"),
                axis_origin=origin,
                axis_direction=direction,
                excluded_regions=payload.get("excluded_regions", []),
                auto_adjust=False,
            )
            if proposal["status"] != "REVIEW_REQUIRED":
                return {
                    "status": proposal["status"],
                    "question": proposal.get("question"),
                    "candidate_created": False,
                }
            saved = payload.get("mesh_review") or {}
            if saved.get("mask_sha256"):
                if (
                    retained_indices
                    or not mesh_mask_sha256
                    or mesh_mask_sha256 != saved["mask_sha256"]
                ):
                    return {
                        "status": "NEEDS_REVIEW",
                        "reason": "MESH_REVIEW_MISMATCH",
                        "candidate_created": False,
                    }
                review = (
                    _cross_mesh_review(
                        store,
                        project_id,
                        asset,
                        scale,
                        proposal,
                        payload.get("excluded_regions", []),
                        include_geometry=True,
                    )
                    or {}
                )
                if (
                    review.get("mask_sha256") != mesh_mask_sha256
                    or "_derived_mesh" not in review
                ):
                    return {
                        "status": "NEEDS_REVIEW",
                        "reason": "MESH_REVIEW_CHANGED",
                        "candidate_created": False,
                    }
                proposal["unknown_regions"] = review["unknown_regions"]
                return _build_reviewed_mesh_candidate(
                    store,
                    project_id,
                    workflow_id,
                    expected_revision,
                    payload,
                    proposal,
                    mesh_mask_sha256,
                    review["_derived_mesh"],
                    "ROTATIONAL_AXIS",
                    [{"asset_id": asset["id"], "sha256": asset["sha256"]}],
                    {
                        "added_face_count": review["added_face_count"],
                        "axis": proposal["axis"],
                        "confidence_estimate": proposal.get("confidence"),
                        "support_search_complete": False,
                    },
                )
            if not proposal.get("repair_available"):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "NO_SUPPORTED_MISSING_SECTORS",
                    "question": "Osa je nastavena, ale sken neukazuje chybějící části k doplnění.",
                    "candidate_created": False,
                }
            origin = axis_origin or proposal["axis"]["origin"]
            direction = axis_direction or proposal["axis"]["direction"]
            derived, added = apply_rotational_completion(
                source,
                axis_origin=origin,
                axis_direction=direction,
                excluded_regions=payload.get("excluded_regions", []),
                confirmed=True,
            )
            operation = "ROTATIONAL_AXIS"
            sources = [{"asset_id": asset["id"], "sha256": asset["sha256"]}]
            operation_details = {
                "axis": {"origin": origin, "direction": direction},
                "gizmo": payload.get("gizmo", "cross"),
                "excluded_regions": payload.get("excluded_regions", []),
                "added_points": added,
            }

        # The derived cloud has no faces or observability mask. The current
        # point-cloud reconstruction builds a convex hull, which can fill
        # openings and surfaces hidden by a fixture without supporting evidence.
        # Do not publish that shape as a confirmed repair.
        if isinstance(derived, np.ndarray):
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "SURFACE_TOPOLOGY_REQUIRED",
                "workflow_id": workflow_id,
                "project_id": project_id,
                "revision": expected_revision,
                "candidate_created": False,
                "unknown_regions": proposal.get("unknown_regions", []),
                "question": "Můžete dodat další sken chybějícího povrchu pro bezpečné vytvoření modelu?",
            }

        # Keep the reconstruction bounded. The validation applies to the CAD
        # candidate, while scan deviation remains an estimate only.
        if len(derived) > 5_000:
            derived = derived[np.linspace(0, len(derived) - 1, 5_000, dtype=np.int64)]
        with tempfile.TemporaryDirectory(prefix="scan2cad-cleaning-") as tmp:
            source_path = Path(tmp) / "cleaned.ply"
            write_binary_ply(
                source_path,
                np.asarray(derived, dtype=np.float64),
                [f"derived operation {operation}; source scan unchanged"],
            )
            result = _with_gpu_admission(
                lambda: _new_smart_gpu_engine().process_and_reconstruct(
                    source_path,
                    Path(tmp) / "out",
                    scale_mm=1.0,
                    enable_design_intent=False,
                )
            )
            stage = Path(tmp) / "out"
            names = (
                "model.step",
                "model.stl",
                "model.cad.json",
                "model.py",
                "validation.json",
            )
            blobs = {
                name: (stage / name).read_bytes()
                for name in names
                if (stage / name).is_file()
            }
            if not {"model.step", "model.cad.json", "validation.json"}.issubset(blobs):
                return {
                    "status": "BUILD_INCOMPLETE",
                    "workflow_id": workflow_id,
                    "candidate_created": False,
                }
            candidate_id = ident("cad")
            lineage = {
                "candidate_id": candidate_id,
                "status": "CANDIDATE_REQUIRES_REVIEW",
                "schema_version": 1,
                "engine": "SMART_GPU_ENGINE_V1",
                "repair_operation": operation,
                "repair_workflow_id": workflow_id,
                "source_assets": sources,
                "operation_details": operation_details,
                "user_confirmed": True,
                "confidence": payload.get("confidence"),
                "metrology": result.get("metrology", {}),
                "deviation_note": "Numerical estimate only; no calibration or certification.",
            }
            blobs["lineage.json"] = (
                json.dumps(lineage, indent=2, sort_keys=True) + "\n"
            ).encode()
            written, artifacts = [], {}
            try:
                with store.transaction() as c:
                    store.check(c, project_id, expected_revision)
                    for name, data in blobs.items():
                        relative = f"cad/{candidate_id}/{name}"
                        digest = store.publish(project_id, relative, data)
                        written.append(relative)
                        artifact_id = ident("artifact")
                        c.execute(
                            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                            "VALUES(?,?,?,?,?,?,?)",
                            (
                                artifact_id,
                                project_id,
                                candidate_id,
                                name,
                                relative,
                                digest,
                                utc(),
                            ),
                        )
                        artifacts[name] = {
                            "id": artifact_id,
                            "path": str(store.path(project_id, relative)),
                            "sha256": digest,
                        }
                    revision = store.bump(c, project_id, expected_revision)
                    payload.update(
                        {
                            "candidate_id": candidate_id,
                            "candidate_revision": revision,
                            "artifacts": artifacts,
                        }
                    )
                    c.execute(
                        "UPDATE workflows SET status=?,current_step=?,payload=?,updated_at=? WHERE id=? AND project_id=?",
                        (
                            "REVIEW_REQUIRED",
                            "candidate_review",
                            json.dumps(payload, sort_keys=True),
                            utc(),
                            workflow_id,
                            project_id,
                        ),
                    )
                    store.event(
                        c,
                        project_id,
                        "SCAN_CLEANING_CANDIDATE_BUILT",
                        {
                            "workflow_id": workflow_id,
                            "candidate_id": candidate_id,
                            "operation": operation,
                            "source_assets": [x["asset_id"] for x in sources],
                        },
                    )
            except BaseException:
                for relative in written:
                    store.path(project_id, relative).unlink(missing_ok=True)
                raise
        validation = validate_candidate_geometry(store, project_id, candidate_id)
        with store.connect() as c:
            current = store.project(c, project_id)["revision"]
        valid = validation.get("status") == "VALID"
        return {
            "status": "REVIEW_REQUIRED" if valid else "CANDIDATE_INVALID",
            "project_id": project_id,
            "workflow_id": workflow_id,
            "candidate_id": candidate_id,
            "revision": current,
            "validation": validation,
            "artifacts": artifacts,
            "step_path": artifacts.get("model.step", {}).get("path") if valid else None,
            "message": "Odchylka od skenu je pouze číselný odhad, bez kalibrace.",
        }
    except Conflict:
        raise
    except Corrupt as exc:
        return {
            **_cleaning_integrity_error(exc, project_id),
            "workflow_id": workflow_id,
        }
    except (KeyError, ValueError) as exc:
        return {
            "status": "NEEDS_CLARIFICATION",
            "workflow_id": workflow_id,
            "reason": str(exc),
            "candidate_created": False,
        }
    except Exception as exc:
        return {
            "status": "RECONSTRUCTION_ERROR",
            "workflow_id": workflow_id,
            "error": str(exc),
            "candidate_created": False,
        }


@mcp.tool()
def cad_candidate_to_scan(
    project_id: str, candidate_id: str, expected_revision: int
) -> dict[str, Any]:
    """Use a validated CAD candidate as a provenance-bound source for further editing."""
    return candidate_to_scan(get_store(), project_id, candidate_id, expected_revision)


@mcp.tool()
def manual_fixture_cut_suggest(
    project_id: str, asset_id: str, expected_revision: int
) -> dict[str, Any]:
    """Suggest a geometric thick-end boundary; it does not identify fixture and may include part."""
    return _manual_fixture_cut_suggest_impl(
        get_store(), project_id, asset_id, expected_revision
    )


@mcp.tool()
def manual_fixture_cut_propose(
    project_id: str,
    asset_id: str,
    expected_revision: int,
    point: list[float],
    normal: list[float],
    removed_side: int,
    margin: float = 0.0,
    excluded_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Preview a user-defined cut; removed geometry may contain part and remains unknown."""
    return bound_mcp_preview(
        _manual_fixture_cut_propose_impl(
            get_store(),
            project_id,
            asset_id,
            expected_revision,
            point,
            normal,
            removed_side,
            margin,
            excluded_regions,
        )
    )


@mcp.tool()
def manual_fixture_region_propose(
    project_id: str,
    asset_id: str,
    expected_revision: int,
    remove_strokes: list[dict[str, Any]],
    keep_strokes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Preview user-painted removal and protected regions; preserves unknown occluded surfaces."""
    return bound_mcp_preview(
        _manual_fixture_region_propose_impl(
            get_store(),
            project_id,
            asset_id,
            expected_revision,
            remove_strokes,
            keep_strokes,
        )
    )


@mcp.tool()
def crop_box_cleaning_propose(
    project_id: str, asset_id: str, expected_revision: int, bounds: dict[str, Any]
) -> dict[str, Any]:
    """Propose 3D spatial bounding box crop to isolate parts from table or background noise."""
    return bound_mcp_preview(
        _crop_box_propose_impl(
            get_store(),
            project_id,
            asset_id,
            expected_revision,
            bounds,
        )
    )


@mcp.tool()
def generate_metrology_report(project_id: str, tolerance_mm: float = 0.05) -> dict[str, Any]:
    """Generate engineering metrology inspection certificate with GD&T statistics against CAD ground truth."""
    store = get_store()
    with store.connect() as c:
        store.project(c, project_id)
        row = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND kind='model.cad.json' ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if not row:
            return {"status": "UNAVAILABLE", "reason": "NO_CAD_MODEL_FOUND"}
        val_row = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND kind='validation.json' ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        deviations = []
        if val_row:
            try:
                val_data = json.loads(
                    store.read_checked(
                        project_id, val_row["relative_path"], val_row["sha256"]
                    ).decode("utf-8")
                )
                deviations = val_data.get("surface_deviations_mm", [])
            except Exception:
                pass

    from scan2cad_recovery.metrology_report import MetrologyReportGenerator

    gen = MetrologyReportGenerator(
        part_name=f"Part {project_id}",
        project_id=project_id,
        tolerance_mm=tolerance_mm,
        candidate_sha256=row["sha256"],
    )
    return gen.generate_report_json(deviations)


@mcp.tool()
def extract_cad_feature_edges(project_id: str, threshold_deg: float = 35.0) -> dict[str, Any]:
    """Extract sharp crease polylines and boundary loops from reconstructed mesh or scan."""
    store = get_store()
    with store.connect() as c:
        store.project(c, project_id)
        row = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND (kind='model.stl' OR kind='model.obj') ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if not row:
            asset = c.execute(
                "SELECT * FROM assets WHERE project_id=? AND (kind='stl' OR kind='obj' OR kind='ply') ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            if not asset:
                return {"status": "UNAVAILABLE", "reason": "NO_SURFACE_MESH_FOUND"}
            row = asset
        raw = store.read_checked(project_id, row["relative_path"], row["sha256"])

    import io
    import trimesh

    mesh = trimesh.load(
        io.BytesIO(raw),
        file_type=row["kind"].split(".")[-1],
        force="mesh",
        process=False,
    )
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        return {"status": "UNAVAILABLE", "reason": "NO_FACES_IN_GEOMETRY"}

    from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor

    extractor = FeatureEdgeExtractor(threshold_deg=threshold_deg)
    return extractor.extract_features(mesh.vertices, mesh.faces)


@mcp.tool()
def fixture_removal_propose(
    project_id: str,
    part_asset_id: str,
    fixture_asset_id: str,
    expected_revision: int,
    excluded_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Align fixture-only and combined-part scans and return a removal preview."""
    return bound_mcp_preview(
        _fixture_removal_propose_impl(
            get_store(),
            project_id,
            part_asset_id,
            fixture_asset_id,
            expected_revision,
            excluded_regions,
        )
    )


@mcp.tool()
def symmetry_repair_propose(
    project_id: str,
    asset_id: str,
    mode: str,
    expected_revision: int,
    gizmo: str = "cross",
    plane_point: list[float] | None = None,
    plane_normal: list[float] | None = None,
    axis_origin: list[float] | None = None,
    axis_direction: list[float] | None = None,
    excluded_regions: list[dict[str, Any]] | None = None,
    cross_origin: list[float] | None = None,
    normal_u: list[float] | None = None,
    normal_v: list[float] | None = None,
) -> dict[str, Any]:
    """Propose a mirror plane, two perpendicular mirror planes, or rotational axis.

    MIRROR_CROSS compares four quadrants by reflections, distinct from rotational
    sectors. A sufficiently supported mesh proposal requires explicit review.
    """
    return bound_mcp_preview(
        _symmetry_repair_propose_impl(
            get_store(),
            project_id,
            asset_id,
            mode,
            expected_revision,
            gizmo,
            plane_point,
            plane_normal,
            axis_origin,
            axis_direction,
            excluded_regions,
            cross_origin,
            normal_u,
            normal_v,
        )
    )


def _statistical_outlier_preview_impl(
    store: Store,
    project_id: str,
    asset_id: str,
    expected_revision: int,
    nb_neighbors: int = 20,
    std_ratio: float = 2.0,
    protected_indices: list[int] | None = None,
    protected_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    try:
        with store.connect() as c:
            project = store.check(c, project_id, expected_revision)
        asset, scale, raw = _cleaning_asset(
            store, project_id, asset_id, require_calibration=False
        )
        evidence = _derived_asset_evidence(store, project_id, asset_id)
        blocked = _derived_coverage_block(evidence)
        if blocked:
            return {**blocked, "asset_id": asset_id, "candidate_created": False}
        if protected_indices is None:
            protected_indices = []
        if (
            not isinstance(protected_indices, list)
            or len(protected_indices) > 50_000
            or any(
                isinstance(index, bool)
                or not isinstance(index, int)
                or index < 0
                or index >= len(raw)
                for index in protected_indices
            )
        ):
            return {
                "status": "INVALID_REQUEST",
                "reason": "PROTECTED_INDICES_INVALID",
                "candidate_created": False,
            }
        if protected_regions is None:
            protected_regions = []
        from scan2cad_recovery.scan_cleaning import (
            _validated_protected_regions,
            protected_point_mask,
            propose_statistical_outlier_removal,
        )

        normalized_regions = [
            {"center": center.tolist(), "radius": radius}
            for center, radius in _validated_protected_regions(protected_regions)
        ]
        protected = np.zeros(len(raw), dtype=bool)
        if protected_indices:
            protected[np.asarray(protected_indices, dtype=np.int64)] = True
        factor = float(scale) if scale is not None else 1.0
        protected |= protected_point_mask(raw * factor, normalized_regions)
        protected_point_count = int(np.count_nonzero(protected))
        proposal = propose_statistical_outlier_removal(
            raw * factor,
            nb_neighbors=nb_neighbors,
            std_ratio=std_ratio,
            protected_mask=protected,
        )
        removed_indices = proposal.pop("removed_indices", [])
        removed_points = proposal.pop("removed_preview", [])
        removal_mask = np.zeros(len(raw), dtype=bool)
        if removed_indices:
            removal_mask[np.asarray(removed_indices, dtype=np.int64)] = True
        removal_mask_sha256 = hashlib.sha256(
            np.packbits(removal_mask).tobytes()
        ).hexdigest()
        if len(removed_indices) > 256:
            preview_indices = np.asarray(removed_indices, dtype=np.int64)[
                np.linspace(0, len(removed_indices) - 1, 256, dtype=np.int64)
            ].tolist()
        else:
            preview_indices = removed_indices
        removed_preview = [
            {"index": int(index), "point": point}
            for index, point in zip(preview_indices, removed_points)
        ]
        result = {
            **proposal,
            "kind": "STATISTICAL_OUTLIER_REMOVAL",
            "asset_id": asset["id"],
            "asset_sha256": asset["sha256"],
            "revision": project["revision"],
            "coordinate_space": "MM" if scale is not None else "SOURCE_UNITS",
            "scale": scale,
            "candidate_created": False,
            "protected_point_count": protected_point_count,
            "removed_indices": None,
            "removed_preview": removed_preview,
            "project_id": project_id,
        }
        if proposal["status"] != "REVIEW_REQUIRED":
            return result
        payload = {
            "kind": "STATISTICAL_OUTLIER_REMOVAL",
            "asset_id": asset["id"],
            "asset_sha256": asset["sha256"],
            "source_provenance": evidence,
            "scale": scale,
            "coordinate_space": result["coordinate_space"],
            "calibration_status": "CONFIRMED" if scale is not None else "UNKNOWN",
            "nb_neighbors": int(nb_neighbors),
            "std_ratio": float(std_ratio),
            "protected_indices": protected_indices,
            "protected_regions": normalized_regions,
            "protected_point_count": protected_point_count,
            "thin_feature_protected_count": proposal.get(
                "thin_feature_protected_count", 0
            ),
            "removal_mask_sha256": removal_mask_sha256,
            "proposal_status": proposal["status"],
            "removed_count": proposal["removed_count"],
            "removed_fraction": proposal["removed_fraction"],
            "removed_preview": removed_preview,
            "display_points": proposal["display_points"],
            "threshold": proposal["threshold"],
            "mean_neighbor_distance": proposal["mean_neighbor_distance"],
            "std_neighbor_distance": proposal["std_neighbor_distance"],
        }
        saved = _save_cleaning_workflow(
            store,
            project_id,
            expected_revision,
            "STATISTICAL_OUTLIER_REMOVAL",
            payload,
            proposal["status"],
        )
        return {
            **result,
            **saved,
            "revision": saved["revision"],
        }
    except ValueError as exc:
        return {
            "status": "INVALID_REQUEST",
            "reason": str(exc),
            "project_id": project_id,
            "asset_id": asset_id,
            "candidate_created": False,
        }
    except (Conflict, Corrupt) as exc:
        return _cleaning_integrity_error(exc, project_id)


@mcp.tool()
def scan_cleaning_outliers_preview(
    project_id: str,
    asset_id: str,
    expected_revision: int,
    nb_neighbors: int = 20,
    std_ratio: float = 2.0,
    protected_indices: list[int] | None = None,
    protected_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Preview statistical point outliers without mutating the source scan."""
    result = _statistical_outlier_preview_impl(
        get_store(),
        project_id,
        asset_id,
        expected_revision,
        nb_neighbors,
        std_ratio,
        protected_indices,
        protected_regions,
    )
    return bound_mcp_preview(result)


@mcp.tool()
def scan_cleaning_status(project_id: str, workflow_id: str) -> dict[str, Any]:
    """Return proposal state, candidate validation and exact artifact paths."""
    return bound_mcp_preview(
        _scan_cleaning_status_impl(get_store(), project_id, workflow_id)
    )


@mcp.tool()
def scan_cleaning_resume(
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    plane_point: list[float] | None = None,
    plane_normal: list[float] | None = None,
    axis_origin: list[float] | None = None,
    axis_direction: list[float] | None = None,
    excluded_regions: list[dict[str, Any]] | None = None,
    cross_origin: list[float] | None = None,
    normal_u: list[float] | None = None,
    normal_v: list[float] | None = None,
    clarification_answer: str | None = None,
    remove_strokes: list[dict[str, Any]] | None = None,
    keep_strokes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resume the same cleaning proposal after an answer or axis adjustment."""
    return bound_mcp_preview(
        _scan_cleaning_resume_impl(
            get_store(),
            project_id,
            workflow_id,
            expected_revision,
            plane_point,
            plane_normal,
            axis_origin,
            axis_direction,
            excluded_regions,
            cross_origin,
            normal_u,
            normal_v,
            clarification_answer,
            remove_strokes,
            keep_strokes,
        )
    )


@mcp.tool()
def scan_cleaning_confirm(
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    confirmed: bool,
    proposal_sha256: str,
    retained_indices: list[int] | None = None,
    axis_origin: list[float] | None = None,
    axis_direction: list[float] | None = None,
    mesh_mask_sha256: str | None = None,
) -> dict[str, Any]:
    """Confirm the exact reviewed proposal and revision before building a candidate."""
    return _scan_cleaning_confirm_impl(
        get_store(),
        project_id,
        workflow_id,
        expected_revision,
        confirmed,
        retained_indices,
        axis_origin,
        axis_direction,
        mesh_mask_sha256,
        proposal_sha256,
    )


@mcp.tool()
def confirm_feature_graph_parameters(
    project_id: str,
    feature_id: str,
    parameters: dict[str, Any],
    lock_parameters: bool = True,
) -> dict[str, Any]:
    """Confirm, update, and lock feature graph parameters for an observed geometry feature (§24, S2C-051/053)."""
    store = get_store()
    with store.transaction() as c:
        project = store.project(c, project_id)
        if not project:
            return {"status": "NOT_FOUND", "project_id": project_id}
        event_payload = {
            "feature_id": feature_id,
            "parameters": parameters,
            "lock_parameters": lock_parameters,
            "timestamp": utc(),
        }
        store.event(c, project_id, "FEATURE_GRAPH_PARAMETERS_CONFIRMED", event_payload)
        revision = store.bump(c, project_id, project["revision"])
    return {
        "status": "CONFIRMED",
        "project_id": project_id,
        "feature_id": feature_id,
        "parameters": parameters,
        "locked": lock_parameters,
        "revision": revision,
    }


@mcp.tool()
def s2c_local_ai_status() -> dict[str, Any]:
    """Query offline local AI and GPU hardware readiness (Ollama models, VRAM, CUDA)."""
    from scan2cad_recovery.gpu_runtime import cuda_is_usable
    from scan2cad_recovery.model_manager import ModelRegistry, VramBudget

    reg = ModelRegistry()
    vram = VramBudget.query_hardware()
    cuda_ok = bool(cuda_is_usable())
    ollama_health = reg.probe_ollama()
    models = reg.list_installed_ollama_models() if ollama_health.get("online") else []
    return {
        "cuda_available": cuda_ok,
        "vram_total_mb": vram.total_vram_mb,
        "vram_used_mb": vram.current_used_mb,
        "vram_usable_budget_mb": vram.usable_budget_mb,
        "gpu_device": vram.device_name,
        "ollama_online": ollama_health.get("online", False),
        "ollama_version": ollama_health.get("version"),
        "installed_models": models,
        "geometric_classifier_available": True,
        "statistical_denoiser_available": True,
    }


@mcp.tool()
def s2c_classify_scan_geometry(
    file_path: str,
    confidence_threshold: float = 0.60,
) -> dict[str, Any]:
    """Classify a scan using deterministic geometric features."""
    from scan2cad_recovery.importers import load_scan
    from scan2cad_recovery.auto_family_classifier import classify_scan_geometry

    approved = _approved_local_path(file_path)
    path = approved if approved is not None else Path(file_path)
    kind = path.suffix.lstrip(".").lower() or "ply"
    pts = load_scan(path, kind)
    res = classify_scan_geometry(pts, min_confidence=confidence_threshold)
    return {
        "file_path": str(path),
        "point_count": len(pts),
        "predicted_family": res["predicted_family"],
        "confidence": res["confidence"],
        "confidence_kind": "heuristic_score",
        "method": "deterministic_geometric",
    }


@mcp.tool()
def s2c_suggest_pmi(
    family: str,
    parameters_json: str,
    model_id: str = "qwen2.5-coder:3b",
) -> dict[str, Any]:
    """Suggest unverified PMI for review using a local model or static examples."""
    from scan2cad_recovery.step_pmi_exporter import suggest_pmi_from_geometry

    try:
        params = json.loads(parameters_json)
    except Exception:
        params = {}
    annotations = suggest_pmi_from_geometry(family, params, model_id=model_id)
    return {
        "family": family,
        "model_id": model_id,
        "annotation_count": len(annotations),
        "annotations": annotations,
    }


@mcp.tool()
def adaptive_workflow_start(
    project_id: str,
    profile: str = "BALANCED",
    max_steps: int = 6,
    asset_id: str | None = None,
) -> dict[str, Any]:
    """Start project-bound adaptive hybrid reconstruction returning structured status, hashes, and questions (§0.2, F-080)."""
    from scan2cad_recovery.adaptive.workflow_service import (
        record_mcp_access,
        start_adaptive_workflow,
    )

    store = get_store()
    record_mcp_access(
        store,
        "adaptive_workflow_start",
        project_id,
        scope="structured_metadata",
        details={"profile": profile, "max_steps": max_steps},
    )
    params: dict[str, Any] = {
        "adaptive": True,
        "profile": profile,
        "max_steps": max_steps,
    }
    if asset_id:
        params["asset_id"] = asset_id
    try:
        return start_adaptive_workflow(
            store,
            project_id,
            params,
            workflow_type="ADAPTIVE_RECONSTRUCTION",
            run_async=False,
        )
    except KeyError:
        return {"status": "NOT_FOUND", "project_id": project_id}


@mcp.tool()
def adaptive_workflow_status(project_id: str, workflow_id: str) -> dict[str, Any]:
    """Read bounded structured status, validation metrics, and pending questions for an adaptive workflow."""
    from scan2cad_recovery.adaptive.workflow_service import (
        get_adaptive_workflow_status,
        record_mcp_access,
    )

    store = get_store()
    record_mcp_access(
        store,
        "adaptive_workflow_status",
        project_id,
        details={"workflow_id": workflow_id},
    )
    try:
        return get_adaptive_workflow_status(store, project_id, workflow_id)
    except KeyError as exc:
        return {"status": "NOT_FOUND", "error": str(exc)}


@mcp.tool()
def adaptive_workflow_resolve(
    question_id: str,
    answer_json: str,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Resolve a pending adaptive workflow clarification question with CAS revision check and resume."""
    from scan2cad_recovery.adaptive.workflow_service import (
        record_mcp_access,
        resolve_adaptive_question,
    )

    store = get_store()
    record_mcp_access(
        store, "adaptive_workflow_resolve", details={"question_id": question_id}
    )
    try:
        return resolve_adaptive_question(
            store,
            question_id,
            answer_json,
            expected_revision=expected_revision,
            run_async=False,
        )
    except (Conflict, ValueError, KeyError) as exc:
        return {"status": "ERROR", "code": str(exc)}


@mcp.tool()
def adaptive_workflow_resume(project_id: str, workflow_id: str) -> dict[str, Any]:
    """Resume an interrupted adaptive workflow from its latest matching checkpoint, or restart from source if none exists."""
    from scan2cad_recovery.adaptive.workflow_service import (
        record_mcp_access,
        resume_adaptive_workflow,
    )

    store = get_store()
    record_mcp_access(
        store,
        "adaptive_workflow_resume",
        project_id,
        details={"workflow_id": workflow_id},
    )
    try:
        return resume_adaptive_workflow(store, project_id, workflow_id, run_async=False)
    except (Conflict, KeyError) as exc:
        return {"status": "ERROR", "code": str(exc)}


def _prime_scan_runtime() -> None:
    # FastMCP runs synchronous tools in AnyIO workers. Load trimesh and its
    # SciPy native extensions on the startup thread before reconstruction can
    # import them inside a worker thread on Windows.
    import trimesh  # noqa: F401


def main() -> None:
    p = argparse.ArgumentParser(description="Scan2CAD Studio MCP Server")
    p.add_argument("--data-dir", type=Path, default=None)
    p.add_argument("--transport", choices=["stdio", "sse"], default="stdio")
    args = p.parse_args()
    global _data_dir
    _data_dir = resolve_data_dir(args.data_dir)
    migrate_project_store(_data_dir)
    _prime_scan_runtime()
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
