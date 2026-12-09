"""Token-protected loopback FastAPI review workflow and orchestrator conforming to Master Spec v10.0."""

from __future__ import annotations
import asyncio, hashlib, hmac, json, logging, os, subprocess, sys, tempfile, threading, time
import numpy as np
import sqlite3
from collections.abc import AsyncIterator
from contextvars import ContextVar
from contextlib import asynccontextmanager, nullcontext
from importlib.util import find_spec
from pathlib import Path
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypedDict
from starlette.middleware.base import RequestResponseEndpoint
from .runtime_identity import runtime_identity
from .studio_security import STUDIO_CSP

_API_RUNTIME_IDENTITY = runtime_identity(Path(__file__))
logger = logging.getLogger(__name__)
from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    Depends,
    Query,
)
from fastapi.responses import Response, JSONResponse, FileResponse
from numpy.typing import NDArray
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from .package_resources import resolve_studio_web_root
from .routes.context import ApiContext
from .routes.projects import create_project_router
from .routes.photos import create_photo_router
from .routes.scans import create_scan_router
from .upload_staging import recover_scan_uploads
from .routes.system import create_system_router
from .routes.ai import create_ai_router
from .routes.events import create_events_router
from .routes.workflows import create_workflow_router
from .routes.terminal import create_terminal_router
from .routes.workspace import create_workspace_router
from .contracts import (
    Analyze,
    ApprovedPlate,
    ApprovedParametricFamily,
    ApprovedSleeve,
    ApprovedBracket,
    ApprovedGeneralArbitrary,
    SmartGpuReconstructRequest,
    RebuildPlate,
    PLATE_PARAMETER_NAMES,
    SLEEVE_PARAMETER_NAMES,
    BRACKET_PARAMETER_NAMES,
    family_parameters_match,
    validate_sleeve_dimensions,
    validate_bracket_dimensions,
    ConfirmCandidate,
    AiInterpretRequest,
    AiHypothesesRequest,
    AiRepairRequest,
    AiCopilotRequest,
    QuestionResolveRequest,
    ConstraintCreateRequest,
    ConstraintSolveRequest,
    CadCompileRequest,
    CadScriptCompileRequest,
)
from .geometry import GeometryError
from .calibration import ReferenceConflict
from .importers import load_scan, ScanError
from .store import Store, Conflict, Corrupt, utc, ident
from .workspace_api_lock import WorkspaceApiLock
from .compiler_candidate import checked_compiler_origin, with_compiler_lineage
from .services.project_service import ProjectService
from .multiscan_workflow import multiscan_asset_provenance
from .services.candidate_validation_service import (
    candidate_validation_response,
    confirm_candidate,
    validate_candidate_geometry,
)
from .frame_registration import registered_document
from .constraint_engine import Constraint, ConstraintSolver, ConstraintConflictError
from .general_reconstruction import HAS_OCP as CAD_RECONSTRUCTION_AVAILABLE
from .result_quality import (
    build_reconstruction_assessment_from_validation,
    source_validation_summary,
)
from .worker_environment import sanitized_worker_environment
from .gpu_runtime import cuda_is_usable

if TYPE_CHECKING:
    from .reconstruction_checkpoints import ReconstructionCheckpointStore
    from .smart_cad_engine import SmartGPUEngine


class StudioPipelineStage(TypedDict):
    index: int
    name: str
    title: str
    description: str


class StudioStageResponse(TypedDict):
    project_id: str
    stage: str
    stage_index: int
    source: str
    active_tools: list[str]
    updated_at: str
    pipeline: list[StudioPipelineStage]


class ReconstructionEngineOptions(TypedDict, total=False):
    checkpoint_store: ReconstructionCheckpointStore
    progress_callback: Callable[[dict[str, Any]], None]
    control_callback: Callable[[], None]

SMART_RECONSTRUCTION_AVAILABLE = False
SMART_GPU_RECONSTRUCTION_AVAILABLE = False
try:
    if CAD_RECONSTRUCTION_AVAILABLE and find_spec("torch") is not None:
        import torch

        SMART_RECONSTRUCTION_AVAILABLE = True
        SMART_GPU_RECONSTRUCTION_AVAILABLE = cuda_is_usable(torch)
except (ImportError, OSError, ValueError, RuntimeError):
    SMART_RECONSTRUCTION_AVAILABLE = False
    SMART_GPU_RECONSTRUCTION_AVAILABLE = False

ROOT = Path(__file__).resolve().parent.parent
_RECONSTRUCTION_JOB_CONTEXT: ContextVar[dict[str, Any] | None] = ContextVar(
    "reconstruction_job_context", default=None
)


class ReconstructionPauseRequested(Exception):
    pass


class ReconstructionCancelRequested(Exception):
    pass


@asynccontextmanager
async def _api_lifespan(app: FastAPI) -> AsyncIterator[None]:
    store = app.state.project_store
    workspace_lock = WorkspaceApiLock(store.root)
    try:
        recover_scan_uploads(store)
        with store.transaction() as c:
            rows = c.execute(
                "SELECT id,project_id,payload FROM workflows WHERE (type IN ('SMART_GPU_RECONSTRUCTION','ADAPTIVE_RECONSTRUCTION','REVERSE_ENGINEERING') OR CASE WHEN json_valid(payload) THEN json_extract(payload,'$.mode')='ADAPTIVE_RECONSTRUCTION' ELSE 0 END) AND status IN ('RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED')"
            ).fetchall()
            for row in rows:
                payload = json.loads(row["payload"])
                payload.pop("pause_requested", None)
                payload.pop("cancel_requested", None)
                # F-067: Preserve pre-interrupt status so idempotent resume can restore it
                prior_status = (
                    payload.get("wf_status_before_interrupt") or "REVIEW_REQUIRED"
                )
                payload["wf_status_before_interrupt"] = prior_status
                c.execute(
                    "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                    ("INTERRUPTED", json.dumps(payload, sort_keys=True), utc(), row["id"]),
                )
                store.event(
                    c,
                    row["project_id"],
                    "RECONSTRUCTION_INTERRUPTED",
                    {
                        "workflow_id": row["id"],
                        "reason": "SERVER_RESTARTED",
                        "last_saved_stage": payload.get("last_saved_stage"),
                    },
                )
        app.state.start_reconstruction_queue()
        try:
            yield
        finally:
            await asyncio.to_thread(app.state.stop_reconstruction_queue)
            from .model_manager import stop_owned_llama_server

            await asyncio.to_thread(stop_owned_llama_server)
    finally:
        workspace_lock.close()


def _new_smart_gpu_engine() -> SmartGPUEngine:
    from .smart_cad_engine import SmartGPUEngine

    return SmartGPUEngine()


def create_app(
    data_dir: Path | str, token: str, *, enable_terminal: bool = False
) -> FastAPI:
    if len(token) < 32:
        raise ValueError("SESSION_TOKEN_TOO_SHORT")
    data_dir = Path(data_dir)
    studio_web_root = resolve_studio_web_root(
        ROOT,
        Path(__file__).resolve().parent,
        Path(sys.prefix),
        Path(sys._MEIPASS)
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
        else None,
    )
    store = Store(data_dir)
    project_service = ProjectService(store)
    app = FastAPI(title="Scan2CAD Studio API", version="0.6.0", lifespan=_api_lifespan)
    app.state.project_store = store
    reconstruction_threads: dict[str, threading.Thread] = {}
    reconstruction_lock = threading.RLock()
    reconstruction_worker_id: str | None = None
    reconstruction_queue_stopping = False

    @app.middleware("http")
    async def origin_guard(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        origin = request.headers.get("origin")

        def secure(response: Response) -> Response:
            response.headers.setdefault(
                "Content-Security-Policy",
                STUDIO_CSP,
            )
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            return response

        # Literal loopback host allowlist, independent of attacker-controlled
        # Origin/Host symmetry, prevents trivial DNS rebinding bypass.
        if request.url.hostname not in ("127.0.0.1", "localhost"):
            return secure(
                JSONResponse(
                    status_code=403, content={"error": {"code": "HOST_DENIED"}}
                )
            )
        expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
        if origin and origin != expected_origin:
            return secure(
                JSONResponse(
                    status_code=403, content={"error": {"code": "ORIGIN_DENIED"}}
                )
            )
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and request.cookies.get("scan2cad_session")
            and not origin
        ):
            return secure(
                JSONResponse(
                    status_code=403, content={"error": {"code": "ORIGIN_REQUIRED"}}
                )
            )
        response = await call_next(request)
        if request.url.path == "/studio" or request.url.path.startswith("/studio/"):
            response.headers["Cache-Control"] = "no-store"
        return secure(response)

    def auth(request: Request) -> None:
        bearer = request.headers.get("authorization", "")
        candidate = (
            bearer[7:]
            if bearer.startswith("Bearer ")
            else request.cookies.get("scan2cad_session", "")
        )
        try:
            matched = hmac.compare_digest(candidate, token)
        except Exception:
            matched = False
        if not matched:
            raise HTTPException(status_code=401, detail={"code": "UNAUTHORIZED"})

    # Quest Link runs on the same host. Reuse existing bearer auth and Host/Origin guard.
    from .quest_capture_api import register_quest_capture_routes

    register_quest_capture_routes(app, store, auth)

    api_context = ApiContext(
        store=store,
        project_service=project_service,
        auth=auth,
        reconstruction_threads=reconstruction_threads,
        runtime_identity=_API_RUNTIME_IDENTITY,
        cad_reconstruction_available=CAD_RECONSTRUCTION_AVAILABLE,
        smart_reconstruction_available=SMART_RECONSTRUCTION_AVAILABLE,
        smart_gpu_reconstruction_available=SMART_GPU_RECONSTRUCTION_AVAILABLE,
    )
    app.include_router(create_system_router(api_context))
    app.include_router(create_workspace_router(api_context))
    app.include_router(create_terminal_router(token, enable_terminal=enable_terminal))
    app.include_router(create_ai_router(api_context))
    app.include_router(create_events_router(api_context))
    app.include_router(create_workflow_router(api_context))
    app.include_router(create_project_router(api_context))

    @app.exception_handler(RequestValidationError)
    async def request_invalid(
        _: Request, exc: RequestValidationError
    ) -> Response:
        # Never echo arbitrary raw payload values: NaN/Inf cannot be encoded
        # in strict JSON and untrusted user input does not belong in errors.
        details = [
            {
                "path": ".".join(str(v) for v in error.get("loc", []))[:160],
                "type": str(error.get("type", "invalid"))[:80],
            }
            for error in exc.errors()[:16]
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {"code": "REQUEST_VALIDATION_FAILED", "details": details}
            },
        )

    @app.exception_handler(Conflict)
    async def conflict(_: Request, exc: Conflict) -> Response:
        return JSONResponse(status_code=409, content={"error": {"code": str(exc)}})

    @app.exception_handler(Corrupt)
    async def corruption(_: Request, exc: Corrupt) -> Response:
        return JSONResponse(status_code=409, content={"error": {"code": str(exc)}})

    @app.exception_handler(ReferenceConflict)
    async def reference_conflict(_: Request, exc: ReferenceConflict) -> Response:
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "CALIBRATION_REFERENCE_CONFLICT",
                    "details": exc.report,
                }
            },
        )

    @app.exception_handler(ScanError)
    async def invalid_scan(_: Request, exc: ScanError) -> Response:
        return JSONResponse(status_code=422, content={"error": {"code": str(exc)}})

    @app.exception_handler(GeometryError)
    async def geometry_error(_: Request, exc: GeometryError) -> Response:
        return JSONResponse(status_code=422, content={"error": {"code": str(exc)}})

    from .design_around import DesignError

    @app.exception_handler(DesignError)
    async def design_error(_: Request, exc: DesignError) -> Response:
        return JSONResponse(status_code=422, content={"error": {"code": str(exc)}})

    @app.exception_handler(KeyError)
    async def not_found(_: Request, exc: KeyError) -> Response:
        return JSONResponse(
            status_code=404, content={"error": {"code": str(exc).strip(chr(39))}}
        )

    app.include_router(create_scan_router(api_context))
    app.include_router(create_photo_router(api_context))

    @app.post(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}/derived-source",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def derive_candidate_source(
        pid: str, candidate_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .services.candidate_source_service import candidate_to_scan

        return candidate_to_scan(
            store, pid, candidate_id, body.get("expected_revision", -1)
        )

    @app.get(
        "/api/v1/projects/{pid}/assets/{aid}/preview",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def scan_viewer_preview(
        pid: str,
        aid: str,
        max_points: int = Query(default=2500, ge=100, le=500000),
        scan_frame: bool = False,
        mesh_faces: int = 0,
    ) -> dict[str, Any]:
        """Server-bounded viewer sample; never claims measurement completeness."""
        # This route is also called directly from Quest overlay/workspace code,
        # so use an actual integer default instead of a FastAPI Query object.
        if type(mesh_faces) is not int or not 0 <= mesh_faces <= 500000:
            raise HTTPException(422, detail={"code": "INVALID_VR_MESH_BUDGET"})
        with store.connect() as c:
            item = store.row(c, "assets", aid, pid)
            cal = c.execute(
                "SELECT scale FROM calibrations WHERE project_id=? AND asset_id=?",
                (pid, aid),
            ).fetchone()
            raw = store.read_checked(pid, item["relative_path"], item["sha256"])
            reg, digest = (
                registered_document(
                    store, c, pid, aid, item["sha256"], float(cal["scale"])
                )
                if cal is not None and not scan_frame
                else (None, None)
            )
        scale = float(cal["scale"]) if cal else 1.0
        with tempfile.TemporaryDirectory(prefix="scan2cad-preview-") as tmp:
            source = Path(tmp) / ("scan." + item["kind"])
            source.write_bytes(raw)
            output = Path(tmp) / "preview.json"
            env = sanitized_worker_environment()
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.preview_worker",
                "--source",
                str(source),
                "--kind",
                item["kind"],
                "--scale",
                str(scale),
                "--max-points",
                str(max_points),
                "--output",
                str(output),
                "--workspace-root",
                str(tmp),
            ]
            if mesh_faces:
                cmd.extend(["--mesh-faces", str(mesh_faces)])
            if reg is not None:
                reg_file = Path(tmp) / "registration.json"
                reg_file.write_text(json.dumps(reg), encoding="utf-8")
                cmd.extend(["--registration", str(reg_file)])
            try:
                result = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=35,
                )
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(
                    504, detail={"code": "VIEWER_PREVIEW_TIMEOUT"}
                ) from exc
            if (
                result.returncode != 0
                or not output.is_file()
                or output.stat().st_size > (50_000_000 if mesh_faces else 10_000_000)
            ):
                raise HTTPException(422, detail={"code": "VIEWER_PREVIEW_REFUSED"})
            try:
                doc = json.loads(output.read_text(encoding="utf-8"))
            except (ValueError, UnicodeError) as exc:
                raise HTTPException(
                    502, detail={"code": "VIEWER_PREVIEW_INVALID"}
                ) from exc
            if (
                doc.get("status") != "PREVIEW_ONLY"
                or doc.get("display_point_count", 0) > max_points
                or len(doc.get("display_points", [])) != doc.get("display_point_count")
            ):
                raise HTTPException(502, detail={"code": "VIEWER_PREVIEW_INVALID"})
        return {
            **doc,
            "source_sha256": item["sha256"],
            "frame_id": "PART_LOCAL"
            if reg
            else ("SCAN_CALIBRATED" if cal else "SCAN_RAW"),
            "registration_sha256": digest,
            "units": "mm" if cal else "source_units",
            "scale_mm_per_source_unit": scale if cal else None,
        }

    @app.get(
        "/api/v1/projects/{pid}/quest/source-preview",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def quest_source_preview(
        pid: str,
        asset_id: str,
        max_points: int = Query(default=3500, ge=100, le=500000),
    ) -> dict[str, Any]:
        """Bounded, read-only calibrated scan overlay for the PCVR companion.

        Flattened mm coordinates avoid Unity JsonUtility nested-array parsing.
        Conversion from right-handed CAD to Unity's left-handed stage is
        performed by the headset client. No geometry/candidate is modified.
        """
        source = scan_viewer_preview(
            pid, asset_id, max_points=max_points, scan_frame=True
        )
        if source.get("units") != "mm":
            return {
                "status": "SCALE_REQUIRED",
                "frame_id": source["frame_id"],
                "source_sha256": source["source_sha256"],
                "xyz_mm": [],
                "point_count": 0,
                "geometry_changed": False,
            }
        points = source.get("display_points", [])
        return {
            "status": "PREVIEW_ONLY",
            "frame_id": source["frame_id"],
            "source_sha256": source["source_sha256"],
            "units": "mm",
            "xyz_mm": [float(v) for p in points for v in p],
            "point_count": len(points),
            "geometry_changed": False,
            "registration_sha256": source.get("registration_sha256"),
            "open_boundary_xyz_mm": [
                float(v)
                for p in (source.get("open_boundary") or {}).get("display_points", [])[
                    :50000
                ]
                for v in p
            ],
            "open_boundary_status": "POSSIBLE_MESH_OPEN_EDGES_NOT_CONFIRMED_HOLES",
            "metrology_certified": False,
        }

    from .quest_live import register_quest_live_routes

    register_quest_live_routes(app, store, token, quest_source_preview)

    def measured(
        pid: str, asset_id: str, expected_revision: int, family: str
    ) -> dict[str, Any]:
        # Never hold an SQLite writer lock during mesh import, geometry fitting
        # or a potentially slow/untrusted source scan. The final transaction
        # rechecks CAS and immutable source/calibration/registration evidence.
        with store.connect() as c:
            store.check(c, pid, expected_revision)
            asset = store.row(c, "assets", asset_id, pid)
            cal = c.execute(
                "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, pid),
            ).fetchone()
            if cal is None:
                raise Conflict("CALIBRATION_REQUIRED")
            if cal["reference_id"] == "CAD_EXPORT_MM":
                raise Conflict("DERIVED_SOURCE_NOT_PHYSICAL_SCAN")
            raw = store.read_checked(pid, asset["relative_path"], asset["sha256"])
            reg, reg_digest = registered_document(
                store, c, pid, asset_id, asset["sha256"], float(cal["scale"])
            )
            if family == "COAXIAL_THROUGH_BORE_SLEEVE" and reg is None:
                raise Conflict("SLEEVE_PART_FRAME_CONFIRMATION_REQUIRED")
            snapshot = {
                "source_sha256": asset["sha256"],
                "scale_mm_per_source_unit": float(cal["scale"]),
                "calibration_reference": cal["reference_id"],
                "registration_sha256": reg_digest,
            }
        with tempfile.TemporaryDirectory(prefix="scan2cad-analysis-") as tmp:
            staging = Path(tmp)
            source = staging / ("scan." + asset["kind"])
            source.write_bytes(raw)
            output = staging / "proposal.json"
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.analysis_worker",
                "--source",
                str(source),
                "--kind",
                asset["kind"],
                "--scale",
                str(snapshot["scale_mm_per_source_unit"]),
                "--output",
                str(output),
                "--family",
                family,
                "--workspace-root",
                str(staging),
            ]
            if reg is not None:
                frame = staging / "registration.json"
                frame.write_text(json.dumps(reg), encoding="utf-8")
                cmd.extend(["--registration", str(frame)])
            env = {
                k: v
                for k, v in os.environ.items()
                if k.lower()
                in (
                    "path",
                    "home",
                    "userprofile",
                    "systemroot",
                    "windir",
                    "tmp",
                    "temp",
                    "ld_library_path",
                    "virtual_env",
                )
            }
            env["PYTHONPATH"] = "."
            try:
                result = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=35,
                )
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(
                    504, detail={"code": "ANALYSIS_WORKER_TIMEOUT"}
                ) from exc
            if result.returncode != 0:
                diagnostic = "\n".join(
                    part for part in (result.stdout, result.stderr) if part
                )
                raise HTTPException(
                    422,
                    detail={
                        "code": "GEOMETRY_WORKER_REFUSED",
                        "message": diagnostic[-600:],
                    },
                )
            if not output.is_file() or output.stat().st_size > 100_000:
                raise HTTPException(
                    502, detail={"code": "GEOMETRY_WORKER_OUTPUT_INVALID"}
                )
            try:
                proposal = json.loads(output.read_text(encoding="utf-8"))
            except (ValueError, UnicodeError) as exc:
                raise HTTPException(
                    502, detail={"code": "GEOMETRY_WORKER_JSON_INVALID"}
                ) from exc
            if (
                proposal.get("status") != "REVIEW_REQUIRED"
                or proposal.get("family") != family
                or proposal.get("source_frame_id")
                != ("PART_LOCAL" if reg else "SCAN_CALIBRATED")
                or not family_parameters_match(family, proposal.get("parameters"))
            ):
                raise HTTPException(
                    502, detail={"code": "GEOMETRY_WORKER_SEMANTICS_INVALID"}
                )
        return {**proposal, **snapshot}

    @app.post(
        "/api/v1/projects/{pid}/analyze",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def analyze(pid: str, body: Analyze) -> dict[str, Any]:
        measurement = measured(pid, body.asset_id, body.expected_revision, body.family)
        proposal_id = ident("proposal")
        data = {
            "proposal_id": proposal_id,
            "source_asset_id": body.asset_id,
            **measurement,
        }
        raw = (json.dumps(data, sort_keys=True, allow_nan=False) + "\n").encode()
        relative = f"proposals/{proposal_id}.json"
        with store.transaction() as c:
            store.check(c, pid, body.expected_revision)
            asset = store.row(c, "assets", body.asset_id, pid)
            cal = c.execute(
                "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if (
                asset["sha256"] != measurement["source_sha256"]
                or cal is None
                or cal["scale"] != measurement["scale_mm_per_source_unit"]
                or cal["reference_id"] != measurement["calibration_reference"]
            ):
                raise Conflict("SOURCE_OR_CALIBRATION_CHANGED_DURING_ANALYSIS")
            reg_sha = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], float(cal["scale"])
            )[1]
            if reg_sha != measurement["registration_sha256"]:
                raise Conflict("FRAME_CHANGED_DURING_ANALYSIS")
            # Verify source hash again: external modification could have occurred
            # while the isolated worker was running.
            store.read_checked(pid, asset["relative_path"], asset["sha256"])
            digest = store.publish(pid, relative, raw)
            try:
                c.execute(
                    "INSERT INTO proposals(id,project_id,asset_id,relative_path,sha256,source_sha256,scale,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        proposal_id,
                        pid,
                        body.asset_id,
                        relative,
                        digest,
                        measurement["source_sha256"],
                        measurement["scale_mm_per_source_unit"],
                        utc(),
                    ),
                )
                revision = store.bump(c, pid, body.expected_revision)
                store.event(
                    c,
                    pid,
                    "CAD_PROPOSAL_CREATED",
                    {
                        "proposal_id": proposal_id,
                        "asset_id": body.asset_id,
                        "status": "REVIEW_REQUIRED",
                        "frame_id": measurement["source_frame_id"],
                    },
                )
            except BaseException:
                store.path(pid, relative).unlink(missing_ok=True)
                raise
        return {**data, "sha256": digest, "revision": revision}

    def candidate_documents(
        c: sqlite3.Connection,
        pid: str,
        candidate_id: str,
        verify_payloads: bool = True,
    ) -> tuple[dict[str, sqlite3.Row], dict[str, Any]]:
        # A candidate is six immutable files, including the lineage. Fail
        # closed for legacy candidates lacking explicit root provenance.
        import re

        if not re.fullmatch(r"cad-[a-f0-9]{24}", candidate_id):
            raise KeyError("CANDIDATE_NOT_FOUND")
        rows = c.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=?",
            (pid, candidate_id),
        ).fetchall()
        kinds = {r["kind"]: r for r in rows}
        expected = {
            "model.step",
            "model.stl",
            "model.cad.json",
            "model.py",
            "validation.json",
            "lineage.json",
        }
        if not rows:
            raise KeyError("CANDIDATE_NOT_FOUND")
        if not expected.issubset(set(kinds)):
            raise Corrupt("CANDIDATE_ARTIFACTS_INCOMPLETE")
        docs = {}
        for k in sorted(expected):
            if k in ("model.cad.json", "validation.json", "lineage.json"):
                raw = store.read_checked(
                    pid, kinds[k]["relative_path"], kinds[k]["sha256"]
                )
                try:
                    docs[k] = json.loads(raw)
                except ValueError as exc:
                    raise Corrupt("CANDIDATE_JSON_CORRUPT") from exc
            elif verify_payloads:
                store.verify_checked(pid, kinds[k]["relative_path"], kinds[k]["sha256"])
            elif not store.path(pid, kinds[k]["relative_path"]).is_file():
                raise Corrupt("REFERENCED_FILE_MISSING")
        lineage = docs["lineage.json"]
        cad_ir = docs["model.cad.json"]
        if checked_compiler_origin(candidate_id, kinds, docs):
            # Compiler input is not a reconstruction family or scan evidence.
            # Keep payload verification even for metadata-only callers.
            if not verify_payloads:
                for name in ("model.step", "model.stl", "model.py"):
                    store.verify_checked(
                        pid, kinds[name]["relative_path"], kinds[name]["sha256"]
                    )
            return kinds, docs
        ir_family = cad_ir.get("family") if isinstance(cad_ir, dict) else None
        if not isinstance(lineage, dict) or not isinstance(ir_family, str):
            raise Corrupt("CAD_CANDIDATE_FAMILY_MISSING")
        reviewed_mesh = (
            ir_family
            in ("GENERAL_ARBITRARY_BREP", "GENERAL_ARBITRARY_TESSELLATED_SURFACE")
            and lineage.get("user_confirmed") is True
            and lineage.get("engine")
            in {
                "REVIEWED_FIXTURE_MESH",
                "REVIEWED_MANUAL_CUT",
                "REVIEWED_CROSS_MESH",
                "REVIEWED_MIRROR_MESH",
                "REVIEWED_ROTATIONAL_MESH",
            }
            and docs["validation.json"].get("status") in {"VALID", "OPEN_SURFACE"}
            and docs["validation.json"].get("step_roundtrip_valid") is True
        )
        if (
            ir_family
            not in (
                "PLATE_FOUR_HOLES",
                "COAXIAL_THROUGH_BORE_SLEEVE",
                "ANGLE_BRACKET_L",
                "GENERAL_ARBITRARY",
                "GENERAL_ARBITRARY_BREP",
                "GENERAL_ARBITRARY_TESSELLATED_SURFACE",
                "ORGANIC_SPLINE_PROFILE",
                "STEPPED_ROTARY_SHAFT",
                "CIRCULAR_FLANGE_BOLT_CIRCLE",
                "SWEPT_PIPE_ELBOW",
            )
            or lineage.get("family") != ir_family
        ):
            raise Corrupt("CAD_CANDIDATE_FAMILY_INTEGRITY")
        cpu_source_sha256 = None
        if lineage.get("engine") == "CPU_GENERAL_RECONSTRUCTION_V1":
            source_row = c.execute(
                "SELECT sha256 FROM assets WHERE id=? AND project_id=?",
                (lineage.get("source_asset_id"), pid),
            ).fetchone()
            if source_row:
                cpu_source_sha256 = source_row["sha256"]
        smart_gpu_source_row = c.execute(
            "SELECT sha256 FROM assets WHERE id=? AND project_id=?",
            (lineage.get("source_asset_id"), pid),
        ).fetchone()
        smart_gpu_validation = docs["validation.json"]
        point_cloud_surface = (
            smart_gpu_validation.get("point_cloud_surface_reconstruction") or {}
        )
        boundary_edge_count = point_cloud_surface.get("boundary_edge_count")
        geometry_evidence = smart_gpu_validation.get("geometry_evidence") or {}
        point_cloud_assessment = lineage.get("result_assessment") or {}
        smart_gpu_open_surface_review = (
            lineage.get("engine") == "SMART_GPU_ENGINE_V1"
            and lineage.get("status") == "CANDIDATE_REQUIRES_REVIEW"
            and lineage.get("user_confirmed") is not True
            and ir_family
            in {"GENERAL_ARBITRARY_BREP", "GENERAL_ARBITRARY_TESSELLATED_SURFACE"}
            and isinstance(lineage.get("source_asset_id"), str)
            and bool(lineage.get("source_asset_id"))
            and isinstance(lineage.get("source_sha256"), str)
            and re.fullmatch(r"[a-f0-9]{64}", lineage.get("source_sha256", ""))
            is not None
            and smart_gpu_source_row is not None
            and lineage.get("source_sha256") == smart_gpu_source_row["sha256"]
            and (
                smart_gpu_validation.get("status") == "VALID"
                and smart_gpu_validation.get("is_valid") is True
                or smart_gpu_validation.get("status") == "REVIEW_REQUIRED"
                and smart_gpu_validation.get("is_valid") is False
                and smart_gpu_validation.get("geometry_is_valid") is True
            )
            and smart_gpu_validation.get("step_roundtrip_valid") is True
            and smart_gpu_validation.get("candidate_kind") == "OPEN_SURFACE"
            and smart_gpu_validation.get("solid_count") == 0
            and point_cloud_surface.get("algorithm") == "ball_pivoting"
            and point_cloud_surface.get("requires_review") is True
            and type(boundary_edge_count) is int
            and boundary_edge_count > 0
            and point_cloud_surface.get("nonmanifold_edge_count") == 0
            and any(
                item.get("kind") == "POINT_CLOUD_SURFACE"
                and item.get("status") == "REVIEW_REQUIRED"
                for item in geometry_evidence.get("inferred_regions", [])
                if isinstance(item, dict)
            )
            and any(
                item.get("status") == "UNKNOWN"
                for item in geometry_evidence.get("unknown_regions", [])
                if isinstance(item, dict)
            )
            and point_cloud_assessment.get("artifact_kind") == "OPEN_SURFACE_STEP"
            and point_cloud_assessment.get("geometry_status") == "OPEN_SURFACE"
            and point_cloud_assessment.get("solid_count") == 0
            and point_cloud_assessment.get("user_confirmed") is False
            and point_cloud_assessment.get("source_asset_id")
            == lineage.get("source_asset_id")
            and point_cloud_assessment.get("source_sha256")
            == smart_gpu_source_row["sha256"]
            and point_cloud_assessment.get("candidate_id") == candidate_id
            and point_cloud_assessment.get("candidate_sha256")
            == kinds["model.step"]["sha256"]
        )
        reviewed_draft = lineage.get("status") == "CANDIDATE_REQUIRES_REVIEW" and (
            (
                lineage.get("engine") == "VERIFIED_SOURCE_OPEN_SURFACE"
                and ir_family
                in {"GENERAL_ARBITRARY_BREP", "GENERAL_ARBITRARY_TESSELLATED_SURFACE"}
                and docs["validation.json"].get("status") == "OPEN_SURFACE"
                and docs["validation.json"].get("step_roundtrip_valid") is True
            )
            or (
                lineage.get("engine") == "SMART_GPU_ENGINE_V1"
                and ir_family == "GENERAL_ARBITRARY"
            )
            or smart_gpu_open_surface_review
            or (
                lineage.get("engine") == "CPU_GENERAL_RECONSTRUCTION_V1"
                and ir_family
                in {"GENERAL_ARBITRARY_BREP", "GENERAL_ARBITRARY_TESSELLATED_SURFACE"}
                and isinstance(lineage.get("source_asset_id"), str)
                and bool(lineage.get("source_asset_id"))
                and isinstance(lineage.get("source_sha256"), str)
                and re.fullmatch(r"[a-f0-9]{64}", lineage.get("source_sha256", ""))
                is not None
                and lineage.get("source_sha256") == cpu_source_sha256
                and (
                    (
                        docs["validation.json"].get("status") == "VALID"
                        and docs["validation.json"].get("is_valid") is True
                        and docs["validation.json"].get("step_roundtrip_valid") is True
                    )
                    or (
                        docs["validation.json"].get("status")
                        in {"REVIEW_REQUIRED", "INVALID_CANDIDATE"}
                        and docs["validation.json"].get("is_valid") is False
                        and docs["validation.json"].get("geometry_is_valid") is True
                        and docs["validation.json"].get("step_roundtrip_valid") is True
                    )
                    or (
                        docs["validation.json"].get("status") == "OPEN_SURFACE"
                        and docs["validation.json"].get("step_roundtrip_valid") is True
                    )
                )
            )
        )
        adaptive_hybrid_review = (
            lineage.get("engine") == "ADAPTIVE_HYBRID_ENGINE_V1"
            and ir_family
            in {
                "GENERAL_ARBITRARY",
                "GENERAL_ARBITRARY_BREP",
                "GENERAL_ARBITRARY_TESSELLATED_SURFACE",
            }
            and isinstance(lineage.get("source_asset_id"), str)
            and bool(lineage.get("source_asset_id"))
            and isinstance(lineage.get("source_sha256"), str)
            and re.fullmatch(r"[a-f0-9]{64}", lineage.get("source_sha256", ""))
            is not None
            and smart_gpu_source_row is not None
            and lineage.get("source_sha256") == smart_gpu_source_row["sha256"]
            and docs["validation.json"].get("step_roundtrip_valid") is True
        )
        if (
            lineage.get("candidate_id") != candidate_id
            or (
                lineage.get("status") != "USER_CONFIRMED"
                and not reviewed_draft
                and not reviewed_mesh
                and not adaptive_hybrid_review
            )
            or lineage.get("schema_version") != 1
        ):
            raise Corrupt("CANDIDATE_PROVENANCE_MISMATCH")
        return kinds, docs

    def run_cad(
        pid: str,
        expected_revision: int,
        params: dict[str, Any],
        lineage: dict[str, Any],
        cad_ir: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Run native CAD only in a separate bounded subprocess. Every
        # authorization and DB reference has been checked by the caller.
        candidate_id = ident("cad")
        report = {
            **lineage,
            "candidate_id": candidate_id,
            "status": "USER_CONFIRMED",
            "schema_version": 1,
            "validation_status": "INSUFFICIENT_DATA",
            "runtime_identity": _API_RUNTIME_IDENTITY,
        }
        with tempfile.TemporaryDirectory(prefix="scan2cad-cad-") as tmp:
            stage = Path(tmp)
            payload = stage / ("cad_ir.json" if cad_ir is not None else "parameters.json")
            payload.write_text(json.dumps(cad_ir if cad_ir is not None else params))
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.cad_worker",
                "--ir" if cad_ir is not None else "--params",
                str(payload),
                "--output",
                str(stage / "output"),
                "--family",
                report["family"],
            ]
            env = {
                k: v
                for k, v in os.environ.items()
                if k.lower()
                in (
                    "path",
                    "home",
                    "userprofile",
                    "systemroot",
                    "windir",
                    "tmp",
                    "temp",
                    "ld_library_path",
                    "virtual_env",
                )
            }
            env["PYTHONPATH"] = "."
            try:
                run = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=75,
                )
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(504, detail={"code": "CAD_WORKER_TIMEOUT"}) from exc
            if run.returncode != 0:
                diagnostic = "\n".join(
                    part for part in (run.stdout, run.stderr) if part
                )
                raise HTTPException(
                    422,
                    detail={"code": "CAD_WORKER_REFUSED", "message": diagnostic[-600:]},
                )
            output = stage / "output"
            names = (
                "model.step",
                "model.stl",
                "model.cad.json",
                "model.py",
                "validation.json",
            )
            if any(
                not (output / name).is_file()
                or (output / name).stat().st_size > 10_000_000
                for name in names
            ):
                raise HTTPException(502, detail={"code": "CAD_OUTPUT_INCOMPLETE"})
            blobs = {name: (output / name).read_bytes() for name in names}
            try:
                validation = json.loads(blobs["validation.json"])
                worker_ir = json.loads(blobs["model.cad.json"])
            except ValueError as exc:
                raise HTTPException(
                    502, detail={"code": "CAD_WORKER_INVALID_JSON"}
                ) from exc
            fam = report["family"]
            if (
                validation.get("status") != "INSUFFICIENT_DATA"
                or not validation.get("step_roundtrip_valid")
                or not family_parameters_match(fam, worker_ir.get("parameters"), cad_ir=True)
                or worker_ir.get("family") != fam
                or (cad_ir is not None and worker_ir != cad_ir)
                or (cad_ir is None and any(
                    abs(worker_ir["parameters"][name]["value"] - value) > 1e-7
                    for name, value in params.items()
                ))
            ):
                raise HTTPException(502, detail={"code": "CAD_WORKER_RESULT_MISMATCH"})
            blobs["lineage.json"] = (
                json.dumps(report, sort_keys=True, allow_nan=False, indent=2) + "\n"
            ).encode()
            with store.transaction() as c:
                store.check(c, pid, expected_revision)
                is_candidate_change = report.get("proposal_kind") == "CANDIDATE_CHANGE"
                change_workflow = None
                if is_candidate_change:
                    from .candidate_change import CandidateChangeService

                    change_workflow = store.row(
                        c, "workflows", report["proposal_id"], pid
                    )
                    saved_proposal = json.loads(change_workflow["payload"])
                    saved_sha = CandidateChangeService._proposal_sha(saved_proposal)
                    if (
                        change_workflow["type"] != "CANDIDATE_CHANGE"
                        or change_workflow["status"] != "PROPOSED"
                        or saved_sha != report["proposal_sha256"]
                        or saved_proposal.get("candidate_id")
                        != report.get("parent_candidate_id")
                        or saved_proposal.get("parameters") != params
                    ):
                        raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
                else:
                    proposal = store.row(c, "proposals", report["proposal_id"], pid)
                    if (
                        proposal["sha256"] != report["proposal_sha256"]
                        or proposal["source_sha256"] != report["source_sha256"]
                    ):
                        raise Conflict("CAD_PROPOSAL_STALE")
                    saved_proposal = json.loads(
                        store.read_checked(
                            pid, proposal["relative_path"], proposal["sha256"]
                        )
                    )
                    if (
                        saved_proposal.get("family")
                        != report["family"]
                        or saved_proposal.get("source_asset_id")
                        != report["source_asset_id"]
                    ):
                        raise Conflict("CAD_FAMILY_OR_SOURCE_PROPOSAL_MISMATCH")
                if report.get("source_asset_id"):
                    source = store.row(c, "assets", report["source_asset_id"], pid)
                    store.read_checked(pid, source["relative_path"], source["sha256"])
                    cal = c.execute(
                        "SELECT scale FROM calibrations WHERE asset_id=?",
                        (report["source_asset_id"],),
                    ).fetchone()
                    if cal is None:
                        raise Conflict("CALIBRATION_REQUIRED")
                    active_reg = registered_document(
                        store,
                        c,
                        pid,
                        report["source_asset_id"],
                        source["sha256"],
                        float(cal["scale"]),
                    )[1]
                    if report.get("registration_sha256") != active_reg:
                        raise Conflict("CAD_PROPOSAL_FRAME_STALE")
                # CAS + immutable parent. Validation of ALL parent files
                # prevents a modified source candidate from being used.
                if report.get("parent_candidate_id"):
                    parent, _ = candidate_documents(
                        c, pid, report["parent_candidate_id"]
                    )
                    if (
                        parent["lineage.json"]["sha256"]
                        != report["parent_lineage_sha256"]
                    ):
                        raise Conflict("CAD_PARENT_STALE")
                data = {}
                written = []
                try:
                    for name, raw in blobs.items():
                        artifact_id = ident("artifact")
                        rel = f"cad/{candidate_id}/{name}"
                        digest = store.publish(pid, rel, raw)
                        written.append(rel)
                        c.execute(
                            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                            (artifact_id, pid, candidate_id, name, rel, digest, utc()),
                        )
                        data[name] = {
                            "id": artifact_id,
                            "sha256": digest,
                            "url": f"/api/v1/projects/{pid}/artifacts/{artifact_id}",
                        }
                    revision = store.bump(c, pid, expected_revision)
                    if is_candidate_change:
                        c.execute(
                            "UPDATE workflows SET status='CONFIRMED',current_step=?,updated_at=? WHERE id=? AND project_id=? AND status='PROPOSED'",
                            (candidate_id, utc(), report["proposal_id"], pid),
                        )
                    if report.get("parent_candidate_id"):
                        store.event(
                            c,
                            pid,
                            "CAD_REBUILT",
                            {
                                "candidate_id": candidate_id,
                                "parent_candidate_id": report["parent_candidate_id"],
                                "proposal_id": report["proposal_id"],
                                "changed_parameters": report["changed_parameters"],
                                "validation_status": validation["status"],
                            },
                        )
                    else:
                        store.event(
                            c,
                            pid,
                            "CAD_APPROVED_AND_BUILT",
                            {
                                "candidate_id": candidate_id,
                                "proposal_id": report["proposal_id"],
                                "edited_parameters": report["changed_parameters"],
                                "validation_status": validation["status"],
                            },
                        )
                except BaseException:
                    for path in written:
                        store.path(pid, path).unlink(missing_ok=True)
                    raise
        return {
            "candidate_id": candidate_id,
            "parent_candidate_id": report.get("parent_candidate_id"),
            "artifacts": data,
            "validation": validation,
            "revision": revision,
            "status": "CAD_BUILT_REVIEW_REQUIRES_INDEPENDENT_OBSERVABILITY",
        }

    @app.post(
        "/api/v1/projects/{pid}/cad/build",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def build(pid: str, body: ApprovedPlate) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            doc = store.row(c, "proposals", body.proposal_id, pid)
            if doc["asset_id"] != body.asset_id:
                raise Conflict("PROPOSAL_ASSET_MISMATCH")
            proposed = json.loads(
                store.read_checked(pid, doc["relative_path"], doc["sha256"])
            )
            if proposed.get("family") != "PLATE_FOUR_HOLES":
                raise Conflict("CAD_FAMILY_MISMATCH")
            asset = store.row(c, "assets", body.asset_id, pid)
            if asset["sha256"] != doc["source_sha256"]:
                raise Conflict("SOURCE_HASH_CHANGED")
            cal = c.execute(
                "SELECT scale FROM calibrations WHERE asset_id=?", (body.asset_id,)
            ).fetchone()
            reg_digest = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], float(cal["scale"])
            )[1]
            if proposed.get("registration_sha256") != reg_digest:
                raise Conflict("PROPOSAL_FRAME_CHANGED")
        params = body.model_dump(
            exclude={
                "schema_version",
                "expected_revision",
                "asset_id",
                "proposal_id",
                "user_confirmed",
            }
        )
        lineage = {
            "proposal_id": body.proposal_id,
            "proposal_sha256": doc["sha256"],
            "source_asset_id": body.asset_id,
            "source_sha256": doc["source_sha256"],
            "registration_sha256": proposed.get("registration_sha256"),
            "family": "PLATE_FOUR_HOLES",
            "parent_candidate_id": None,
            "changed_parameters": {
                k: v
                for k, v in params.items()
                if abs(v - proposed["parameters"][k]) > 1e-8
            },
            "relocked_parameters": sorted(params),
        }
        return run_cad(pid, body.expected_revision, params, lineage)

    @app.post(
        "/api/v1/projects/{pid}/cad/build/sleeve",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def build_sleeve_cad(pid: str, body: ApprovedSleeve) -> dict[str, Any]:
        if body.user_confirmed is not True:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            doc = store.row(c, "proposals", body.proposal_id, pid)
            if doc["asset_id"] != body.asset_id:
                raise Conflict("PROPOSAL_ASSET_MISMATCH")
            proposed = json.loads(
                store.read_checked(pid, doc["relative_path"], doc["sha256"])
            )
            if proposed.get("family") != "COAXIAL_THROUGH_BORE_SLEEVE":
                raise Conflict("CAD_FAMILY_MISMATCH")
            asset = store.row(c, "assets", body.asset_id, pid)
            if asset["sha256"] != doc["source_sha256"]:
                raise Conflict("SOURCE_HASH_CHANGED")
            cal = c.execute(
                "SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if cal is None:
                raise Conflict("CALIBRATION_REQUIRED")
            reg_digest = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], float(cal["scale"])
            )[1]
            if reg_digest is None or proposed.get("registration_sha256") != reg_digest:
                raise Conflict("SLEEVE_PROPOSAL_FRAME_CHANGED")
        params = body.model_dump(
            exclude={
                "schema_version",
                "expected_revision",
                "asset_id",
                "proposal_id",
                "user_confirmed",
            }
        )
        # Worker checks bore < outer and nonzero remaining wall; the API
        # rejects the same invalid topology before any native process runs.
        try:
            validate_sleeve_dimensions(params)
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc
        lineage = {
            "proposal_id": body.proposal_id,
            "proposal_sha256": doc["sha256"],
            "source_asset_id": body.asset_id,
            "source_sha256": doc["source_sha256"],
            "registration_sha256": reg_digest,
            "family": "COAXIAL_THROUGH_BORE_SLEEVE",
            "parent_candidate_id": None,
            "changed_parameters": {
                k: v
                for k, v in params.items()
                if abs(v - proposed["parameters"][k]) > 1e-8
            },
            "relocked_parameters": sorted(params),
        }
        return run_cad(pid, body.expected_revision, params, lineage)

    @app.post(
        "/api/v1/projects/{pid}/cad/build/bracket",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def build_bracket_candidate(pid: str, body: ApprovedBracket) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        params = {k: getattr(body, k) for k in BRACKET_PARAMETER_NAMES}
        validate_bracket_dimensions(params)
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            proposal = store.row(c, "proposals", body.proposal_id, pid)
            raw = store.read_checked(pid, proposal["relative_path"], proposal["sha256"])
            measurement = json.loads(raw)
            if measurement.get("family") != "ANGLE_BRACKET_L":
                raise Conflict("CAD_FAMILY_MISMATCH")
            asset = store.row(c, "assets", body.asset_id, pid)
            if asset["sha256"] != measurement["source_sha256"]:
                raise Conflict("SOURCE_HASH_CHANGED")
            cal = c.execute(
                "SELECT scale FROM calibrations WHERE asset_id=?", (body.asset_id,)
            ).fetchone()
            reg_doc, digest = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], float(cal["scale"])
            )
        lineage = {
            "proposal_id": body.proposal_id,
            "proposal_sha256": proposal["sha256"],
            "source_asset_id": body.asset_id,
            "source_sha256": measurement["source_sha256"],
            "registration_sha256": digest,
            "family": "ANGLE_BRACKET_L",
            "parent_candidate_id": None,
            "changed_parameters": {
                k: v
                for k, v in params.items()
                if abs(v - measurement["parameters"][k]) > 1e-8
            },
            "relocked_parameters": sorted(params),
        }
        return run_cad(pid, body.expected_revision, params, lineage)

    @app.post(
        "/api/v1/projects/{pid}/cad/build/general",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def build_general_candidate(
        pid: str, body: ApprovedGeneralArbitrary
    ) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            proposal = store.row(c, "proposals", body.proposal_id, pid)
            raw = store.read_checked(pid, proposal["relative_path"], proposal["sha256"])
            measurement = json.loads(raw)
            if measurement.get("family") != "GENERAL_ARBITRARY":
                raise Conflict("CAD_FAMILY_MISMATCH")
            asset = store.row(c, "assets", body.asset_id, pid)
            if asset["sha256"] != measurement["source_sha256"]:
                raise Conflict("SOURCE_HASH_CHANGED")
        raise HTTPException(
            422,
            detail={
                "code": "GENERAL_ARBITRARY_REQUIRES_SCAN_RECONSTRUCTION",
                "message": "Obecný tvar nelze postavit jen z rozměrů obálky. Použijte automatickou rekonstrukci skenu; vznikne kandidát ke kontrole.",
            },
        )

    @app.post(
        "/api/v1/projects/{pid}/cad/build/parametric-family",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def build_parametric_family(
        pid: str, body: ApprovedParametricFamily
    ) -> dict[str, Any]:
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            proposal = store.row(c, "proposals", body.proposal_id, pid)
            if proposal["asset_id"] != body.asset_id:
                raise Conflict("PROPOSAL_ASSET_MISMATCH")
            measurement = json.loads(
                store.read_checked(pid, proposal["relative_path"], proposal["sha256"])
            )
            cad_ir = measurement.get("cad_ir")
            if measurement.get("family") != body.family:
                raise Conflict("CAD_FAMILY_MISMATCH")
            if (
                not isinstance(cad_ir, dict)
                or cad_ir.get("family") != body.family
                or not family_parameters_match(
                    body.family, cad_ir.get("parameters"), cad_ir=True
                )
            ):
                raise Conflict("CAD_PROPOSAL_IR_INVALID")
            asset = store.row(c, "assets", body.asset_id, pid)
            if asset["sha256"] != proposal["source_sha256"]:
                raise Conflict("SOURCE_HASH_CHANGED")
            cal = c.execute(
                "SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if cal is None:
                raise Conflict("CALIBRATION_REQUIRED")
            _, registration_sha256 = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], float(cal["scale"])
            )
            if measurement.get("registration_sha256") != registration_sha256:
                raise Conflict("CAD_PROPOSAL_FRAME_CHANGED")
        params = measurement.get("parameters", {})
        lineage = {
            "proposal_id": body.proposal_id,
            "proposal_sha256": proposal["sha256"],
            "source_asset_id": body.asset_id,
            "source_sha256": proposal["source_sha256"],
            "registration_sha256": registration_sha256,
            "family": body.family,
            "parent_candidate_id": None,
            "changed_parameters": {},
            "relocked_parameters": sorted(cad_ir["parameters"]),
        }
        return run_cad(pid, body.expected_revision, params, lineage, cad_ir=cad_ir)

    @app.post(
        "/api/v1/projects/{pid}/smart-gpu/reconstruct",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def smart_gpu_reconstruct(
        pid: str, body: SmartGpuReconstructRequest
    ) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            asset = store.row(c, "assets", body.asset_id, pid)
            cal = c.execute(
                "SELECT scale,reference_id FROM calibrations WHERE asset_id=?",
                (body.asset_id,),
            ).fetchone()
            if not cal:
                raise Conflict("CALIBRATION_REQUIRED")
            if cal["reference_id"] == "CAD_EXPORT_MM":
                raise Conflict("DERIVED_SOURCE_NOT_PHYSICAL_SCAN")
            scale = float(cal["scale"])
            verified = store.read_checked(pid, asset["relative_path"], asset["sha256"])

        job_context = _RECONSTRUCTION_JOB_CONTEXT.get()
        candidate_id = (
            job_context.get("candidate_id") if job_context else None
        ) or ident("cad")
        temp_context = (
            nullcontext(job_context["directory"])
            if job_context
            else tempfile.TemporaryDirectory(prefix="smart-gpu-")
        )
        with temp_context as tmp:
            asset_path = Path(tmp) / ("source." + asset["kind"])
            if asset_path.is_symlink():
                raise Corrupt("RECONSTRUCTION_INPUT_PATH_UNSAFE")
            asset_path.write_bytes(verified)
            started = time.perf_counter()
            if SMART_RECONSTRUCTION_AVAILABLE:
                try:
                    # The lease is shared across Scan2CAD processes; external runtimes remain uncoordinated.
                    from .gpu_scheduler import GPUScheduler

                    with GPUScheduler.lease_vram(required_vram_mb=2048) as task_backend:
                        engine = _new_smart_gpu_engine()
                        stage = Path(tmp) / "out"
                        if job_context and stage.is_symlink():
                            raise Corrupt("RECONSTRUCTION_OUTPUT_PATH_UNSAFE")
                        engine_options: ReconstructionEngineOptions = {}
                        if job_context:
                            from .reconstruction_checkpoints import (
                                ReconstructionCheckpointStore,
                            )

                            checkpoint_dir = Path(tmp) / "checkpoints"
                            checkpoint_store = ReconstructionCheckpointStore(
                                checkpoint_dir,
                                source_sha256=asset["sha256"],
                                parameters={
                                    "scale_mm": scale,
                                    "enable_design_intent": body.enable_design_intent,
                                    "dist_thresh_mm": 0.4,
                                },
                            )

                            def report_progress(event: dict[str, Any]) -> None:
                                stop_now = None
                                with store.transaction() as progress_connection:
                                    workflow = progress_connection.execute(
                                        "SELECT payload,status FROM workflows WHERE id=? AND project_id=?",
                                        (job_context["workflow_id"], pid),
                                    ).fetchone()
                                    if not workflow:
                                        raise Conflict("RECONSTRUCTION_JOB_NOT_FOUND")
                                    progress_payload = json.loads(workflow["payload"])
                                    progress_payload["progress"] = event
                                    if event.get("type") == "STAGE_COMPLETED":
                                        progress_payload["last_saved_stage"] = (
                                            event.get("stage")
                                        )
                                    pause_requested = bool(
                                        progress_payload.get("pause_requested")
                                    )
                                    cancel_requested = bool(
                                        progress_payload.get("cancel_requested")
                                    )
                                    progress_connection.execute(
                                        "UPDATE workflows SET current_step=?,payload=?,updated_at=? WHERE id=?",
                                        (
                                            event.get("stage"),
                                            json.dumps(
                                                progress_payload, sort_keys=True
                                            ),
                                            utc(),
                                            job_context["workflow_id"],
                                        ),
                                    )
                                    store.event(
                                        progress_connection,
                                        pid,
                                        "RECONSTRUCTION_PROGRESS",
                                        {
                                            "workflow_id": job_context["workflow_id"],
                                            **event,
                                        },
                                    )
                                    if (
                                        pause_requested or cancel_requested
                                    ) and event.get("type") in (
                                        "STAGE_STARTED",
                                        "STAGE_COMPLETED",
                                    ):
                                        status = (
                                            "CANCELLED"
                                            if cancel_requested
                                            else "PAUSED"
                                        )
                                        progress_payload.pop(
                                            "cancel_requested"
                                            if cancel_requested
                                            else "pause_requested",
                                            None,
                                        )
                                        progress_connection.execute(
                                            "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                                            (
                                                status,
                                                json.dumps(
                                                    progress_payload, sort_keys=True
                                                ),
                                                utc(),
                                                job_context["workflow_id"],
                                            ),
                                        )
                                        store.event(
                                            progress_connection,
                                            pid,
                                            "RECONSTRUCTION_" + status,
                                            {
                                                "workflow_id": job_context[
                                                    "workflow_id"
                                                ],
                                                "last_saved_stage": progress_payload.get(
                                                    "last_saved_stage"
                                                ),
                                            },
                                        )
                                        stop_now = status
                                if stop_now == "PAUSED":
                                    raise ReconstructionPauseRequested()
                                if stop_now == "CANCELLED":
                                    raise ReconstructionCancelRequested()

                            def control_callback() -> None:
                                with store.connect() as control_connection:
                                    workflow = control_connection.execute(
                                        "SELECT status FROM workflows WHERE id=? AND project_id=?",
                                        (job_context["workflow_id"], pid),
                                    ).fetchone()
                                if not workflow:
                                    raise Conflict("RECONSTRUCTION_JOB_NOT_FOUND")
                                if workflow["status"] == "PAUSE_REQUESTED":
                                    raise ReconstructionPauseRequested()
                                if workflow["status"] == "CANCEL_REQUESTED":
                                    raise ReconstructionCancelRequested()

                            engine_options = {
                                "checkpoint_store": checkpoint_store,
                                "progress_callback": report_progress,
                                "control_callback": control_callback,
                            }
                        res = engine.process_and_reconstruct(
                            asset_path,
                            stage,
                            scale_mm=scale,
                            enable_design_intent=body.enable_design_intent,
                            **engine_options,
                        )
                        if isinstance(res, dict):
                            execution_doc = res.get("execution")
                            if isinstance(execution_doc, dict):
                                execution_doc["scheduler_admission_backend"] = (
                                    task_backend
                                )
                except ModuleNotFoundError as exc:
                    if exc.name != "torch" or not CAD_RECONSTRUCTION_AVAILABLE:
                        raise
                    stage = Path(tmp) / "open-draft"
                    from .general_reconstruction import prepare_open_surface_draft

                    draft = prepare_open_surface_draft(
                        verified, asset["kind"], scale, stage
                    )
                    res = {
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
                        "review_only_candidate": draft.get("review_only_candidate"),
                        "planar_patch_aggregation": draft.get(
                            "planar_patch_aggregation"
                        ),
                        "mesh_preprocessing": draft.get("mesh_preprocessing"),
                        "stage_timings_seconds": draft.get("stage_timings_seconds", {}),
                        "execution": {
                            "mode": "CPU_OPEN_SURFACE_FALLBACK",
                            "device": "CPU",
                            "fallback_reason": "SMART_GPU_DEPENDENCY_MISSING",
                        },
                    }
            elif CAD_RECONSTRUCTION_AVAILABLE:
                from .general_reconstruction import reconstruct_arbitrary_scan

                stage = Path(tmp) / "cpu-reconstruction"
                from .reconstruction.errors import GeneralReconstructionError

                execution_fallback = {
                    "mode": "CPU_GENERAL_RECONSTRUCTION",
                    "device": "CPU",
                    "fallback_reason": "SMART_RECONSTRUCTION_UNAVAILABLE",
                }
                cpu_result = (job_context or {}).get("cpu_fallback_result")
                if cpu_result is not None:
                    output_name = (job_context or {}).get(
                        "cpu_fallback_output", "cpu-reconstruction"
                    )
                    if output_name not in {"cpu-reconstruction", "open-draft"}:
                        raise Corrupt("RECONSTRUCTION_OUTPUT_PATH_UNSAFE")
                    stage = Path(tmp) / output_name
                if job_context and stage.is_symlink():
                    raise Corrupt("RECONSTRUCTION_OUTPUT_PATH_UNSAFE")
                if cpu_result is None:
                    if job_context:
                        from .reconstruction_checkpoints import (
                            ReconstructionCheckpointStore,
                        )

                        cpu_checkpoint_store = ReconstructionCheckpointStore(
                            Path(tmp) / "cpu-open-checkpoints",
                            source_sha256=asset["sha256"],
                            parameters={
                                "kind": asset["kind"],
                                "scale_mm": scale,
                                "path": "cpu_open_surface",
                            },
                        )
                        cpu_general_checkpoint_store = ReconstructionCheckpointStore(
                            Path(tmp) / "cpu-general-checkpoints",
                            source_sha256=asset["sha256"],
                            parameters={
                                "kind": asset["kind"],
                                "scale_mm": scale,
                                "path": "cpu_general_reconstruction",
                            },
                        )
                        progress_event = {
                            "type": "STAGE_STARTED",
                            "stage": "cpu_general_reconstruction",
                            "completed_stages": 0,
                            "total_stages": 4,
                        }
                        with store.transaction() as progress_connection:
                            workflow = progress_connection.execute(
                                "SELECT payload FROM workflows WHERE id=? AND project_id=?",
                                (job_context["workflow_id"], pid),
                            ).fetchone()
                            if not workflow:
                                raise Conflict("RECONSTRUCTION_JOB_NOT_FOUND")
                            progress_payload = json.loads(workflow["payload"])
                            progress_payload["progress"] = progress_event
                            progress_connection.execute(
                                "UPDATE workflows SET current_step=?,payload=?,updated_at=? WHERE id=?",
                                (
                                    "cpu_general_reconstruction",
                                    json.dumps(progress_payload, sort_keys=True),
                                    utc(),
                                    job_context["workflow_id"],
                                ),
                            )
                            store.event(
                                progress_connection,
                                pid,
                                "RECONSTRUCTION_PROGRESS",
                                {
                                    "workflow_id": job_context["workflow_id"],
                                    **progress_event,
                                },
                            )

                        def report_cpu_progress(event: dict[str, Any]) -> None:
                            stop_now = None
                            with store.transaction() as progress_connection:
                                workflow = progress_connection.execute(
                                    "SELECT payload FROM workflows WHERE id=? AND project_id=?",
                                    (job_context["workflow_id"], pid),
                                ).fetchone()
                                if not workflow:
                                    raise Conflict("RECONSTRUCTION_JOB_NOT_FOUND")
                                progress_payload = json.loads(workflow["payload"])
                                progress_payload["progress"] = event
                                if event.get("type") == "STAGE_COMPLETED":
                                    progress_payload["last_saved_stage"] = event.get(
                                        "stage"
                                    )
                                pause_requested = bool(
                                    progress_payload.get("pause_requested")
                                )
                                cancel_requested = bool(
                                    progress_payload.get("cancel_requested")
                                )
                                progress_connection.execute(
                                    "UPDATE workflows SET current_step=?,payload=?,updated_at=? WHERE id=?",
                                    (
                                        event.get("stage"),
                                        json.dumps(progress_payload, sort_keys=True),
                                        utc(),
                                        job_context["workflow_id"],
                                    ),
                                )
                                store.event(
                                    progress_connection,
                                    pid,
                                    "RECONSTRUCTION_PROGRESS",
                                    {
                                        "workflow_id": job_context["workflow_id"],
                                        **event,
                                    },
                                )
                                if (pause_requested or cancel_requested) and event.get(
                                    "type"
                                ) == "STAGE_COMPLETED":
                                    status = (
                                        "CANCELLED" if cancel_requested else "PAUSED"
                                    )
                                    progress_payload.pop(
                                        "cancel_requested"
                                        if cancel_requested
                                        else "pause_requested",
                                        None,
                                    )
                                    progress_connection.execute(
                                        "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                                        (
                                            status,
                                            json.dumps(
                                                progress_payload, sort_keys=True
                                            ),
                                            utc(),
                                            job_context["workflow_id"],
                                        ),
                                    )
                                    store.event(
                                        progress_connection,
                                        pid,
                                        "RECONSTRUCTION_" + status,
                                        {
                                            "workflow_id": job_context["workflow_id"],
                                            "last_saved_stage": progress_payload.get(
                                                "last_saved_stage"
                                            ),
                                        },
                                    )
                                    stop_now = status
                            if stop_now == "PAUSED":
                                raise ReconstructionPauseRequested()
                            if stop_now == "CANCELLED":
                                raise ReconstructionCancelRequested()

                    # shortcut: pause waits for the current CPU phase boundary; add intra-phase checks if measured latency warrants them.
                    try:
                        # Open meshes are observations, not solids. Route them through
                        # the source-preserving surface path before general fitting can
                        # close a boundary or present an invented volume as valid CAD.
                        from .general_reconstruction import prepare_open_surface_draft

                        open_draft_stage = Path(tmp) / "open-draft"
                        if job_context and open_draft_stage.is_symlink():
                            raise Corrupt("RECONSTRUCTION_OUTPUT_PATH_UNSAFE")
                        try:
                            closed_mesh_checkpoint = (
                                Path(tmp)
                                / "cpu-general-checkpoints"
                                / "mesh_prepared.s2ccp"
                            )
                            if job_context and closed_mesh_checkpoint.is_file():
                                draft = None
                            else:
                                draft = prepare_open_surface_draft(
                                    verified,
                                    asset["kind"],
                                    scale,
                                    open_draft_stage,
                                    checkpoint_store=(
                                        cpu_checkpoint_store if job_context else None
                                    ),
                                    progress_callback=(
                                        report_cpu_progress if job_context else None
                                    ),
                                )
                        except GeneralReconstructionError as preflight_error:
                            if str(preflight_error) not in {
                                "SOURCE_NOT_OPEN_SURFACE",
                                "TOPOLOGY_REQUIRED",
                            }:
                                raise
                            draft = None
                        if draft is not None:
                            stage = open_draft_stage
                            cpu_result = {
                                "status": "OPEN_SURFACE_DRAFT",
                                "metrology": {},
                                "unknown_regions": draft["unknown_regions"],
                                "observed_open_boundaries": draft.get(
                                    "observed_open_boundaries", []
                                ),
                                "surface_representation": draft.get(
                                    "surface_representation"
                                ),
                                "simplification_deviation": draft.get(
                                    "simplification_deviation"
                                ),
                                "simplification_face_budget": draft.get(
                                    "simplification_face_budget"
                                ),
                                "review_only_candidate": draft.get(
                                    "review_only_candidate"
                                ),
                                "planar_patch_aggregation": draft.get(
                                    "planar_patch_aggregation"
                                ),
                                "mesh_preprocessing": draft.get("mesh_preprocessing"),
                                "stage_timings_seconds": draft.get(
                                    "stage_timings_seconds", {}
                                ),
                                "execution": {
                                    "mode": "CPU_OPEN_SURFACE_FALLBACK",
                                    "device": "CPU",
                                    "fallback_reason": "OPEN_SURFACE_REQUIRES_REVIEW",
                                },
                            }
                        else:
                            cpu_result = reconstruct_arbitrary_scan(
                                asset_path,
                                stage,
                                scale_mm=scale,
                                checkpoint_store=(
                                    cpu_general_checkpoint_store if job_context else None
                                ),
                                progress_callback=(
                                    report_cpu_progress if job_context else None
                                ),
                            )
                    except GeneralReconstructionError as exc:
                        code = str(exc)
                        error_details = getattr(exc, "details", {})
                        surface_report = error_details.get("surface_reconstruction", {})
                        partial_surface = (
                            code.startswith("POINT_CLOUD_PARTIAL_OPEN_SURFACE:")
                            and surface_report.get("status") == "PARTIAL_OPEN_SURFACE"
                        )
                        point_cloud_failure = (
                            code.startswith("POINT_CLOUD_TOPOLOGY_REQUIRED:")
                            or partial_surface
                        )
                        res = {
                            "status": "PARTIAL_OPEN_SURFACE"
                            if partial_surface
                            else "SURFACE_TOPOLOGY_REQUIRED"
                            if "TOPOLOGY_REQUIRED" in code
                            else "INVALID_GEOMETRY",
                            "reason_code": code,
                            "surface_topology": error_details,
                            "surface_reconstruction": surface_report
                            if partial_surface
                            else None,
                            "message": (
                                "Povrch nebylo možné bezpečně sestavit. Zachoval jsem sken a nevytvořil CAD; nepozorované oblasti zůstávají neznámé."
                                if partial_surface
                                else "Z bodů nelze bezpečně určit souvislou plochu. Návrh jsem zastavil, abych nevytvořil falešnou geometrii."
                                if point_cloud_failure
                                else "Některé hrany spojují tři nebo více trojúhelníků. Opravu proto zastavuji."
                                if code == "NONMANIFOLD_MESH"
                                else code
                            ),
                            "next_step": (
                                "Přidejte další překrývající se sken nebo dodejte ověřenou povrchovou síť."
                                if partial_surface
                                else "Přidejte další sken stejného dílu z jiné strany nebo sken s vytvořenou povrchovou sítí."
                                if point_cloud_failure
                                else "Dodejte čistší sken těchto míst nebo opravte zdrojovou síť."
                                if code == "NONMANIFOLD_MESH"
                                else None
                            ),
                            "clarifying_question": (
                                "Můžete dodat překrývající se sken nebo ověřenou síť, abychom určili pozorované plochy?"
                                if partial_surface
                                else "Můžete přidat další sken z jiné strany, aby šlo ověřit, které plochy dílu jsou skutečně zachycené?"
                                if point_cloud_failure
                                else None
                            ),
                            "execution": execution_fallback,
                        }
                    if cpu_result is not None and job_context:
                        saved_result = json.loads(
                            json.dumps(cpu_result, sort_keys=True)
                        )
                        stop_now = None
                        with store.transaction() as progress_connection:
                            workflow = progress_connection.execute(
                                "SELECT payload FROM workflows WHERE id=? AND project_id=?",
                                (job_context["workflow_id"], pid),
                            ).fetchone()
                            if not workflow:
                                raise Conflict("RECONSTRUCTION_JOB_NOT_FOUND")
                            progress_payload = json.loads(workflow["payload"])
                            progress_payload["cpu_fallback_result"] = saved_result
                            progress_payload["cpu_fallback_output"] = stage.name
                            progress_payload["last_saved_stage"] = (
                                "cpu_general_reconstruction"
                            )
                            progress_event = {
                                "type": "STAGE_COMPLETED",
                                "stage": "cpu_general_reconstruction",
                                "completed_stages": 4,
                                "total_stages": 4,
                            }
                            progress_payload["progress"] = progress_event
                            pause_requested = bool(
                                progress_payload.get("pause_requested")
                            )
                            cancel_requested = bool(
                                progress_payload.get("cancel_requested")
                            )
                            progress_connection.execute(
                                "UPDATE workflows SET current_step=?,payload=?,updated_at=? WHERE id=?",
                                (
                                    "cpu_general_reconstruction",
                                    json.dumps(progress_payload, sort_keys=True),
                                    utc(),
                                    job_context["workflow_id"],
                                ),
                            )
                            store.event(
                                progress_connection,
                                pid,
                                "RECONSTRUCTION_PROGRESS",
                                {
                                    "workflow_id": job_context["workflow_id"],
                                    **progress_event,
                                },
                            )
                            if pause_requested or cancel_requested:
                                stop_now = "CANCELLED" if cancel_requested else "PAUSED"
                                progress_payload.pop(
                                    "cancel_requested"
                                    if cancel_requested
                                    else "pause_requested",
                                    None,
                                )
                                progress_connection.execute(
                                    "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                                    (
                                        stop_now,
                                        json.dumps(progress_payload, sort_keys=True),
                                        utc(),
                                        job_context["workflow_id"],
                                    ),
                                )
                                store.event(
                                    progress_connection,
                                    pid,
                                    "RECONSTRUCTION_" + stop_now,
                                    {
                                        "workflow_id": job_context["workflow_id"],
                                        "last_saved_stage": progress_payload.get(
                                            "last_saved_stage"
                                        ),
                                    },
                                )
                        if stop_now == "PAUSED":
                            raise ReconstructionPauseRequested()
                        if stop_now == "CANCELLED":
                            raise ReconstructionCancelRequested()
                if cpu_result is not None:
                    if cpu_result.get("status") == "OPEN_SURFACE_DRAFT":
                        res = cpu_result
                    else:
                        status = (
                            "OPEN_SURFACE_DRAFT"
                            if cpu_result.get("status") == "SUCCESS"
                            and cpu_result.get("candidate_kind") == "OPEN_SURFACE"
                            else cpu_result.get("status")
                        )
                        res = {
                            **cpu_result,
                            "status": status,
                            "metrology": {},
                            "execution": execution_fallback,
                        }
            else:
                raise HTTPException(
                    status_code=503, detail="CAD_RECONSTRUCTION_UNAVAILABLE"
                )
            execution = res.get("execution") or {
                "mode": "SMART_GPU_RECONSTRUCTION"
                if SMART_GPU_RECONSTRUCTION_AVAILABLE
                else "SMART_CPU_RECONSTRUCTION",
                "device": "CUDA" if SMART_GPU_RECONSTRUCTION_AVAILABLE else "CPU",
                "fallback_reason": None,
            }
            execution = {
                **execution,
                "duration_seconds": round(
                    float(
                        res.get("execution_time_seconds")
                        or time.perf_counter() - started
                    ),
                    3,
                ),
            }
            res["execution"] = execution
            source_validation = source_validation_summary(res)
            if res.get("status") in {"OPEN_SURFACE", "INVALID_GEOMETRY"}:
                from .general_reconstruction import (
                    prepare_open_surface_draft,
                )
                from .reconstruction.errors import GeneralReconstructionError

                try:
                    stage = Path(tmp) / "open-draft"
                    draft = prepare_open_surface_draft(
                        verified, asset["kind"], scale, stage
                    )
                    res = {
                        "status": "OPEN_SURFACE_DRAFT",
                        "source_validation": source_validation,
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
                        "review_only_candidate": draft.get("review_only_candidate"),
                        "planar_patch_aggregation": draft.get(
                            "planar_patch_aggregation"
                        ),
                        "mesh_preprocessing": draft.get("mesh_preprocessing"),
                        "stage_timings_seconds": draft.get("stage_timings_seconds", {}),
                        "execution": {
                            "mode": "CPU_OPEN_SURFACE_FALLBACK",
                            "device": "CPU",
                            "fallback_reason": "OPEN_SURFACE_REQUIRES_REVIEW",
                        },
                    }
                except GeneralReconstructionError:
                    stage = Path(tmp) / "out"
            if res.get("status") in {
                "OPEN_SURFACE",
                "INVALID_GEOMETRY",
                "SURFACE_TOPOLOGY_REQUIRED",
                "PARTIAL_OPEN_SURFACE",
                "REVIEW_REQUIRED",
            }:
                with store.connect() as c:
                    store.check(c, pid, body.expected_revision)
                report_path = stage / "validation.json"
                report = (
                    json.loads(report_path.read_text(encoding="utf-8"))
                    if report_path.is_file()
                    else {}
                )
                detail = {
                    "code": res["status"],
                    "scale_mm_per_source_unit": scale,
                }
                if res["status"] == "REVIEW_REQUIRED":
                    detail["code"] = res.get("reason_code") or res["status"]
                surface_topology = report.get("surface_topology") or res.get(
                    "surface_topology"
                )
                if surface_topology:
                    detail["surface_topology"] = surface_topology
                for key in (
                    "reason_code",
                    "validation_reason",
                    "validation_status",
                    "message",
                    "next_step",
                    "clarifying_question",
                    "question",
                    "maximum_faces",
                ):
                    if res.get(key):
                        detail[key] = res[key]
                raise HTTPException(status_code=422, detail=detail)
            names = [
                "model.step",
                "model.stl",
                "model.cad.json",
                "model.py",
                "validation.json",
            ]
            review_preview = stage / "review_only_best_effort.ply"
            if review_preview.is_file():
                names.append(review_preview.name)
            blobs = {name: (stage / name).read_bytes() for name in names}
            try:
                candidate_family = json.loads(blobs["model.cad.json"]).get("family")
            except (ValueError, TypeError, AttributeError) as exc:
                raise HTTPException(
                    status_code=502, detail={"code": "CAD_IR_INVALID"}
                ) from exc
            if not isinstance(candidate_family, str) or not candidate_family:
                raise HTTPException(
                    status_code=502, detail={"code": "CAD_IR_FAMILY_MISSING"}
                )
            candidate_validation = json.loads(blobs["validation.json"])
            candidate_sha256 = hashlib.sha256(blobs["model.step"]).hexdigest()
            reported_surface = (
                res.get("status") == "OPEN_SURFACE_DRAFT"
                or res.get("candidate_kind") == "OPEN_SURFACE"
                or candidate_validation.get("candidate_kind") == "OPEN_SURFACE"
                or candidate_validation.get("surface_representation") == "OPEN_SURFACE"
            )
            result_assessment = build_reconstruction_assessment_from_validation(
                candidate_validation,
                source_asset_id=body.asset_id,
                source_sha256=asset["sha256"],
                candidate_id=candidate_id,
                candidate_sha256=candidate_sha256,
                reported_surface=reported_surface,
            )
            if (stage / "deviation_report.json").is_file():
                blobs["deviation_report.json"] = (
                    stage / "deviation_report.json"
                ).read_bytes()
            if (stage / "deviation_heatmap.ply").is_file():
                blobs["deviation_heatmap.ply"] = (
                    stage / "deviation_heatmap.ply"
                ).read_bytes()

            lineage_doc = {
                "candidate_id": candidate_id,
                "status": "CANDIDATE_REQUIRES_REVIEW",
                "schema_version": 1,
                "runtime_identity": _API_RUNTIME_IDENTITY,
                "result_assessment": result_assessment,
                "engine": (
                    "CPU_GENERAL_RECONSTRUCTION_V1"
                    if execution["mode"] == "CPU_GENERAL_RECONSTRUCTION"
                    else (
                        "VERIFIED_SOURCE_OPEN_SURFACE"
                        if res.get("status") == "OPEN_SURFACE_DRAFT"
                        else "SMART_GPU_ENGINE_V1"
                    )
                ),
                "execution": execution,
                "source_validation": res.get("source_validation"),
                "source_asset_id": body.asset_id,
                "source_sha256": asset["sha256"],
                "family": candidate_family,
                "surface_representation": res.get("surface_representation")
                or candidate_validation.get("surface_representation"),
                "review_only_candidate": res.get("review_only_candidate")
                or candidate_validation.get("review_only_candidate"),
                "primitives_detected_count": len(res.get("primitives", [])),
                "metrology": res.get("metrology", {}),
                "unknown_regions": res.get("unknown_regions", []),
                "observed_open_boundaries": res.get("observed_open_boundaries")
                or candidate_validation.get("observed_open_boundaries", []),
                "simplification_deviation": res.get("simplification_deviation"),
                "simplification_face_budget": res.get("simplification_face_budget"),
                "planar_patch_aggregation": res.get("planar_patch_aggregation")
                or candidate_validation.get("planar_patch_aggregation"),
                "mesh_preprocessing": res.get("mesh_preprocessing")
                or candidate_validation.get("mesh_preprocessing"),
                "stage_timings_seconds": res.get("stage_timings_seconds")
                or candidate_validation.get("stage_timings_seconds", {}),
            }
            blobs["lineage.json"] = (json.dumps(lineage_doc, indent=2) + "\n").encode()

            with store.transaction() as c:
                store.check(c, pid, body.expected_revision)
                if job_context:
                    job = c.execute(
                        "SELECT status FROM workflows WHERE id=? AND project_id=?",
                        (job_context["workflow_id"], pid),
                    ).fetchone()
                    if not job or job["status"] in ("CANCEL_REQUESTED", "CANCELLED"):
                        raise ReconstructionCancelRequested()
                    if job["status"] in ("PAUSE_REQUESTED", "PAUSED", "INTERRUPTED"):
                        raise ReconstructionPauseRequested()
                    if job["status"] != "RUNNING":
                        raise Conflict("RECONSTRUCTION_JOB_NOT_RUNNING")
                for name, data in blobs.items():
                    rel = f"cad/{candidate_id}/{name}"
                    h = store.publish(pid, rel, data)
                    c.execute(
                        "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                        (ident("artifact"), pid, candidate_id, name, rel, h, utc()),
                    )
                revision = store.bump(c, pid, body.expected_revision)
                store.event(
                    c,
                    pid,
                    "SMART_GPU_CAD_BUILT",
                    {"candidate_id": candidate_id, "metrology": res.get("metrology")},
                )

        with store.connect() as c:
            kinds, docs = candidate_documents(c, pid, candidate_id)
        return {
            "candidate_id": candidate_id,
            "revision": revision,
            "status": docs["lineage.json"]["status"],
            "result_assessment": docs["lineage.json"]["result_assessment"],
            "validation": docs["validation.json"],
            "source_validation": docs["lineage.json"].get("source_validation"),
            "artifacts": {
                k: {
                    "id": r["id"],
                    "sha256": r["sha256"],
                    "url": f"/api/v1/projects/{pid}/artifacts/{r['id']}",
                }
                for k, r in kinds.items()
            },
            "metrology": res.get("metrology"),
            "surface_representation": res.get("surface_representation")
            or candidate_validation.get("surface_representation"),
            "review_only_candidate": res.get("review_only_candidate")
            or candidate_validation.get("review_only_candidate"),
            "simplification_deviation": res.get("simplification_deviation"),
            "simplification_face_budget": res.get("simplification_face_budget"),
            "planar_patch_aggregation": res.get("planar_patch_aggregation")
            or candidate_validation.get("planar_patch_aggregation"),
            "mesh_preprocessing": res.get("mesh_preprocessing")
            or candidate_validation.get("mesh_preprocessing"),
            "stage_timings_seconds": res.get("stage_timings_seconds")
            or candidate_validation.get("stage_timings_seconds", {}),
            "execution": execution,
        }

    @app.get(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def candidate_detail(pid: str, candidate_id: str) -> dict[str, Any]:
        from .candidate_change import CandidateChangeService

        with store.connect() as c:
            project = store.project(c, pid)
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
            source_asset = c.execute(
                "SELECT original_name FROM assets WHERE id=? AND project_id=?",
                (docs["lineage.json"].get("source_asset_id"), pid),
            ).fetchone()
        raw_parameters = docs["model.cad.json"].get("parameters", {})
        parameter_values = {}
        if isinstance(raw_parameters, dict):
            for key, value in raw_parameters.items():
                try:
                    parameter_values[key] = CandidateChangeService._decode_parameter(value)
                except ValueError:
                    # General reconstruction parameters may be descriptive geometry metadata.
                    continue
        return {
            "candidate_id": candidate_id,
            "revision": project["revision"],
            "source_asset_name": source_asset["original_name"] if source_asset else None,
            "lineage": docs["lineage.json"],
            "cad_ir": docs["model.cad.json"],
            "parameter_values": parameter_values,
            "validation": docs["validation.json"],
            "artifacts": {
                k: {
                    "id": r["id"],
                    "sha256": r["sha256"],
                    "url": f"/api/v1/projects/{pid}/artifacts/{r['id']}",
                }
                for k, r in kinds.items()
            },
        }

    @app.get(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}/validate",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def candidate_validate(pid: str, candidate_id: str) -> dict[str, Any]:
        with store.connect() as c:
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
        validation = validate_candidate_geometry(store, pid, candidate_id)
        return candidate_validation_response(
            store,
            pid,
            candidate_id,
            validation,
            candidate_sha256=kinds["model.step"]["sha256"],
            lineage=docs["lineage.json"],
        )

    @app.post(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}/confirm",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def candidate_confirm(
        pid: str, candidate_id: str, body: ConfirmCandidate
    ) -> dict[str, Any]:
        return confirm_candidate(
            store,
            pid,
            candidate_id,
            expected_revision=body.expected_revision,
            candidate_sha256=body.candidate_sha256,
        )

    @app.post(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}/rebuild",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def rebuild(
        pid: str, candidate_id: str, body: RebuildPlate
    ) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            kinds, docs = candidate_documents(c, pid, candidate_id)
            ir = docs["model.cad.json"]
            previous = docs["lineage.json"]
            proposal = store.row(c, "proposals", previous["proposal_id"], pid)
            if proposal["sha256"] != previous["proposal_sha256"]:
                raise Conflict("CAD_PROPOSAL_STALE")
            asset = store.row(c, "assets", previous["source_asset_id"], pid)
            if asset["sha256"] != previous["source_sha256"]:
                raise Conflict("SOURCE_HASH_CHANGED")
            cal = c.execute(
                "SELECT scale FROM calibrations WHERE asset_id=?",
                (previous["source_asset_id"],),
            ).fetchone()
            active = registered_document(
                store,
                c,
                pid,
                previous["source_asset_id"],
                asset["sha256"],
                float(cal["scale"]),
            )[1]
            if previous.get("registration_sha256") != active:
                raise Conflict("CAD_PROPOSAL_FRAME_STALE")
        prev_params = ir.get("parameters", {})
        family = ir["family"]
        allowed = (
            BRACKET_PARAMETER_NAMES
            if family == "ANGLE_BRACKET_L"
            else (
                SLEEVE_PARAMETER_NAMES
                if family == "COAXIAL_THROUGH_BORE_SLEEVE"
                else PLATE_PARAMETER_NAMES
            )
        )
        if (
            family
            not in (
                "PLATE_FOUR_HOLES",
                "COAXIAL_THROUGH_BORE_SLEEVE",
                "ANGLE_BRACKET_L",
            )
            or set(prev_params) != allowed
        ):
            raise Corrupt("CAD_IR_PARAMETER_MISMATCH")
        if set(body.changes) - allowed or set(body.unlock_parameters) - allowed:
            raise Conflict("REBUILD_FAMILY_PARAMETER_MISMATCH")
        values = {k: v["value"] for k, v in prev_params.items()}
        if any(
            not isinstance(v, (float, int)) or not 0 < v <= 10_000
            for v in values.values()
        ):
            raise Corrupt("INVALID_STORED_CAD_PARAMETERS")
        changes = {k: v for k, v in body.changes.items() if abs(v - values[k]) > 1e-8}
        if not changes:
            raise Conflict("NO_PARAMETER_CHANGE")
        # Editing a locked dimension requires an explicit unlock decision.
        locked = {k for k in changes if prev_params[k].get("locked")}
        if set(body.unlock_parameters) != locked:
            raise Conflict("LOCKED_PARAMETERS_REQUIRE_EXPLICIT_UNLOCK")
        updated = {**values, **changes}
        lineage = {
            "proposal_id": previous["proposal_id"],
            "proposal_sha256": previous["proposal_sha256"],
            "source_asset_id": previous["source_asset_id"],
            "source_sha256": previous["source_sha256"],
            "registration_sha256": previous.get("registration_sha256"),
            "parent_candidate_id": candidate_id,
            "family": family,
            "parent_lineage_sha256": kinds["lineage.json"]["sha256"],
            "changed_parameters": changes,
            "relocked_parameters": sorted(updated),
        }
        return run_cad(pid, body.expected_revision, updated, lineage)

    @app.get("/api/v1/projects/{pid}/artifacts/{aid}", dependencies=[Depends(auth)])
    def artifact(pid: str, aid: str) -> Response:
        with store.connect() as c:
            row = store.row(c, "artifacts", aid, pid)
        content = store.read_checked(pid, row["relative_path"], row["sha256"])
        # Serve exactly the checked snapshot, never reopen a mutable path after
        # the hash check (TOCTOU). Sizes are bounded by the worker protocol.
        mime = "application/octet-stream"
        if row["kind"].endswith(".json"):
            mime = "application/json"
        elif row["kind"].endswith(".py"):
            mime = "text/x-python"
        return Response(
            content=content,
            media_type=mime,
            headers={
                "X-Content-SHA256": row["sha256"],
                "Content-Disposition": f'attachment; filename="{row["kind"]}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/v1/projects/{pid}/cad/candidates/{cid}/artifacts/{kind}", dependencies=[Depends(auth)])
    def candidate_artifact(pid: str, cid: str, kind: str) -> Response:
        with store.connect() as c:
            store.project(c, pid)
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind=?",
                (pid, cid, kind),
            ).fetchone()
            if row is None:
                raise HTTPException(404, detail={"code": "CANDIDATE_ARTIFACT_NOT_FOUND"})
            content = store.read_checked(pid, row["relative_path"], row["sha256"])
        return Response(
            content=content,
            media_type="application/octet-stream",
            headers={
                "X-Content-SHA256": row["sha256"],
                "Content-Disposition": f'attachment; filename="{kind}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/v1/projects/{pid}/cad/candidates/{cid}/dxf", dependencies=[Depends(auth)])
    def export_candidate_dxf(pid: str, cid: str) -> Response:
        with store.connect() as c:
            store.project(c, pid)
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.cad.json'",
                (pid, cid),
            ).fetchone()
            if not row:
                raise HTTPException(404, detail={"code": "CAD_CANDIDATE_NOT_FOUND"})
            cad_raw = store.read_checked(pid, row["relative_path"], row["sha256"])
            try:
                cad_data = json.loads(cad_raw.decode("utf-8"))
            except Exception as err:
                raise HTTPException(
                    502, detail={"code": "CAD_IR_PARSE_ERROR", "message": str(err)}
                )

        from .dxf_exporter import export_cad_to_dxf, validate_cad_drawing_parameters

        family = cad_data.get("family")
        parameters = cad_data.get("parameters")
        if not isinstance(family, str) or not isinstance(parameters, dict) or not parameters:
            raise HTTPException(422, detail={"code": "CAD_PARAMETERS_UNAVAILABLE"})
        try:
            validate_cad_drawing_parameters(family, parameters)
        except ValueError as err:
            raise HTTPException(422, detail={"code": str(err)}) from err

        with tempfile.TemporaryDirectory(prefix="s2c-dxf-") as tmp:
            tmp_dxf = Path(tmp) / "drawing.dxf"
            export_cad_to_dxf(
                family,
                parameters,
                tmp_dxf,
            )
            dxf_bytes = tmp_dxf.read_bytes()

        return Response(
            content=dxf_bytes,
            media_type="application/dxf",
            headers={
                "Content-Disposition": 'attachment; filename="model.dxf"',
                "X-Content-SHA256": hashlib.sha256(dxf_bytes).hexdigest(),
                "Cache-Control": "no-store",
            },
        )

    @app.get(
        "/api/v1/projects/{pid}/cad/candidates/{cid}/drawing",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_technical_drawing(pid: str, cid: str) -> dict[str, Any]:
        with store.connect() as c:
            store.project(c, pid)
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.cad.json'",
                (pid, cid),
            ).fetchone()
            if not row:
                raise HTTPException(404, detail={"code": "CAD_CANDIDATE_NOT_FOUND"})
            cad_raw = store.read_checked(pid, row["relative_path"], row["sha256"])
            try:
                cad_data = json.loads(cad_raw.decode("utf-8"))
            except Exception as err:
                raise HTTPException(
                    502, detail={"code": "CAD_IR_PARSE_ERROR", "message": str(err)}
                )

        family = cad_data.get("family")
        parameters = cad_data.get("parameters")
        if not isinstance(family, str) or not isinstance(parameters, dict) or not parameters:
            raise HTTPException(422, detail={"code": "CAD_PARAMETERS_UNAVAILABLE"})
        if family not in {"PLATE_FOUR_HOLES", "COAXIAL_THROUGH_BORE_SLEEVE"}:
            raise HTTPException(422, detail={"code": "DRAWING_FAMILY_UNSUPPORTED"})
        from .dxf_exporter import validate_cad_drawing_parameters
        try:
            validate_cad_drawing_parameters(family, parameters)
        except ValueError as err:
            raise HTTPException(422, detail={"code": str(err)}) from err
        from .drawing_generator import TechnicalDrawingGenerator

        gen = TechnicalDrawingGenerator(
            cad_data,
            family=family,
            part_name=f"Project {pid}",
        )
        dwg = gen.generate_json_drawing()
        svg_content = gen.render_svg()
        dxf_content = gen.render_dxf()

        return {
            "status": "DRAWING_GENERATED",
            "project_id": pid,
            "drawing": dwg,
            "svg": svg_content,
            "dxf": dxf_content,
        }

    @app.get("/api/v1/projects/{pid}/cad/candidates/{cid}/drawing.svg", dependencies=[Depends(auth)])
    def export_candidate_drawing_svg(pid: str, cid: str) -> Response:
        with store.connect() as c:
            store.project(c, pid)
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='model.cad.json'",
                (pid, cid),
            ).fetchone()
            if not row:
                raise HTTPException(404, detail={"code": "CAD_CANDIDATE_NOT_FOUND"})
            cad_raw = store.read_checked(pid, row["relative_path"], row["sha256"])
            try:
                cad_data = json.loads(cad_raw.decode("utf-8"))
            except Exception as err:
                raise HTTPException(
                    502, detail={"code": "CAD_IR_PARSE_ERROR", "message": str(err)}
                )

        family = cad_data.get("family")
        parameters = cad_data.get("parameters")
        if not isinstance(family, str) or not isinstance(parameters, dict) or not parameters:
            raise HTTPException(422, detail={"code": "CAD_PARAMETERS_UNAVAILABLE"})
        if family not in {"PLATE_FOUR_HOLES", "COAXIAL_THROUGH_BORE_SLEEVE"}:
            raise HTTPException(422, detail={"code": "DRAWING_FAMILY_UNSUPPORTED"})
        from .dxf_exporter import validate_cad_drawing_parameters
        try:
            validate_cad_drawing_parameters(family, parameters)
        except ValueError as err:
            raise HTTPException(422, detail={"code": str(err)}) from err
        from .drawing_generator import TechnicalDrawingGenerator

        gen = TechnicalDrawingGenerator(
            cad_data,
            family=family,
            part_name=f"Project {pid}",
        )
        svg_content = gen.render_svg()

        return Response(
            content=svg_content.encode("utf-8"),
            media_type="image/svg+xml",
            headers={
                "Content-Disposition": f'inline; filename="drawing_{pid}.svg"',
                "Cache-Control": "no-store",
            },
        )

    @app.get(
        "/api/v1/projects/{pid}/cad/freecad-script",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_freecad_script(
        pid: str, candidate_id: str
    ) -> dict[str, Any]:
        with store.connect() as c:
            store.project(c, pid)
            try:
                _, docs = candidate_documents(c, pid, candidate_id)
            except KeyError as err:
                raise HTTPException(404, detail={"code": "CAD_CANDIDATE_NOT_FOUND"}) from err
            cad_data = docs["model.cad.json"]

        from .cad_bridge import FreeCadScriptBridge

        bridge = FreeCadScriptBridge(
            cad_data, family=cad_data.get("family", "")
        )
        try:
            script_code = bridge.generate_freecad_script(document_name=f"Project_{pid}")
        except ValueError as err:
            raise HTTPException(422, detail={"code": str(err)}) from err

        return {
            "status": "FREECAD_SCRIPT_GENERATED",
            "project_id": pid,
            "candidate_id": candidate_id,
            "filename": f"freecad_macro_{pid}.py",
            "script_code": script_code,
        }

    @app.get(
        "/api/v1/projects/{pid}/metrology/report",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_metrology_report(
        pid: str, candidate_id: str, tolerance_mm: float = 0.05
    ) -> dict[str, Any]:
        if not np.isfinite(tolerance_mm) or tolerance_mm <= 0 or tolerance_mm > 100:
            raise HTTPException(422, detail={"code": "INVALID_METROLOGY_TOLERANCE"})
        with store.connect() as c:
            store.project(c, pid)
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
        validation = docs["validation.json"]
        lineage = docs["lineage.json"]
        ready = (
            lineage.get("status") == "USER_CONFIRMED"
            and validation.get("status") == "VALID"
            and validation.get("is_valid") is True
            and validation.get("step_roundtrip_valid") is True
        )
        deviations = validation.get("surface_deviations_mm", []) if ready else []
        if not isinstance(deviations, list):
            raise Corrupt("CANDIDATE_METROLOGY_DATA_INVALID")

        from .metrology_report import MetrologyReportGenerator

        gen = MetrologyReportGenerator(
            part_name=f"Part {pid}",
            project_id=pid,
            tolerance_mm=tolerance_mm,
            candidate_sha256=kinds["model.step"]["sha256"],
            source_sha256=lineage.get("source_sha256", ""),
        )
        return gen.generate_report_json(deviations)

    @app.get(
        "/api/v1/projects/{pid}/metrology/report.html",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_metrology_report_html(
        pid: str, candidate_id: str, tolerance_mm: float = 0.05
    ) -> Response:
        if not np.isfinite(tolerance_mm) or tolerance_mm <= 0 or tolerance_mm > 100:
            raise HTTPException(422, detail={"code": "INVALID_METROLOGY_TOLERANCE"})
        with store.connect() as c:
            store.project(c, pid)
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
        validation = docs["validation.json"]
        lineage = docs["lineage.json"]
        ready = (
            lineage.get("status") == "USER_CONFIRMED"
            and validation.get("status") == "VALID"
            and validation.get("is_valid") is True
            and validation.get("step_roundtrip_valid") is True
        )
        deviations = validation.get("surface_deviations_mm", []) if ready else []
        if not isinstance(deviations, list):
            raise Corrupt("CANDIDATE_METROLOGY_DATA_INVALID")

        from .metrology_report import MetrologyReportGenerator

        gen = MetrologyReportGenerator(
            part_name=f"Part {pid}",
            project_id=pid,
            tolerance_mm=tolerance_mm,
            candidate_sha256=kinds["model.step"]["sha256"],
            source_sha256=lineage.get("source_sha256", ""),
        )
        html_content = gen.generate_report_html(deviations)
        return Response(
            content=html_content.encode("utf-8"),
            media_type="text/html",
            headers={
                "Content-Disposition": f'inline; filename="metrology_report_{pid}.html"',
                "Cache-Control": "no-store",
            },
        )

    def candidate_metrology_context(
        pid: str, candidate_id: str
    ) -> tuple[dict[str, Any], dict[str, Any], NDArray[np.float64]]:
        import io
        import trimesh
        from .frame_registration import transform_points

        with store.connect() as c:
            store.project(c, pid)
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
            lineage = docs["lineage.json"]
            asset_id = lineage.get("source_asset_id")
            asset = c.execute(
                "SELECT * FROM assets WHERE id=? AND project_id=?", (asset_id, pid)
            ).fetchone()
            if not asset or asset["sha256"] != lineage.get("source_sha256"):
                raise HTTPException(
                    409, detail={"code": "CANDIDATE_SOURCE_UNAVAILABLE"}
                )
            calibration = c.execute(
                "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, pid),
            ).fetchone()
            if not calibration or calibration["reference_id"] == "CAD_EXPORT_MM":
                raise HTTPException(
                    409, detail={"code": "CONFIRMED_SCAN_SCALE_REQUIRED"}
                )
            registration, registration_sha = registered_document(
                store, c, pid, asset_id, asset["sha256"], float(calibration["scale"])
            )
            if lineage.get("registration_sha256") != registration_sha:
                raise HTTPException(409, detail={"code": "CANDIDATE_FRAME_STALE"})
            scan_raw = store.read_checked(pid, asset["relative_path"], asset["sha256"])
        scan_mesh = trimesh.load(
            io.BytesIO(scan_raw), file_type=asset["kind"], process=True
        )
        scan_pts = np.asarray(getattr(scan_mesh, "vertices", []), dtype=np.float64)
        if (
            scan_pts.ndim != 2
            or scan_pts.shape[1] != 3
            or not 0 < len(scan_pts) <= 500_000
        ):
            raise HTTPException(
                422, detail={"code": "HEATMAP_SCAN_POINT_LIMIT_OR_FORMAT"}
            )
        scan_pts = transform_points(
            scan_pts * float(calibration["scale"]), registration
        )
        return kinds, docs, scan_pts

    def candidate_heatmap_snapshot(
        pid: str, candidate_id: str, tolerance_mm: float
    ) -> tuple[dict[str, Any], bytes]:
        import io
        import trimesh
        from .heatmap_generator import HeatmapGenerator

        if not np.isfinite(tolerance_mm) or tolerance_mm <= 0 or tolerance_mm > 100:
            raise HTTPException(422, detail={"code": "INVALID_METROLOGY_TOLERANCE"})
        kinds, _, scan_pts = candidate_metrology_context(pid, candidate_id)
        cad_raw = store.read_checked(
            pid, kinds["model.stl"]["relative_path"], kinds["model.stl"]["sha256"]
        )
        cad_mesh = trimesh.load(
            io.BytesIO(cad_raw), file_type="stl", force="mesh", process=True
        )
        if (
            not isinstance(cad_mesh, trimesh.Trimesh)
            or len(cad_mesh.faces) == 0
            or len(cad_mesh.faces) > 2_000_000
        ):
            raise HTTPException(
                422, detail={"code": "HEATMAP_CAD_FACE_LIMIT_OR_FORMAT"}
            )
        gen = HeatmapGenerator(tolerance_band_mm=tolerance_mm)
        with tempfile.TemporaryDirectory(prefix="scan2cad-heatmap-") as temp_dir:
            ply_path = Path(temp_dir) / "deviation_heatmap.ply"
            result = gen.generate_heatmap(scan_pts, cad_mesh, output_ply_path=ply_path)
            ply_bytes = ply_path.read_bytes()
        summary = {
            "status": result["status"],
            "result_kind": result["result_kind"],
            "calibrated": result["calibrated"],
            "certified": result["certified"],
            "distance_kind": result["distance_kind"],
            "project_id": pid,
            "candidate_id": candidate_id,
            "candidate_sha256": kinds["model.step"]["sha256"],
            "tolerance_band_mm": result["tolerance_band_mm"],
            "point_count": result["point_count"],
            "min_deviation_mm": result["min_deviation_mm"],
            "max_deviation_mm": result["max_deviation_mm"],
            "rms_deviation_mm": result["rms_deviation_mm"],
            "in_tolerance_percentage": result["in_tolerance_percentage"],
            "ply_url": f"/api/v1/projects/{pid}/metrology/heatmap.ply?candidate_id={candidate_id}&tolerance_mm={tolerance_mm}",
            "webgl_ready": True,
            "pcvr_ready": True,
        }
        return summary, ply_bytes

    @app.get(
        "/api/v1/projects/{pid}/metrology/heatmap",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_deviation_heatmap(
        pid: str, candidate_id: str, tolerance_mm: float = 0.05
    ) -> dict[str, Any]:
        """Returns candidate-bound, calibrated-input geometric distance estimates."""
        summary, _ = candidate_heatmap_snapshot(pid, candidate_id, tolerance_mm)
        return summary

    @app.get(
        "/api/v1/projects/{pid}/metrology/heatmap.ply",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_deviation_heatmap_ply(
        pid: str, candidate_id: str, tolerance_mm: float = 0.05
    ) -> Response:
        """Streams a fresh heatmap tied to the selected candidate and calibrated scan."""
        summary, content = candidate_heatmap_snapshot(pid, candidate_id, tolerance_mm)
        return Response(
            content=content,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'inline; filename="heatmap-{candidate_id}.ply"',
                "Cache-Control": "no-store",
                "X-Candidate-SHA256": summary["candidate_sha256"],
                "X-Heatmap-Summary": json.dumps(summary, separators=(",", ":"), allow_nan=False),
            },
        )

    @app.get(
        "/api/v1/projects/{pid}/features/edges",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_candidate_feature_edges(
        pid: str, threshold_deg: float = 35.0
    ) -> dict[str, Any]:
        with store.connect() as c:
            store.project(c, pid)
            row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND (kind='model.stl' OR kind='model.obj') ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            if not row:
                asset = c.execute(
                    "SELECT * FROM assets WHERE project_id=? AND (kind='stl' OR kind='obj' OR kind='ply') ORDER BY created_at DESC LIMIT 1",
                    (pid,),
                ).fetchone()
                if not asset:
                    raise HTTPException(404, detail={"code": "NO_SURFACE_MESH_FOUND"})
                row = asset
            raw = store.read_checked(pid, row["relative_path"], row["sha256"])

        import io
        import trimesh

        mesh = trimesh.load(
            io.BytesIO(raw),
            file_type=row["kind"].split(".")[-1],
            force="mesh",
            process=False,
        )
        if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
            raise HTTPException(400, detail={"code": "NO_FACES_IN_GEOMETRY"})

        from .feature_extractor import FeatureEdgeExtractor

        extractor = FeatureEdgeExtractor(threshold_deg=threshold_deg)
        return extractor.extract_features(mesh.vertices, mesh.faces)

    @app.get(
        "/api/v1/projects/{pid}/cad/candidates/{cid}/bundle.zip",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def export_candidate_zip(pid: str, cid: str) -> Response:
        with store.connect() as c:
            store.project(c, pid)
            kinds, docs = candidate_documents(c, pid, cid)
            import io, zipfile

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for kind, row in kinds.items():
                    data = store.read_checked(pid, row["relative_path"], row["sha256"])
                    zf.writestr(kind, data)
                try:
                    from .dxf_exporter import export_cad_to_dxf

                    with tempfile.TemporaryDirectory(prefix="s2c-dxf-zip-") as tmp:
                        tmp_dxf = Path(tmp) / "model.dxf"
                        export_cad_to_dxf(
                            docs["model.cad.json"]["family"],
                            docs["model.cad.json"].get("parameters", {}),
                            tmp_dxf,
                        )
                        if tmp_dxf.is_file():
                            zf.writestr("model.dxf", tmp_dxf.read_bytes())
                except Exception:
                    pass
            zip_bytes = buf.getvalue()
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="model-{cid}.zip"',
                "Cache-Control": "no-store",
            },
        )

    @app.get(
        "/api/v1/projects/{pid}/metrology/certificate",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_metrology_certificate(pid: str) -> Response:
        with store.connect() as c:
            store.project(c, pid)
            cad_row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND kind='model.cad.json' ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            prop_row = c.execute(
                "SELECT * FROM proposals WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            if not cad_row or not prop_row:
                raise HTTPException(404, detail={"code": "METROLOGY_DATA_MISSING"})
            cad_data = json.loads(
                store.read_checked(pid, cad_row["relative_path"], cad_row["sha256"])
            )
            prop_data = json.loads(
                store.read_checked(pid, prop_row["relative_path"], prop_row["sha256"])
            )

        from .metrology import evaluate_iso_compliance, generate_html_certificate

        eval_res = evaluate_iso_compliance(
            prop_data.get("parameters", {}), cad_data.get("parameters", {})
        )
        html_doc = generate_html_certificate(
            part_id=pid,
            family=cad_data["family"],
            evaluation=eval_res,
        )
        return Response(
            content=html_doc,
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    @app.get(
        "/api/v1/projects/{pid}/metrology/gdt-report",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_gdt_report(pid: str) -> Response:
        with store.connect() as c:
            store.project(c, pid)
            cad_row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND kind='model.cad.json' ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            prop_row = c.execute(
                "SELECT * FROM proposals WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            asset_row = c.execute(
                "SELECT a.*, cal.scale FROM assets a LEFT JOIN calibrations cal ON a.id=cal.asset_id WHERE a.project_id=? ORDER BY a.created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            if not cad_row and not prop_row:
                raise HTTPException(404, detail={"code": "METROLOGY_DATA_MISSING"})
            cad_data = (
                json.loads(
                    store.read_checked(pid, cad_row["relative_path"], cad_row["sha256"])
                )
                if cad_row
                else {}
            )
            prop_data = (
                json.loads(
                    store.read_checked(
                        pid, prop_row["relative_path"], prop_row["sha256"]
                    )
                )
                if prop_row
                else {}
            )

        pts = None
        if asset_row:
            try:
                raw_pts = load_scan(
                    store.path(pid, asset_row["relative_path"]), asset_row["kind"]
                )
                scale = float(asset_row["scale"] or 1.0)
                pts = raw_pts * scale
            except Exception:
                pts = None

        from .gdt_engine import evaluate_full_gdt, generate_gdt_html_report

        gdt_res = evaluate_full_gdt(
            scan_points=pts,
            nominal_parameters=cad_data.get(
                "parameters", prop_data.get("parameters", {})
            ),
            measured_parameters=prop_data.get(
                "parameters", cad_data.get("parameters", {})
            ),
        )
        html_doc = generate_gdt_html_report(
            part_id=pid,
            gdt_result=gdt_res,
            part_name=f"Part {cad_data.get('family', prop_data.get('family', 'Mechanical Solid'))}",
        )
        return Response(
            content=html_doc,
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    @app.post(
        "/api/v1/projects/{pid}/cad/autotune",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def autotune_cad_parameters(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        if set(body) != {"candidate_id", "expected_revision"}:
            raise HTTPException(422, detail={"code": "AUTOTUNE_REQUEST_INVALID"})
        candidate_id = body.get("candidate_id")
        expected_revision = body.get("expected_revision")
        if (
            not isinstance(candidate_id, str)
            or not isinstance(expected_revision, int)
            or isinstance(expected_revision, bool)
            or expected_revision < 0
        ):
            raise HTTPException(422, detail={"code": "AUTOTUNE_REQUEST_INVALID"})

        from .autotune import autotune_candidate
        from .candidate_change import CandidateChangeService

        with store.connect() as c:
            store.check(c, pid, expected_revision)
            _, docs = candidate_documents(c, pid, candidate_id)
            ir = docs["model.cad.json"]
            if ir.get("family") != "PLATE_FOUR_HOLES":
                raise HTTPException(422, detail={"code": "AUTOTUNE_FAMILY_UNSUPPORTED"})
            rows = c.execute(
                "SELECT type,target,operator,value FROM constraints WHERE project_id=? ORDER BY created_at,id",
                (pid,),
            ).fetchall()
            constraints = [
                {
                    "type": row["type"],
                    "target": row["target"],
                    "operator": row["operator"],
                    "value": json.loads(row["value"]) if row["value"] else None,
                }
                for row in rows
            ]
        _, _, scan_points = candidate_metrology_context(pid, candidate_id)
        try:
            result = autotune_candidate(ir, scan_points, constraints=constraints)
        except ValueError as exc:
            code = str(exc)
            status_code = 409 if code.startswith(("AUTOTUNE_CONSTRAINT", "AUTOTUNE_PARENT")) else 422
            raise HTTPException(status_code, detail={"code": code}) from exc

        if not result["changed_parameters"]:
            return {**result, "candidate_id": candidate_id, "proposal": None}
        proposal = CandidateChangeService(store).propose_change(
            pid,
            candidate_id,
            expected_revision,
            "Metrology-guided Auto-Tune proposal; explicit review required",
            result["changed_parameters"],
        )
        return {
            **proposal,
            "candidate_id": candidate_id,
            "autotune": result,
        }

    @app.post(
        "/api/v1/projects/{pid}/cad/symmetry-detect",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def detect_symmetry_api(
        pid: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        b = body or {}
        tol = float(b.get("tolerance_mm", 0.5))
        with store.connect() as c:
            store.project(c, pid)
            asset_row = c.execute(
                "SELECT a.*, cal.scale FROM assets a LEFT JOIN calibrations cal ON a.id=cal.asset_id WHERE a.project_id=? ORDER BY a.created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            prop_row = c.execute(
                "SELECT * FROM proposals WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            if not asset_row:
                raise HTTPException(404, detail={"code": "SCAN_ASSET_MISSING"})
            prop_data = (
                json.loads(
                    store.read_checked(
                        pid, prop_row["relative_path"], prop_row["sha256"]
                    )
                )
                if prop_row
                else {}
            )

        raw_pts = load_scan(
            store.path(pid, asset_row["relative_path"]), asset_row["kind"]
        )
        scale = float(asset_row["scale"] or 1.0)
        pts = raw_pts * scale

        from .symmetry_engine import (
            detect_reflection_symmetry,
            detect_circular_patterns,
            synthesize_symmetry_cadquery,
        )

        sym_res = detect_reflection_symmetry(pts, tolerance_mm=tol)

        # Use passed centers or synthesize candidate hole centers from proposal/scan
        feature_centers = b.get("feature_centers")
        if not feature_centers and prop_data:
            params = prop_data.get("parameters", {})
            # If pitch circle is parameterized
            pcd = params.get("pitch_circle_diameter", params.get("pitch_x", 0.0))
            if pcd > 5.0:
                import math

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

        if not feature_centers:
            # Fallback sample points on dominant circle
            feature_centers = []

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

    @app.post(
        "/api/v1/projects/{pid}/cad/section-slice",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def section_slice_api(
        pid: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        b = body or {}
        normal = b.get("normal", [0.0, 0.0, 1.0])
        offset_d = float(b.get("offset_d", 0.0))
        tol = float(b.get("tolerance_mm", 0.05))

        with store.connect() as c:
            store.project(c, pid)
            # Find latest STL artifact or fall back to raw asset mesh
            cad_row = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND kind='model.stl' ORDER BY created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()
            asset_row = c.execute(
                "SELECT a.*, cal.scale FROM assets a LEFT JOIN calibrations cal ON a.id=cal.asset_id WHERE a.project_id=? ORDER BY a.created_at DESC LIMIT 1",
                (pid,),
            ).fetchone()

        import io
        import trimesh

        mesh = None

        if cad_row:
            raw_stl = store.read_checked(
                pid, cad_row["relative_path"], cad_row["sha256"]
            )
            mesh = trimesh.load(io.BytesIO(raw_stl), file_type="stl")
        elif asset_row and asset_row["kind"] in (
            "mesh_ply",
            "mesh_stl",
            "mesh_obj",
            "ply",
            "stl",
            "obj",
        ):
            mesh_path = store.path(pid, asset_row["relative_path"])
            mesh = trimesh.load(mesh_path, force="mesh")
            if not isinstance(mesh, trimesh.Trimesh):
                raise HTTPException(
                    422, detail={"code": "TRIANGLE_MESH_MISSING_FOR_SECTION"}
                )
            triangle_mesh: trimesh.Trimesh = mesh
            scale = float(asset_row["scale"] or 1.0)
            if scale != 1.0:
                triangle_mesh.apply_scale(scale)  # type: ignore[no-untyped-call]
        else:
            raise HTTPException(
                404, detail={"code": "TRIANGLE_MESH_MISSING_FOR_SECTION"}
            )

        from .section_extractor import (
            slice_mesh_with_plane,
            auto_fit_2d_sketch,
            generate_svg_section,
        )

        seg2d, u_ax, v_ax = slice_mesh_with_plane(
            triangle_mesh.vertices,
            triangle_mesh.faces,
            normal=normal,
            offset_d=offset_d,
            plane_tolerance_mm=tol,
        )
        sketch = auto_fit_2d_sketch(
            seg2d, linear_tolerance_mm=0.2, arc_tolerance_mm=0.3
        )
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

    from .design_api import install_routes

    install_routes(app, store, auth)

    @app.post(
        "/api/v1/ai/interpret", dependencies=[Depends(auth)], response_model=None
    )
    def ai_interpret(body: AiInterpretRequest) -> dict[str, Any]:
        from .model_manager import IntentInterpreter

        return IntentInterpreter.interpret(body.text)

    @app.post(
        "/api/v1/projects/{pid}/ai/hypotheses",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def ai_hypotheses(
        pid: str, body: AiHypothesesRequest
    ) -> list[dict[str, Any]]:
        from .model_manager import HypothesisGenerator

        with store.connect() as c:
            store.project(c, pid)
            obs = []
            if body.asset_id:
                row = c.execute(
                    "SELECT relative_path FROM proposals WHERE project_id=? AND asset_id=? ORDER BY created_at DESC LIMIT 1",
                    (pid, body.asset_id),
                ).fetchone()
                if row:
                    prop = json.loads(
                        store.path(pid, row["relative_path"]).read_text(
                            encoding="utf-8"
                        )
                    )
                    observation = {
                        "type": "DETECTED_FAMILY",
                        "family": prop.get("family"),
                        "details": prop.get("parameters", {}),
                    }
                    if "confidence" in prop:
                        observation["confidence"] = prop["confidence"]
                    obs.append(observation)
            return HypothesisGenerator.generate_hypotheses(obs)

    @app.post(
        "/api/v1/ai/repair", dependencies=[Depends(auth)], response_model=None
    )
    def ai_repair(body: AiRepairRequest) -> dict[str, Any]:
        from .model_manager import RepairLoop

        return RepairLoop.repair_parameters(body.family, body.parameters)

    @app.post(
        "/api/v1/projects/{pid}/ai/copilot-tune",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def ai_copilot_tune(pid: str, body: AiCopilotRequest) -> dict[str, Any]:
        from .cad_copilot import CadCopilot
        from .candidate_change import CandidateChangeService

        if not body.candidate_id:
            return {
                "action": "NEEDS_CANDIDATE",
                "status": "NEEDS_CANDIDATE",
                "message": "Vyberte konkrétního kandidáta před návrhem změny.",
            }
        with store.connect() as c:
            proj = store.project(c, pid)
            cid = body.candidate_id
            if (
                body.expected_revision is not None
                and body.expected_revision != proj["revision"]
            ):
                raise Conflict("PROJECT_REVISION_CONFLICT")
            kinds, docs = candidate_documents(c, pid, cid)
            cad_ir = docs.get("model.cad.json", {})

        if checked_compiler_origin(cid, kinds, docs):
            # Compiler models are edited through their original definition or
            # script, not through a reconstruction-family parameter proposal.
            raise HTTPException(422, detail={"code": "COPILOT_FAMILY_UNSUPPORTED"})
        family = cad_ir["family"]
        params = cad_ir.get("parameters", {})
        metrology = cad_ir.get("metrology", {})
        primitives = cad_ir.get("primitives_detected", [])

        res = CadCopilot.tune_or_consult(
            user_message=body.message,
            family=family,
            current_parameters=params,
            metrology=metrology,
            primitives=primitives,
        )

        if res.get("action") == "UPDATE_PARAMETERS":
            updated_params = res.get("parameters")
            if not isinstance(updated_params, dict) or set(updated_params) != set(
                params
            ):
                return {
                    "action": "NEEDS_REVIEW",
                    "status": "NEEDS_REVIEW",
                    "candidate_id": cid,
                    "reply": "Návrh neobsahuje úplnou sadu parametrů kandidáta.",
                }
            if body.expected_revision is None:
                return {
                    "action": "NEEDS_REVISION",
                    "status": "NEEDS_REVISION",
                    "candidate_id": cid,
                    "message": "Při návrhu změny pošlete aktuální expected_revision.",
                }
            proposal = CandidateChangeService(store).propose_change(
                pid, cid, body.expected_revision, body.message, updated_params
            )
            return {
                **proposal,
                "action": "PROPOSAL",
                "reply": res["reply"],
                "requires_confirmation": True,
                "next_action": "Prohlédněte návrh; potvrzení vytvoří novou neměnnou revizi.",
            }

        return {
            "action": "CONSULTATION",
            "reply": res["reply"],
            "candidate_id": cid,
        }

    @app.get(
        "/api/v1/projects/{pid}/candidate-changes/{proposal_id}",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def preview_candidate_change(
        pid: str, proposal_id: str, expected_revision: int
    ) -> dict[str, Any]:
        from .candidate_change import CandidateChangeService

        return CandidateChangeService(store).preview_change(
            pid, proposal_id, expected_revision
        )

    @app.post(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}/parameter-changes/propose",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def propose_candidate_parameter_change(
        pid: str, candidate_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        import math
        import re

        from .candidate_change import CandidateChangeService

        if set(body) != {"expected_revision", "feature_id", "parameter", "value"}:
            raise HTTPException(422, detail={"code": "PARAMETER_CHANGE_INVALID"})
        revision, feature_id, parameter, value = (
            body.get("expected_revision"), body.get("feature_id"),
            body.get("parameter"), body.get("value"),
        )
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HTTPException(422, detail={"code": "PARAMETER_CHANGE_INVALID"})
        numeric_value = float(value)
        if (
            not isinstance(revision, int) or isinstance(revision, bool) or revision < 0
            or not isinstance(feature_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", feature_id)
            or not isinstance(parameter, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", parameter)
            or not math.isfinite(numeric_value) or numeric_value <= 0 or numeric_value > 5000
        ):
            raise HTTPException(422, detail={"code": "PARAMETER_CHANGE_INVALID"})
        with store.connect() as c:
            store.check(c, pid, revision)
            _, docs = candidate_documents(c, pid, candidate_id)
            raw_parameters = docs.get("model.cad.json", {}).get("parameters")
            current = raw_parameters.get(parameter) if isinstance(raw_parameters, dict) else None
            if current is None:
                raise HTTPException(422, detail={"code": "PARAMETER_UNKNOWN"})
            features = docs.get("model.cad.json", {}).get("features")
            if not isinstance(features, list):
                raise HTTPException(422, detail={"code": "FEATURE_PARAMETER_MISMATCH"})
            feature = next((item for item in features
                            if isinstance(item, dict) and item.get("id") == feature_id), None)
            feature_parameters = (feature.get("parameters") or {}) if feature else {}
            linked_parameter = None
            if feature and isinstance(feature_parameters, dict):
                linked_parameter = feature.get("diameter", feature_parameters.get("diameter"))
            if feature is None or feature.get("operation") != "HOLE_PATTERN" or linked_parameter != parameter:
                raise HTTPException(422, detail={"code": "FEATURE_PARAMETER_MISMATCH"})
        return CandidateChangeService(store).propose_change(
            pid, candidate_id, revision,
            f"VR feature edit: {feature_id} / {parameter}",
            {parameter: numeric_value},
        )

    @app.post(
        "/api/v1/projects/{pid}/candidate-changes/{proposal_id}/confirm",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def confirm_candidate_change(
        pid: str, proposal_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .candidate_change import CandidateChangeService

        if body.get("confirmed") is not True:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        candidate_id = body.get("candidate_id")
        expected_revision = body.get("expected_revision")
        proposal_sha = body.get("proposal_sha256")
        if (
            set(body) != {"candidate_id", "expected_revision", "proposal_sha256", "confirmed"}
            or not isinstance(candidate_id, str)
            or not isinstance(expected_revision, int)
            or isinstance(expected_revision, bool)
            or not isinstance(proposal_sha, str)
        ):
            raise HTTPException(
                422, detail={"code": "CANDIDATE_CHANGE_CONFIRMATION_INVALID"}
            )
        result = CandidateChangeService(store).confirm_change(
            pid,
            candidate_id,
            expected_revision,
            proposal_id,
            proposal_sha,
            True,
            run_cad,
        )
        return {**result, "action": result.get("status")}

    @app.post(
        "/api/v1/projects/{pid}/candidate-changes/{proposal_id}/reject",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def reject_candidate_change(
        pid: str, proposal_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .candidate_change import CandidateChangeService

        expected_revision = body.get("expected_revision")
        proposal_sha = body.get("proposal_sha256")
        if (
            set(body) != {"expected_revision", "proposal_sha256"}
            or not isinstance(expected_revision, int)
            or isinstance(expected_revision, bool)
            or not isinstance(proposal_sha, str)
        ):
            raise HTTPException(
                422, detail={"code": "CANDIDATE_CHANGE_REJECTION_INVALID"}
            )
        return CandidateChangeService(store).reject_change(
            pid, proposal_id, proposal_sha, expected_revision
        )

    @app.get(
        "/api/v1/projects/{pid}/cad/candidates/{candidate_id}/preview",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def candidate_preview(
        pid: str, candidate_id: str, max_points: int = 2000
    ) -> dict[str, Any]:
        with store.connect() as c:
            kinds, docs = candidate_documents(c, pid, candidate_id)
            if "model.stl" not in kinds:
                raise HTTPException(404, detail={"code": "NO_STL_FOR_CANDIDATE"})
            stl_art = kinds["model.stl"]
            raw = store.read_checked(pid, stl_art["relative_path"], stl_art["sha256"])
        import trimesh, io

        mesh = trimesh.load(io.BytesIO(raw), file_type="stl")
        if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
            raise HTTPException(422, detail={"code": "CAD_PREVIEW_MESH_INVALID"})
        from .viewer_preview import sample_mesh_for_viewer

        try:
            seed = int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")
            display = None
            try:
                from .cad_compiler import CadCompiler
                from .viewer_preview import tessellate_brep_for_viewer
                import cadquery as cq
                import numpy as np

                compiler = CadCompiler(docs["model.cad.json"])
                brep = compiler.compile_geometry().val()
                if not isinstance(brep, cq.Shape):
                    raise TypeError("CAD preview did not produce a B-Rep shape")
                bindings = compiler.feature_face_bindings(brep)
                if bindings:
                    feature_vertices, feature_faces, triangle_bindings = (
                        tessellate_brep_for_viewer(brep, bindings)
                    )
                    feature_bounds = np.stack(
                        (feature_vertices.min(axis=0), feature_vertices.max(axis=0))
                    )
                    bounds_tolerance = max(1e-5, float(np.max(mesh.extents)) * 1e-6)
                    same_bounds = np.allclose(
                        feature_bounds, mesh.bounds, rtol=1e-7, atol=bounds_tolerance
                    )
                    same_volume = abs(
                        float(brep.Volume()) - abs(float(mesh.volume))
                    ) <= max(1e-4, abs(float(mesh.volume)) * 0.01)
                    if same_bounds and same_volume:
                        display = sample_mesh_for_viewer(
                            feature_vertices,
                            feature_faces,
                            seed=seed,
                            max_display_faces=500_000,
                            max_display_points=min(500_000, max(10, max_points)),
                            face_bindings=triangle_bindings,
                        )
            except Exception:
                display = None
            if display is None:
                display = sample_mesh_for_viewer(
                    mesh.vertices,
                    mesh.faces,
                    seed=seed,
                    max_display_faces=500_000,
                    max_display_points=min(500_000, max(10, max_points)),
                )
        except ValueError:
            raise HTTPException(422, detail={"code": "CAD_PREVIEW_MESH_INVALID"})
        pts_list = display["display_points"]
        mi, ma = mesh.bounds.tolist()
        extents = mesh.extents.tolist()
        return {
            "status": "PREVIEW_ONLY",
            "total_sampled_surface_points": len(pts_list),
            **display,
            "source_kind": "CAD_TESSELLATED_SURFACE",
            "bounds": {"min": mi, "max": ma, "extents": extents},
            "frame_id": (
                "SCAN_CALIBRATED"
                if docs["lineage.json"].get("engine") == "VERIFIED_SOURCE_OPEN_SURFACE"
                else "PART_LOCAL"
            ),
            "units": "mm",
            "candidate_id": candidate_id,
        }

    def reconstruction_job_directory(pid: str, wid: str) -> Path:
        base = store.root / "reconstruction-jobs"
        project_dir = base / pid
        job_dir = project_dir / wid
        for directory in (base, project_dir, job_dir):
            if directory.is_symlink():
                raise Corrupt("RECONSTRUCTION_JOB_PATH_UNSAFE")
            directory.mkdir(parents=True, exist_ok=True)
        if not job_dir.resolve().is_relative_to(store.root):
            raise Corrupt("RECONSTRUCTION_JOB_PATH_UNSAFE")
        return job_dir

    def recovered_candidate_result(
        pid: str, candidate_id: str
    ) -> dict[str, Any] | None:
        with store.connect() as c:
            if not c.execute(
                "SELECT 1 FROM artifacts WHERE project_id=? AND candidate_id=? LIMIT 1",
                (pid, candidate_id),
            ).fetchone():
                return None
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
            lineage = docs["lineage.json"]
            validation = docs["validation.json"]
            revision = store.project(c, pid)["revision"]
        return {
            "candidate_id": candidate_id,
            "revision": revision,
            "status": lineage["status"],
            "result_assessment": lineage["result_assessment"],
            "validation": validation,
            "source_validation": lineage.get("source_validation"),
            "artifacts": {
                kind: {
                    "id": row["id"],
                    "sha256": row["sha256"],
                    "url": f"/api/v1/projects/{pid}/artifacts/{row['id']}",
                }
                for kind, row in kinds.items()
            },
            "metrology": lineage.get("metrology"),
            "surface_representation": lineage.get("surface_representation")
            or validation.get("surface_representation"),
            "review_only_candidate": lineage.get("review_only_candidate")
            or validation.get("review_only_candidate"),
            "simplification_deviation": lineage.get("simplification_deviation"),
            "simplification_face_budget": lineage.get("simplification_face_budget"),
            "planar_patch_aggregation": lineage.get("planar_patch_aggregation")
            or validation.get("planar_patch_aggregation"),
            "mesh_preprocessing": lineage.get("mesh_preprocessing")
            or validation.get("mesh_preprocessing"),
            "stage_timings_seconds": lineage.get("stage_timings_seconds")
            or validation.get("stage_timings_seconds", {}),
            "execution": lineage.get("execution"),
        }

    def start_reconstruction_job(pid: str, wid: str, retry_status: str) -> None:
        nonlocal reconstruction_worker_id

        def run() -> None:
            nonlocal reconstruction_worker_id
            token = None
            try:
                with store.connect() as c:
                    workflow = c.execute(
                        "SELECT payload FROM workflows WHERE id=? AND project_id=? AND type=?",
                        (wid, pid, "SMART_GPU_RECONSTRUCTION"),
                    ).fetchone()
                if not workflow:
                    return
                payload = json.loads(workflow["payload"])
                request_body = SmartGpuReconstructRequest(**payload["request"])
                context = {
                    "workflow_id": wid,
                    "directory": reconstruction_job_directory(pid, wid),
                    "candidate_id": payload["candidate_id"],
                    "cpu_fallback_result": payload.get("cpu_fallback_result"),
                    "cpu_fallback_output": payload.get("cpu_fallback_output"),
                }
                token = _RECONSTRUCTION_JOB_CONTEXT.set(context)
                result = recovered_candidate_result(pid, context["candidate_id"])
                if result is None:
                    result = smart_gpu_reconstruct(pid, request_body)
                with store.transaction() as c:
                    row = c.execute(
                        "SELECT payload,status FROM workflows WHERE id=? AND project_id=?",
                        (wid, pid),
                    ).fetchone()
                    if not row:
                        return
                    final_payload = json.loads(row["payload"])
                    final_payload["result"] = result
                    c.execute(
                        "UPDATE workflows SET status=?,current_step=?,payload=?,updated_at=? WHERE id=?",
                        (
                            "COMPLETED",
                            "candidate_ready",
                            json.dumps(final_payload, sort_keys=True),
                            utc(),
                            wid,
                        ),
                    )
                    store.event(
                        c,
                        pid,
                        "RECONSTRUCTION_COMPLETED",
                        {
                            "workflow_id": wid,
                            "candidate_id": result["candidate_id"],
                        },
                    )
            except (ReconstructionPauseRequested, ReconstructionCancelRequested) as exc:
                stopped = "CANCELLED" if isinstance(exc, ReconstructionCancelRequested) else "PAUSED"
                with store.transaction() as c:
                    row = c.execute(
                        "SELECT payload,status FROM workflows WHERE id=? AND project_id=?",
                        (wid, pid),
                    ).fetchone()
                    if row and row["status"] in ("PAUSE_REQUESTED", "CANCEL_REQUESTED"):
                        if row["status"] == "CANCEL_REQUESTED":
                            stopped = "CANCELLED"
                        stopped_payload = json.loads(row["payload"])
                        stopped_payload.pop("pause_requested", None)
                        stopped_payload.pop("cancel_requested", None)
                        c.execute(
                            "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                            (stopped, json.dumps(stopped_payload, sort_keys=True), utc(), wid),
                        )
                        store.event(c, pid, "RECONSTRUCTION_" + stopped, {
                            "workflow_id": wid,
                            "last_saved_stage": stopped_payload.get("last_saved_stage"),
                        })
            except HTTPException as exc:
                detail = exc.detail
                code = detail.get("code") if isinstance(detail, dict) else str(detail)
                with store.transaction() as c:
                    row = c.execute(
                        "SELECT payload,status FROM workflows WHERE id=?", (wid,)
                    ).fetchone()
                    if row and row["status"] not in ("PAUSED", "CANCELLED"):
                        failed = json.loads(row["payload"])
                        failed["error"] = (
                            detail
                            if isinstance(detail, dict)
                            else {"code": code or f"HTTP_{exc.status_code}"}
                        )
                        c.execute(
                            "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                            (
                                "FAILED_TERMINAL",
                                json.dumps(failed, sort_keys=True),
                                utc(),
                                wid,
                            ),
                        )
                        store.event(
                            c,
                            pid,
                            "RECONSTRUCTION_FAILED",
                            {
                                "workflow_id": wid,
                                "code": code or f"HTTP_{exc.status_code}",
                            },
                        )
            except Exception as exc:
                logger.exception("SMART reconstruction job failed for workflow %s", wid)
                with store.transaction() as c:
                    row = c.execute(
                        "SELECT payload,status FROM workflows WHERE id=?", (wid,)
                    ).fetchone()
                    if row and row["status"] not in ("PAUSED", "CANCELLED"):
                        failed = json.loads(row["payload"])
                        failed["error"] = {"code": type(exc).__name__}
                        c.execute(
                            "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                            (
                                "FAILED_TERMINAL",
                                json.dumps(failed, sort_keys=True),
                                utc(),
                                wid,
                            ),
                        )
                        store.event(
                            c,
                            pid,
                            "RECONSTRUCTION_FAILED",
                            {
                                "workflow_id": wid,
                                "code": type(exc).__name__,
                            },
                        )
            finally:
                if token is not None:
                    _RECONSTRUCTION_JOB_CONTEXT.reset(token)
                with reconstruction_lock:
                    reconstruction_threads.pop(wid, None)
                    reconstruction_worker_id = None
                    schedule_reconstruction_queue()

        thread = threading.Thread(
            target=run, name=f"scan2cad-reconstruction-{wid}", daemon=True
        )
        reconstruction_worker_id = wid
        reconstruction_threads[wid] = thread
        try:
            thread.start()
        except RuntimeError:
            reconstruction_threads.pop(wid, None)
            reconstruction_worker_id = None
            with store.transaction() as c:
                c.execute(
                    "UPDATE workflows SET status=?,updated_at=? WHERE id=? AND status='RUNNING'",
                    (retry_status, utc(), wid),
                )
            raise

    def ensure_reconstruction_slot(c: sqlite3.Connection) -> None:
        if reconstruction_worker_id is not None or c.execute(
            "SELECT id FROM workflows WHERE type='SMART_GPU_RECONSTRUCTION' "
            "AND status IN ('QUEUED','RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED') LIMIT 1"
        ).fetchone():
            raise Conflict("RECONSTRUCTION_JOB_ALREADY_RUNNING")

    def schedule_reconstruction_queue() -> str | None:
        with reconstruction_lock:
            if reconstruction_queue_stopping or reconstruction_worker_id is not None:
                return None
            if not (SMART_RECONSTRUCTION_AVAILABLE or CAD_RECONSTRUCTION_AVAILABLE):
                return None
            with store.transaction() as c:
                row = c.execute(
                    "SELECT id,project_id FROM workflows "
                    "WHERE type='SMART_GPU_RECONSTRUCTION' AND status='QUEUED' "
                    "AND NOT EXISTS (SELECT 1 FROM workflows "
                    "WHERE type='SMART_GPU_RECONSTRUCTION' "
                    "AND status IN ('RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED')) "
                    "ORDER BY rowid LIMIT 1"
                ).fetchone()
                if row is None:
                    return None
                workflow_id = row["id"]
                project_id = row["project_id"]
                if not isinstance(workflow_id, str) or not isinstance(project_id, str):
                    raise RuntimeError("Queued reconstruction row has invalid identifiers")
                c.execute(
                    "UPDATE workflows SET status='RUNNING',updated_at=? WHERE id=?",
                    (utc(), workflow_id),
                )
            try:
                start_reconstruction_job(project_id, workflow_id, "QUEUED")
            except RuntimeError:
                logger.exception("Could not start queued reconstruction %s", workflow_id)
                return None
            return workflow_id

    def start_reconstruction_queue() -> None:
        nonlocal reconstruction_queue_stopping
        with reconstruction_lock:
            reconstruction_queue_stopping = False
            schedule_reconstruction_queue()

    def stop_reconstruction_queue() -> None:
        nonlocal reconstruction_queue_stopping
        with reconstruction_lock:
            reconstruction_queue_stopping = True
            wid = reconstruction_worker_id
            worker = reconstruction_threads.get(wid) if wid else None
            if wid:
                with store.transaction() as c:
                    row = c.execute("SELECT payload,status FROM workflows WHERE id=?", (wid,)).fetchone()
                    if row and row["status"] == "RUNNING":
                        payload = json.loads(row["payload"])
                        payload["pause_requested"] = True
                        c.execute(
                            "UPDATE workflows SET status='PAUSE_REQUESTED',payload=?,updated_at=? WHERE id=?",
                            (json.dumps(payload, sort_keys=True), utc(), wid),
                        )
        # Never join while holding reconstruction_lock: the worker releases its
        # reservation in its finally block under the same lock.
        if worker and worker.is_alive():
            worker.join(timeout=3.0)

    app.state.start_reconstruction_queue = start_reconstruction_queue
    app.state.stop_reconstruction_queue = stop_reconstruction_queue

    @app.post(
        "/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs",
        status_code=202,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def create_reconstruction_job(
        pid: str, body: SmartGpuReconstructRequest, queue_if_busy: bool = False
    ) -> dict[str, Any]:
        if not SMART_RECONSTRUCTION_AVAILABLE and not CAD_RECONSTRUCTION_AVAILABLE:
            raise HTTPException(
                503, detail={"code": "RESUMABLE_RECONSTRUCTION_UNAVAILABLE"}
            )
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            asset = store.row(c, "assets", body.asset_id, pid)
            cal = c.execute(
                "SELECT scale,reference_id FROM calibrations WHERE asset_id=?",
                (body.asset_id,),
            ).fetchone()
            if not cal:
                raise Conflict("CALIBRATION_REQUIRED")
            if cal["reference_id"] == "CAD_EXPORT_MM":
                raise Conflict("DERIVED_SOURCE_NOT_PHYSICAL_SCAN")
            store.read_checked(pid, asset["relative_path"], asset["sha256"])
            scale = float(cal["scale"])
        wid = ident("wf")
        candidate_id = ident("cad")
        request_data = {
            "expected_revision": body.expected_revision,
            "asset_id": body.asset_id,
            "user_confirmed": body.user_confirmed,
            "enable_design_intent": body.enable_design_intent,
        }
        payload = {
            "request": request_data,
            "asset_id": asset["id"],
            "source_sha256": asset["sha256"],
            "scale_mm": scale,
            "candidate_id": candidate_id,
            "progress": {
                "type": "QUEUED",
                "stage": "scan_loaded",
                "completed_stages": 0,
                "total_stages": 7 if SMART_RECONSTRUCTION_AVAILABLE else 1,
            },
        }
        status = "QUEUED" if queue_if_busy else "RUNNING"
        current_step = "scan_loaded"
        with reconstruction_lock:
            with store.transaction() as c:
                store.check(c, pid, body.expected_revision)
                existing = None
                if queue_if_busy:
                    existing = c.execute(
                        "SELECT id,status,current_step,payload FROM workflows "
                        "WHERE project_id=? AND type='SMART_GPU_RECONSTRUCTION' "
                        "AND status IN ('QUEUED','RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED')",
                        (pid,),
                    ).fetchone()
                else:
                    ensure_reconstruction_slot(c)
                if existing:
                    payload = json.loads(existing["payload"])
                    if payload["request"] != request_data or existing["status"] not in (
                        "QUEUED",
                        "RUNNING",
                    ):
                        raise Conflict("RECONSTRUCTION_JOB_ALREADY_RUNNING")
                    wid, status = existing["id"], existing["status"]
                    current_step = existing["current_step"]
                else:
                    now = utc()
                    c.execute(
                        "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                        (
                            wid, pid, "SMART_GPU_RECONSTRUCTION", status, current_step,
                            json.dumps(payload, sort_keys=True), now, now,
                        ),
                    )
                    store.event(
                        c,
                        pid,
                        "RECONSTRUCTION_QUEUED",
                        {
                            "workflow_id": wid,
                            "asset_id": asset["id"],
                            "source_sha256": asset["sha256"],
                        },
                    )
            if queue_if_busy:
                if schedule_reconstruction_queue() == wid:
                    status = "RUNNING"
            else:
                start_reconstruction_job(pid, wid, "INTERRUPTED")
        return {
            "id": wid,
            "project_id": pid,
            "type": "SMART_GPU_RECONSTRUCTION",
            "status": status,
            "current_step": current_step,
            "progress": payload["progress"],
            "events_url": f"/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{wid}/events",
        }

    @app.get(
        "/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{wid}",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def reconstruction_job_status(pid: str, wid: str) -> dict[str, Any]:
        with store.connect() as c:
            store.project(c, pid)
            row = c.execute(
                "SELECT * FROM workflows WHERE id=? AND project_id=? AND type=?",
                (wid, pid, "SMART_GPU_RECONSTRUCTION"),
            ).fetchone()
        if not row:
            raise HTTPException(404, detail={"code": "RECONSTRUCTION_JOB_NOT_FOUND"})
        payload = json.loads(row["payload"])
        return {
            "id": wid,
            "project_id": pid,
            "status": row["status"],
            "current_step": row["current_step"],
            "progress": payload.get("progress"),
            "result": payload.get("result"),
            "error": payload.get("error"),
            "last_saved_stage": payload.get("last_saved_stage"),
            "resume_available": row["status"] in ("PAUSED", "INTERRUPTED"),
        }

    @app.get(
        "/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{wid}/events",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def reconstruction_job_events(
        pid: str, wid: str, after_seq: int = 0
    ) -> list[dict[str, Any]]:
        with store.connect() as c:
            store.project(c, pid)
            if not c.execute(
                "SELECT 1 FROM workflows WHERE id=? AND project_id=? AND type=?",
                (wid, pid, "SMART_GPU_RECONSTRUCTION"),
            ).fetchone():
                raise HTTPException(
                    404, detail={"code": "RECONSTRUCTION_JOB_NOT_FOUND"}
                )
            rows = c.execute(
                "SELECT sequence,type,payload,created_at FROM events WHERE project_id=? AND sequence>? ORDER BY sequence",
                (pid, after_seq),
            ).fetchall()
        return [
            {
                "sequence": row["sequence"],
                "type": row["type"],
                "payload": json.loads(row["payload"]),
                "created_at": row["created_at"],
            }
            for row in rows
            if json.loads(row["payload"]).get("workflow_id") == wid
            and row["type"].startswith("RECONSTRUCTION_")
        ]

    def ensure_non_adaptive_lifecycle(r: sqlite3.Row) -> None:
        if r["type"] == "ADAPTIVE_RECONSTRUCTION":
            adaptive = True
        elif r["type"] != "SMART_GPU_RECONSTRUCTION":
            try:
                payload = json.loads(r["payload"])
            except (TypeError, ValueError):
                adaptive = True
            else:
                adaptive = not isinstance(payload, dict) or payload.get(
                    "mode"
                ) == "ADAPTIVE_RECONSTRUCTION"
        else:
            adaptive = False
        if adaptive:
            raise HTTPException(409, detail={"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"})

    @app.post(
        "/api/v1/workflows/{wid}/pause",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def pause_workflow(wid: str) -> dict[str, Any]:
        with reconstruction_lock, store.transaction() as c:
            r = c.execute("SELECT * FROM workflows WHERE id=?", (wid,)).fetchone()
            if not r:
                raise HTTPException(404, detail={"code": "WORKFLOW_NOT_FOUND"})
            ensure_non_adaptive_lifecycle(r)
            if r["type"] == "SMART_GPU_RECONSTRUCTION":
                if r["status"] != "RUNNING":
                    raise HTTPException(
                        409,
                        detail={
                            "code": "RECONSTRUCTION_JOB_NOT_RUNNING",
                            "current_status": r["status"],
                        },
                    )
                payload = json.loads(r["payload"])
                if c.execute("SELECT 1 FROM artifacts WHERE project_id=? AND candidate_id=? LIMIT 1", (r["project_id"], payload.get("candidate_id"))).fetchone():
                    raise Conflict("RECONSTRUCTION_ALREADY_PUBLISHED")
                payload["pause_requested"] = True
                c.execute(
                    "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                    (
                        "PAUSE_REQUESTED",
                        json.dumps(payload, sort_keys=True),
                        utc(),
                        wid,
                    ),
                )
                store.event(
                    c,
                    r["project_id"],
                    "RECONSTRUCTION_PAUSE_REQUESTED",
                    {"workflow_id": wid},
                )
                return {
                    "id": wid,
                    "status": "PAUSE_REQUESTED",
                    "message": "Výpočet se bezpečně pozastavuje.",
                }
            if r["status"] != "RUNNING":
                raise HTTPException(
                    409,
                    detail={
                        "code": "WORKFLOW_NOT_IN_PAUSABLE_STATE",
                        "current_status": r["status"],
                    },
                )
            payload = json.loads(r["payload"])
            payload.pop("_scan_to_cad_claim", None)
            c.execute(
                "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                ("PAUSED", json.dumps(payload, sort_keys=True), utc(), wid),
            )
            store.event(c, r["project_id"], "WORKFLOW_PAUSED", {"workflow_id": wid})
            return {"id": wid, "status": "PAUSED"}

    @app.post(
        "/api/v1/workflows/{wid}/resume",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def resume_workflow(wid: str) -> dict[str, Any]:
        current_thread = reconstruction_threads.get(wid)
        with store.connect() as c:
            current = c.execute(
                "SELECT type,status FROM workflows WHERE id=?", (wid,)
            ).fetchone()
        if (
            current
            and current["type"] == "SMART_GPU_RECONSTRUCTION"
            and current["status"] in ("PAUSED", "INTERRUPTED")
            and current_thread
            and current_thread.is_alive()
        ):
            current_thread.join(timeout=2)
            if current_thread.is_alive():
                raise HTTPException(409, detail={"code": "RECONSTRUCTION_JOB_STOPPING"})
        with reconstruction_lock:
            with store.transaction() as c:
                r = c.execute("SELECT * FROM workflows WHERE id=?", (wid,)).fetchone()
                if not r:
                    raise HTTPException(404, detail={"code": "WORKFLOW_NOT_FOUND"})
                ensure_non_adaptive_lifecycle(r)
                if r["type"] == "SMART_GPU_RECONSTRUCTION":
                    if r["status"] not in ("PAUSED", "INTERRUPTED"):
                        raise HTTPException(
                            409,
                            detail={
                                "code": "RECONSTRUCTION_JOB_NOT_RESUMABLE",
                                "current_status": r["status"],
                            },
                        )
                    payload = json.loads(r["payload"])
                    request_data = payload["request"]
                    store.check(c, r["project_id"], request_data["expected_revision"])
                    ensure_reconstruction_slot(c)
                    payload.pop("pause_requested", None)
                    payload.pop("cancel_requested", None)
                    c.execute(
                        "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                        ("RUNNING", json.dumps(payload, sort_keys=True), utc(), wid),
                    )
                    store.event(
                        c,
                        r["project_id"],
                        "RECONSTRUCTION_RESUME_REQUESTED",
                        {
                            "workflow_id": wid,
                            "from_stage": payload.get("progress", {}).get("stage"),
                        },
                    )
                else:
                    if r["status"] != "PAUSED":
                        raise HTTPException(
                            409,
                            detail={
                                "code": "WORKFLOW_NOT_PAUSED",
                                "current_status": r["status"],
                            },
                        )
                    payload = json.loads(r["payload"])
                    payload.pop("_scan_to_cad_claim", None)
                    c.execute(
                        "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                        ("RUNNING", json.dumps(payload, sort_keys=True), utc(), wid),
                    )
                    store.event(
                        c, r["project_id"], "WORKFLOW_RESUMED", {"workflow_id": wid}
                    )
                    return {"id": wid, "status": "RUNNING"}
            start_reconstruction_job(r["project_id"], wid, r["status"])
            return {"id": wid, "status": "RUNNING", "resumed_from_saved_stage": True}


    @app.post(
        "/api/v1/workflows/{wid}/cancel",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def cancel_workflow(wid: str) -> dict[str, Any]:
        with reconstruction_lock, store.transaction() as c:
            r = c.execute("SELECT * FROM workflows WHERE id=?", (wid,)).fetchone()
            if not r:
                raise HTTPException(404, detail={"code": "WORKFLOW_NOT_FOUND"})
            ensure_non_adaptive_lifecycle(r)
            if r["type"] == "SMART_GPU_RECONSTRUCTION":
                if r["status"] in ("QUEUED", "PAUSED", "INTERRUPTED"):
                    payload = json.loads(r["payload"])
                    payload.pop("pause_requested", None)
                    payload.pop("cancel_requested", None)
                    c.execute(
                        "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                        ("CANCELLED", json.dumps(payload, sort_keys=True), utc(), wid),
                    )
                    store.event(
                        c,
                        r["project_id"],
                        "RECONSTRUCTION_CANCELLED",
                        {
                            "workflow_id": wid,
                            "last_saved_stage": payload.get("last_saved_stage"),
                        },
                    )
                    return {"id": wid, "status": "CANCELLED"}
                if r["status"] not in ("RUNNING", "PAUSE_REQUESTED"):
                    raise HTTPException(
                        409,
                        detail={
                            "code": "RECONSTRUCTION_JOB_NOT_CANCELLABLE",
                            "current_status": r["status"],
                        },
                    )
                payload = json.loads(r["payload"])
                if c.execute("SELECT 1 FROM artifacts WHERE project_id=? AND candidate_id=? LIMIT 1", (r["project_id"], payload.get("candidate_id"))).fetchone():
                    raise Conflict("RECONSTRUCTION_ALREADY_PUBLISHED")
                payload.pop("pause_requested", None)
                payload["cancel_requested"] = True
                c.execute(
                    "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                    (
                        "CANCEL_REQUESTED",
                        json.dumps(payload, sort_keys=True),
                        utc(),
                        wid,
                    ),
                )
                store.event(
                    c,
                    r["project_id"],
                    "RECONSTRUCTION_CANCEL_REQUESTED",
                    {"workflow_id": wid},
                )
                return {
                    "id": wid,
                    "status": "CANCEL_REQUESTED",
                    "message": "Výpočet se bezpečně zastavuje.",
                }
            if r["status"] in ("COMPLETED", "FAILED_TERMINAL", "CANCELLED"):
                raise HTTPException(
                    409,
                    detail={
                        "code": "WORKFLOW_ALREADY_TERMINAL",
                        "current_status": r["status"],
                    },
                )
            payload = json.loads(r["payload"])
            payload.pop("_scan_to_cad_claim", None)
            c.execute(
                "UPDATE workflows SET status=?,payload=?,updated_at=? WHERE id=?",
                ("CANCELLED", json.dumps(payload, sort_keys=True), utc(), wid),
            )
            store.event(c, r["project_id"], "WORKFLOW_CANCELLED", {"workflow_id": wid})
            return {"id": wid, "status": "CANCELLED"}

    @app.get(
        "/api/v1/projects/{pid}/questions",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def project_questions(pid: str) -> list[dict[str, Any]]:
        with store.connect() as c:
            store.project(c, pid)
            rows = c.execute(
                "SELECT * FROM questions WHERE project_id=? ORDER BY created_at DESC",
                (pid,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "project_id": r["project_id"],
                    "workflow_id": r["workflow_id"],
                    "prompt": r["prompt"],
                    "status": r["status"],
                    "options": json.loads(r["options"]) if r["options"] else None,
                    "answer": r["answer"],
                    "created_at": r["created_at"],
                    "resolved_at": r["resolved_at"],
                }
                for r in rows
            ]

    @app.post(
        "/api/v1/questions/{qid}/resolve",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def resolve_question(
        qid: str, body: QuestionResolveRequest
    ) -> dict[str, Any]:
        with store.connect() as c_read:
            q_pre = c_read.execute(
                "SELECT status, options FROM questions WHERE id=?", (qid,)
            ).fetchone()
            if not q_pre:
                raise HTTPException(404, detail={"code": "QUESTION_NOT_FOUND"})
            if q_pre["status"] != "PENDING":
                raise HTTPException(409, detail={"code": "QUESTION_ALREADY_RESOLVED"})
            try:
                pre_opts = json.loads(q_pre["options"]) if q_pre["options"] else {}
            except (TypeError, ValueError):
                pre_opts = {}
        if isinstance(pre_opts, dict) and "accepted_input_kind" in pre_opts:
            from .adaptive.workflow_service import resolve_adaptive_question

            try:
                return resolve_adaptive_question(
                    store,
                    qid,
                    body.answer,
                    expected_revision=body.expected_revision,
                    reconstruction_threads=reconstruction_threads,
                    run_async=True,
                )
            except ValueError as exc:
                if isinstance(exc, Conflict):
                    raise
                raise HTTPException(422, detail={"code": str(exc)}) from exc

        with store.transaction() as c:
            r = c.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
            if not r:
                raise HTTPException(404, detail={"code": "QUESTION_NOT_FOUND"})
            if r["status"] != "PENDING":
                raise HTTPException(409, detail={"code": "QUESTION_ALREADY_RESOLVED"})
            try:
                options = json.loads(r["options"]) if r["options"] else {}
            except (TypeError, ValueError):
                options = {}
            if isinstance(options, dict) and options.get("field") == "surface_topology":
                try:
                    from .question_contracts import validate_surface_question_answer

                    surface_answer = validate_surface_question_answer(
                        json.loads(body.answer)
                    )
                except (ValueError, TypeError, json.JSONDecodeError) as exc:
                    raise HTTPException(
                        422, detail={"code": "INVALID_SURFACE_ANSWER"}
                    ) from exc
                project_id = r["project_id"]
                workflow_id = r["workflow_id"]
                if not workflow_id:
                    raise HTTPException(
                        409, detail={"code": "QUESTION_WORKFLOW_REQUIRED"}
                    )
                workflow = c.execute(
                    "SELECT * FROM workflows WHERE id=? AND project_id=?",
                    (workflow_id, project_id),
                ).fetchone()
                if not workflow or workflow["status"] != "WAITING_FOR_INPUT":
                    raise HTTPException(409, detail={"code": "WORKFLOW_NOT_WAITING"})
                try:
                    workflow_payload = json.loads(workflow["payload"])
                    source_asset = store.row(
                        c, "assets", options["asset_id"], project_id
                    )
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    raise HTTPException(
                        409, detail={"code": "WORKFLOW_BINDING_INVALID"}
                    ) from exc
                source_state = (
                    workflow_payload.get("scan_to_cad")
                    if isinstance(workflow_payload, dict)
                    else None
                )
                if (
                    source_asset["sha256"] != options.get("asset_sha256")
                    or not isinstance(source_state, dict)
                    or source_state.get("asset_id") != options["asset_id"]
                    or source_state.get("asset_sha256") != options.get("asset_sha256")
                ):
                    raise HTTPException(409, detail={"code": "SOURCE_CHANGED"})
                if surface_answer["intent"] == "ADD_SCAN":
                    try:
                        scan_asset = store.row(
                            c, "assets", surface_answer["asset_id"], project_id
                        )
                    except KeyError as exc:
                        raise HTTPException(
                            422, detail={"code": "REGISTRATION_REQUIRED"}
                        ) from exc
                    if not c.execute(
                        "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
                        (project_id, scan_asset["id"]),
                    ).fetchone():
                        raise HTTPException(
                            422, detail={"code": "REGISTRATION_REQUIRED"}
                        )
                    try:
                        prior_registration = multiscan_asset_provenance(
                            store, project_id, source_asset
                        )
                        resumed_registration = multiscan_asset_provenance(
                            store, project_id, scan_asset
                        )
                    except Corrupt as exc:
                        raise HTTPException(
                            409, detail={"code": "REGISTRATION_INVALID"}
                        ) from exc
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
                        raise HTTPException(
                            422, detail={"code": "REGISTRATION_REQUIRED"}
                        )
                    resume_scan_asset = {
                        "asset_id": scan_asset["id"],
                        "asset_sha256": scan_asset["sha256"],
                    }
                else:
                    resume_scan_asset = {
                        "asset_id": source_asset["id"],
                        "asset_sha256": source_asset["sha256"],
                    }
                project = store.project(c, project_id)
                revision = store.bump(c, project_id, project["revision"])
                workflow_payload.setdefault("resolved_questions", {})[qid] = (
                    surface_answer
                )
                workflow_payload.setdefault("answer_provenance", {})[qid] = (
                    "USER_ASSERTED_NOT_VERIFIED"
                )
                workflow_payload["resume_question_id"] = qid
                workflow_payload["resume_scan_asset"] = resume_scan_asset
                workflow_payload["next_action"] = "RESUME_SCAN_TO_CAD"
                stored_answer = json.dumps(
                    surface_answer, sort_keys=True, allow_nan=False
                )
                c.execute(
                    "UPDATE questions SET status='RESOLVED',answer=?,resolved_at=? WHERE id=? AND status='PENDING'",
                    (stored_answer, utc(), qid),
                )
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
                store.event(
                    c,
                    project_id,
                    "QUESTION_RESOLVED",
                    {
                        "question_id": qid,
                        "answer": surface_answer,
                        "answer_provenance": "USER_ASSERTED_NOT_VERIFIED",
                        "workflow_id": workflow_id,
                    },
                )
                return {
                    "id": qid,
                    "status": "RESOLVED",
                    "answer": surface_answer,
                    "workflow_id": workflow_id,
                    "next_action": "RESUME_SCAN_TO_CAD",
                    "revision": revision,
                }
            c.execute(
                "UPDATE questions SET status=?, answer=?, resolved_at=? WHERE id=?",
                ("RESOLVED", body.answer, utc(), qid),
            )
            store.event(
                c,
                r["project_id"],
                "QUESTION_RESOLVED",
                {"question_id": qid, "answer": body.answer},
            )
            if r["workflow_id"]:
                c.execute(
                    "UPDATE workflows SET status='RUNNING', updated_at=? WHERE id=?",
                    (utc(), r["workflow_id"]),
                )
            return {"id": qid, "status": "RESOLVED", "answer": body.answer}

    @app.get(
        "/api/v1/projects/{pid}/constraints",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def list_constraints(pid: str) -> list[dict[str, Any]]:
        with store.connect() as c:
            store.project(c, pid)
            rows = c.execute(
                "SELECT id, project_id, type, target, operator, value, source, description, created_at FROM constraints WHERE project_id=? ORDER BY created_at ASC",
                (pid,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "project_id": r["project_id"],
                    "type": r["type"],
                    "target": r["target"],
                    "operator": r["operator"],
                    "value": json.loads(r["value"]) if r["value"] else None,
                    "source": r["source"],
                    "description": r["description"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    @app.post(
        "/api/v1/projects/{pid}/constraints",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def add_constraint(
        pid: str, body: ConstraintCreateRequest
    ) -> dict[str, Any]:
        with store.transaction() as c:
            store.check(c, pid, body.expected_revision)
            cid = ident("const")
            c.execute(
                "INSERT INTO constraints(id, project_id, type, target, operator, value, source, description, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    cid,
                    pid,
                    body.type,
                    body.target,
                    body.operator,
                    json.dumps(body.value),
                    body.source,
                    body.description,
                    utc(),
                ),
            )
            new_revision = store.bump(c, pid, body.expected_revision)
            store.event(
                c,
                pid,
                "CONSTRAINT_ADDED",
                {
                    "constraint_id": cid,
                    "type": body.type,
                    "target": body.target,
                    "operator": body.operator,
                },
            )
            return {
                "id": cid,
                "project_id": pid,
                "type": body.type,
                "target": body.target,
                "operator": body.operator,
                "value": body.value,
                "revision": new_revision,
            }

    @app.post(
        "/api/v1/projects/{pid}/constraints/solve",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def solve_constraints(
        pid: str, body: ConstraintSolveRequest | None = None
    ) -> dict[str, Any]:
        with store.transaction() as c:
            store.project(c, pid)
            rows = c.execute(
                "SELECT * FROM constraints WHERE project_id=?", (pid,)
            ).fetchall()
            params = {}
            geom = None
            if body and body.parameters:
                params = body.parameters
            else:
                prop_row = c.execute(
                    "SELECT relative_path FROM proposals WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                    (pid,),
                ).fetchone()
                if prop_row:
                    prop = json.loads(
                        store.path(pid, prop_row["relative_path"]).read_text(
                            encoding="utf-8"
                        )
                    )
                    params = prop.get("parameters", {})
                    geom = prop
                else:
                    params = {
                        "length": 80.0,
                        "width": 40.0,
                        "thickness": 5.0,
                        "hole_diameter": 5.0,
                        "pitch_x": 50.0,
                        "pitch_y": 24.0,
                    }
            cad_ir = body.cad_ir if body and body.cad_ir else None
            if not cad_ir:
                cad_row = c.execute(
                    "SELECT relative_path FROM artifacts WHERE project_id=? AND relative_path LIKE '%.cad.json' ORDER BY created_at DESC LIMIT 1",
                    (pid,),
                ).fetchone()
                if cad_row:
                    try:
                        cad_raw = store.path(pid, cad_row["relative_path"]).read_text(
                            encoding="utf-8"
                        )
                        cad_ir = json.loads(cad_raw)
                    except Exception as err:
                        raise HTTPException(
                            502,
                            detail={
                                "code": "CAD_IR_READ_ERROR",
                                "message": f"Failed reading CAD IR artifact: {err}",
                            },
                        )
            constraints = [
                Constraint(
                    id=r["id"],
                    type=r["type"],
                    target=r["target"],
                    operator=r["operator"],
                    value=json.loads(r["value"]) if r["value"] else None,
                    source=r["source"],
                )
                for r in rows
            ]
            solver = ConstraintSolver(params, constraints, cad_ir=cad_ir, geometry=geom)
            try:
                result = solver.solve()
            except ConstraintConflictError as exc:
                raise HTTPException(
                    409, detail={"code": "CONSTRAINT_CONFLICT", "message": str(exc)}
                )
            store.event(
                c,
                pid,
                "CONSTRAINTS_SOLVED",
                {
                    "parameters_count": len(result["parameters"]),
                    "status": result["status"],
                },
            )
            return result

    @app.post(
        "/api/v1/projects/{pid}/cad/compile",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def compile_cad_ir(pid: str, body: CadCompileRequest) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        candidate_id = ident("cad")
        with tempfile.TemporaryDirectory(prefix="scan2cad-compile-") as tmp:
            stage = Path(tmp)
            ir_path = stage / "input_ir.json"
            out_dir = stage / "output"
            ir_path.write_text(json.dumps(body.cad_ir), encoding="utf-8")
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.cad_worker",
                "--ir",
                str(ir_path),
                "--output",
                str(out_dir),
            ]
            env = {
                k: v
                for k, v in os.environ.items()
                if k.lower()
                in (
                    "path",
                    "home",
                    "userprofile",
                    "systemroot",
                    "windir",
                    "tmp",
                    "temp",
                    "ld_library_path",
                    "virtual_env",
                )
            }
            env["PYTHONPATH"] = "."
            run = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=75,
            )
            if run.returncode != 0:
                raise HTTPException(
                    422,
                    detail={
                        "code": "CAD_COMPILER_REFUSED",
                        "message": run.stdout[-500:] or run.stderr[-500:],
                    },
                )
            val_path = out_dir / "validation.json"
            if not val_path.is_file():
                raise HTTPException(502, detail={"code": "CAD_WORKER_OUTPUT_MISSING"})
            val = json.loads(val_path.read_text(encoding="utf-8"))
            blobs = {p.name: p.read_bytes() for p in out_dir.iterdir() if p.is_file()}
            blobs = with_compiler_lineage(
                candidate_id, blobs, engine="CAD_IR_COMPILER_V1"
            )

            # Explicit compiler input has no bound scan for a deviation claim.

        with store.transaction() as c:
            store.check(c, pid, body.expected_revision)
            data = {}
            written = []
            try:
                for name, raw in blobs.items():
                    artifact_id = ident("artifact")
                    rel = f"cad/{candidate_id}/{name}"
                    digest = store.publish(pid, rel, raw)
                    written.append(rel)
                    c.execute(
                        "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                        (artifact_id, pid, candidate_id, name, rel, digest, utc()),
                    )
                    data[name] = {
                        "id": artifact_id,
                        "sha256": digest,
                        "url": f"/api/v1/projects/{pid}/artifacts/{artifact_id}",
                    }
                revision = store.bump(c, pid, body.expected_revision)
                store.event(
                    c,
                    pid,
                    "CAD_COMPILED",
                    {"candidate_id": candidate_id, "validation_status": val["status"]},
                )
            except BaseException:
                for p_rel in written:
                    store.path(pid, p_rel).unlink(missing_ok=True)
                raise
        return {
            "candidate_id": candidate_id,
            "artifacts": data,
            "validation": val,
            "revision": revision,
            "status": "CAD_BUILT_REVIEW_REQUIRES_INDEPENDENT_OBSERVABILITY",
        }

    @app.post(
        "/api/v1/projects/{pid}/cad/compile-script",
        status_code=201,
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def compile_cad_script(pid: str, body: CadScriptCompileRequest) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("CAD_CONFIRMATION_REQUIRED")
        if not body.script_code or not body.script_code.strip():
            raise HTTPException(422, detail={"code": "EMPTY_SCRIPT_CODE"})
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
        from .worker_protocol import ActiveJob, JobLimits, JobManifest

        candidate_id = ident("cad")
        script_sha256 = hashlib.sha256(body.script_code.encode("utf-8")).hexdigest()
        with tempfile.TemporaryDirectory(prefix="scan2cad-script-compile-") as tmp:
            stage = Path(tmp)
            script_path = stage / "input_script.py"
            out_dir = stage / "output"
            script_path.write_text(body.script_code, encoding="utf-8")
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.cad_worker",
                "--script",
                str(script_path),
                "--output",
                str(out_dir),
            ]
            env = sanitized_worker_environment()
            env["PYTHONPATH"] = str(ROOT)
            worker = ActiveJob(
                JobManifest(
                    job_id=ident("job"),
                    project_id=pid,
                    project_revision=body.expected_revision,
                    tool="cad_script_compile",
                    parameters={"script_sha256": script_sha256},
                    limits=JobLimits(timeout_seconds=75, memory_budget_mb=4096),
                ),
                cmd,
                cwd=stage,
                env=env,
            )
            try:
                worker.start()
                worker.wait(timeout=75)
            except Exception as exc:
                raise HTTPException(
                    422,
                    detail={
                        "code": "CAD_SCRIPT_REFUSED",
                        "message": (getattr(exc, "logs", "") or str(exc))[-500:],
                    },
                ) from exc
            val_path = out_dir / "validation.json"
            if not val_path.is_file():
                raise HTTPException(502, detail={"code": "CAD_WORKER_OUTPUT_MISSING"})
            val = json.loads(val_path.read_text(encoding="utf-8"))
            blobs = {p.name: p.read_bytes() for p in out_dir.iterdir() if p.is_file()}
            blobs = with_compiler_lineage(
                candidate_id, blobs, engine="CAD_SCRIPT_COMPILER_V1"
            )

            # Explicit compiler input has no bound scan for a deviation claim.

        with store.transaction() as c:
            store.check(c, pid, body.expected_revision)
            data = {}
            written = []
            try:
                for name, raw in blobs.items():
                    artifact_id = ident("artifact")
                    rel = f"cad/{candidate_id}/{name}"
                    digest = store.publish(pid, rel, raw)
                    written.append(rel)
                    c.execute(
                        "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                        (artifact_id, pid, candidate_id, name, rel, digest, utc()),
                    )
                    data[name] = {
                        "id": artifact_id,
                        "sha256": digest,
                        "url": f"/api/v1/projects/{pid}/artifacts/{artifact_id}",
                    }
                revision = store.bump(c, pid, body.expected_revision)
                store.event(
                    c,
                    pid,
                    "CAD_SCRIPT_COMPILED",
                    {
                        "candidate_id": candidate_id,
                        "validation_status": val["status"],
                        "script_sha256": script_sha256,
                    },
                )
            except BaseException:
                for p_rel in written:
                    store.path(pid, p_rel).unlink(missing_ok=True)
                raise
        return {
            "candidate_id": candidate_id,
            "artifacts": data,
            "validation": val,
            "revision": revision,
            "status": "CAD_BUILT_REVIEW_REQUIRES_INDEPENDENT_OBSERVABILITY",
        }

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/outliers/preview",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def preview_statistical_outlier_cleaning(
        pid: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .mcp_server import _statistical_outlier_preview_impl

        return _statistical_outlier_preview_impl(
            store,
            pid,
            body.get("asset_id", ""),
            body.get("expected_revision", -1),
            body.get("nb_neighbors", 20),
            body.get("std_ratio", 2.0),
            body.get("protected_indices"),
            body.get("protected_regions"),
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/manual-cut/suggest",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def suggest_manual_cut(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .mcp_server import _manual_fixture_cut_suggest_impl

        return _manual_fixture_cut_suggest_impl(
            store, pid, body.get("asset_id", ""), body.get("expected_revision", -1)
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/manual-cut/propose",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def propose_manual_cut(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .mcp_server import _manual_fixture_cut_propose_impl

        return _manual_fixture_cut_propose_impl(
            store,
            pid,
            body.get("asset_id", ""),
            body.get("expected_revision", -1),
            body.get("point"),
            body.get("normal"),
            body.get("removed_side"),
            body.get("margin", 0.0),
            body.get("excluded_regions"),
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/manual-region/propose",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def propose_manual_region(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("coordinate_frame_id") != "SCAN_CALIBRATED":
            raise HTTPException(422, detail={"code": "MANUAL_REGION_FRAME_REQUIRED"})
        if not isinstance(body.get("source_sha256"), str) or len(body["source_sha256"]) != 64:
            raise HTTPException(422, detail={"code": "MANUAL_REGION_SOURCE_HASH_REQUIRED"})
        from .mcp_server import _manual_fixture_region_propose_impl

        result = _manual_fixture_region_propose_impl(
            store,
            pid,
            body.get("asset_id", ""),
            body.get("expected_revision", -1),
            body.get("remove_strokes"),
            body.get("keep_strokes", []),
            coordinate_frame_id=body["coordinate_frame_id"],
            source_sha256=body["source_sha256"],
        )
        review = result.get("mesh_review") if isinstance(result, dict) else None
        after = review.get("after_preview") if isinstance(review, dict) else None
        points = after.get("display_points") if isinstance(after, dict) else None
        if isinstance(points, list):
            result["after_preview_xyz_mm"] = [coordinate for point in points for coordinate in point]
        return result

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/crop/propose",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def propose_crop_box_cleaning(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .mcp_server import _crop_box_propose_impl

        bounds = body.get("bounds")
        if not isinstance(bounds, dict):
            raise HTTPException(422, detail={"code": "CROP_BOUNDS_REQUIRED"})
        return _crop_box_propose_impl(
            store,
            pid,
            body.get("asset_id", ""),
            body.get("expected_revision", -1),
            bounds,
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/fixture/propose",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def propose_fixture_cleaning(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .mcp_server import _fixture_removal_propose_impl

        return _fixture_removal_propose_impl(
            store,
            pid,
            body.get("part_asset_id", ""),
            body.get("fixture_asset_id", ""),
            body.get("expected_revision", -1),
            body.get("excluded_regions"),
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/symmetry/propose",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def propose_symmetry_cleaning(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .mcp_server import _symmetry_repair_propose_impl

        return _symmetry_repair_propose_impl(
            store,
            pid,
            body.get("asset_id", ""),
            body.get("mode", ""),
            body.get("expected_revision", -1),
            body.get("gizmo", "cross"),
            body.get("plane_point"),
            body.get("plane_normal"),
            body.get("axis_origin"),
            body.get("axis_direction"),
            body.get("excluded_regions", []),
            body.get("cross_origin"),
            body.get("normal_u"),
            body.get("normal_v"),
        )

    @app.get(
        "/api/v1/projects/{pid}/scan-cleaning/{workflow_id}",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def scan_cleaning_status_api(pid: str, workflow_id: str) -> dict[str, Any]:
        from .mcp_server import _scan_cleaning_status_impl

        return _scan_cleaning_status_impl(store, pid, workflow_id)

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/{workflow_id}/resume",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def scan_cleaning_resume_api(
        pid: str, workflow_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .mcp_server import _scan_cleaning_resume_impl

        return _scan_cleaning_resume_impl(
            store,
            pid,
            workflow_id,
            body.get("expected_revision", -1),
            plane_point=body.get("plane_point"),
            plane_normal=body.get("plane_normal"),
            axis_origin=body.get("axis_origin"),
            axis_direction=body.get("axis_direction"),
            excluded_regions=body.get("excluded_regions"),
            cross_origin=body.get("cross_origin"),
            normal_u=body.get("normal_u"),
            normal_v=body.get("normal_v"),
            clarification_answer=body.get("clarification_answer"),
            remove_strokes=body.get("remove_strokes"),
            keep_strokes=body.get("keep_strokes"),
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/{workflow_id}/confirm",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def scan_cleaning_confirm_api(
        pid: str, workflow_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .mcp_server import _scan_cleaning_confirm_impl

        return _scan_cleaning_confirm_impl(
            store,
            pid,
            workflow_id,
            body.get("expected_revision", -1),
            body.get("confirmed") is True,
            body.get("retained_indices"),
            body.get("axis_origin"),
            body.get("axis_direction"),
            body.get("mesh_mask_sha256"),
            body.get("proposal_sha256"),
        )

    @app.post(
        "/api/v1/projects/{pid}/scan-cleaning/{workflow_id}/reject",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def scan_cleaning_reject_api(
        pid: str, workflow_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        from .cleaning_proposal import cleaning_proposal_sha256

        if set(body) != {"expected_revision", "proposal_sha256"}:
            raise HTTPException(422, detail={"code": "CLEANING_REJECTION_INVALID"})
        revision, proposal_sha = body.get("expected_revision"), body.get("proposal_sha256")
        if (not isinstance(revision, int) or isinstance(revision, bool) or
                not isinstance(proposal_sha, str)):
            raise HTTPException(422, detail={"code": "CLEANING_REJECTION_INVALID"})
        with store.transaction() as c:
            store.check(c, pid, revision)
            row = c.execute(
                "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
                (workflow_id, pid),
            ).fetchone()
            if row is None or row["type"] != "MANUAL_FIXTURE_REGION":
                raise HTTPException(404, detail={"code": "CLEANING_WORKFLOW_NOT_FOUND"})
            payload = json.loads(row["payload"])
            if cleaning_proposal_sha256(payload) != proposal_sha:
                raise Conflict("SCAN_CLEANING_PROPOSAL_STALE")
            if row["status"] not in {"REVIEW_REQUIRED", "NEEDS_CLARIFICATION"}:
                raise Conflict("SCAN_CLEANING_WORKFLOW_NOT_REJECTABLE")
            c.execute(
                "UPDATE workflows SET status='DISMISSED',updated_at=? WHERE id=? AND project_id=?",
                (utc(), workflow_id, pid),
            )
            revision = store.bump(c, pid, revision)
            store.event(c, pid, "SCAN_CLEANING_REJECTED", {"workflow_id": workflow_id})
        return {"status": "DISMISSED", "workflow_id": workflow_id, "revision": revision}

    def studio_stage_response(
        pid: str, stage: str, stage_index: int, source: str, updated_at: str
    ) -> StudioStageResponse:
        pipeline: list[StudioPipelineStage] = [
            {
                "index": 0,
                "name": "scan",
                "title": "1. Add scans",
                "description": "Import a scan or capture additional views of your object",
            },
            {
                "index": 1,
                "name": "clean",
                "title": "2. Prepare",
                "description": "Confirm scale, align views and review optional cleanup",
            },
            {
                "index": 2,
                "name": "cad",
                "title": "3. Build",
                "description": "Create a model from the confirmed source and review progress",
            },
            {
                "index": 3,
                "name": "inspect_export",
                "title": "4. Review & export",
                "description": "Compare the result, review uncertain areas and choose an available export",
            },
        ]
        stage_tools = {
            "scan": ["realtime_streamer", "in_hand_capture", "source_overlay"],
            "clean": ["crop_box", "point_brush", "undo_manager"],
            "cad": ["feature_lines", "direct_modeler", "cad_reconstruct"],
            "inspect_export": [
                "heatmap_viewer",
                "virtual_caliper",
                "radius_gauge",
                "export_cad",
            ],
        }
        return {
            "project_id": pid,
            "stage": stage,
            "stage_index": stage_index,
            "source": source,
            "active_tools": stage_tools.get(stage, stage_tools["scan"]),
            "updated_at": updated_at,
            "pipeline": pipeline,
        }

    @app.get(
        "/api/v1/projects/{pid}/studio/stage",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def get_studio_stage(pid: str) -> StudioStageResponse:
        with store.connect() as c:
            proj = c.execute(
                "SELECT id, name FROM projects WHERE id=?", (pid,)
            ).fetchone()
            if proj is None:
                raise HTTPException(404, detail={"code": "PROJECT_NOT_FOUND"})
            row = c.execute(
                "SELECT payload, created_at FROM events WHERE project_id=? AND type='STUDIO_STAGE_TRANSITION' ORDER BY sequence DESC LIMIT 1",
                (pid,),
            ).fetchone()
        if row is not None:
            data = json.loads(row["payload"])
            stage = data.get("stage", "scan")
            stage_index = data.get("stage_index", 0)
            source = data.get("source", "unknown")
            updated_at = row["created_at"]
        else:
            stage = "scan"
            stage_index = 0
            source = "initial"
            updated_at = utc()

        return studio_stage_response(pid, stage, stage_index, source, updated_at)

    @app.post(
        "/api/v1/projects/{pid}/studio/stage",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def set_studio_stage(pid: str, body: dict[str, object]) -> StudioStageResponse:
        if not isinstance(body, dict):
            raise HTTPException(422, detail={"code": "INVALID_STAGE_PAYLOAD"})
        stage_name = body.get("stage", "scan")
        if not isinstance(stage_name, str):
            raise HTTPException(422, detail={"code": "INVALID_STAGE_NAME"})
        stage = stage_name.lower()
        valid_stages = ("scan", "clean", "cad", "inspect_export")
        if stage not in valid_stages:
            raise HTTPException(422, detail={"code": "INVALID_STAGE_NAME"})
        stage_index = body.get("stage_index")
        expected_stage_index = valid_stages.index(stage)
        if stage_index is None:
            stage_index = expected_stage_index
        elif (
            isinstance(stage_index, bool)
            or not isinstance(stage_index, int)
            or stage_index != expected_stage_index
        ):
            raise HTTPException(422, detail={"code": "INVALID_STAGE_INDEX"})
        source = str(body.get("source", "desktop"))[:32]

        with store.transaction() as c:
            proj = c.execute(
                "SELECT id, name FROM projects WHERE id=?", (pid,)
            ).fetchone()
            if proj is None:
                raise HTTPException(404, detail={"code": "PROJECT_NOT_FOUND"})
            payload = {"stage": stage, "stage_index": stage_index, "source": source}
            updated_at = store.event(c, pid, "STUDIO_STAGE_TRANSITION", payload)

        return studio_stage_response(pid, stage, stage_index, source, updated_at)

    @app.post(
        "/api/v1/projects/{pid}/clean",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def clean_scan_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .auto_cleaning import auto_clean_hobby_scan, AutoCleaningError

        pts = np.asarray(body.get("points", []), dtype=np.float64)
        faces_in = body.get("faces")
        faces = np.asarray(faces_in, dtype=np.int64) if faces_in is not None else None
        std_ratio = float(body.get("std_ratio", 2.0))
        close_holes = bool(body.get("close_holes", True))
        smooth_iterations = int(body.get("smooth_iterations", 0))
        snap_primitives = bool(body.get("snap_primitives", False))
        heal_symmetry = bool(body.get("heal_symmetry", False))
        try:
            res = auto_clean_hobby_scan(
                pts,
                faces=faces,
                std_ratio=std_ratio,
                close_holes=close_holes,
                smooth_iterations=smooth_iterations,
                snap_primitives=snap_primitives,
                heal_symmetry=heal_symmetry,
            )
            safe_sor = {
                k: v for k, v in res["sor_metrics"].items() if k != "inlier_mask"
            }
            return {
                "points_count": len(res["points"]),
                "sor_metrics": safe_sor,
                "hole_metrics": res["hole_metrics"],
                "symmetry_metrics": res.get("symmetry_metrics", {}),
                "primitive_snap_metrics": res.get("primitive_snap_metrics", {}),
                "cleaned_success": res["cleaned_success"],
                "quality_status": res["quality_status"],
            }
        except AutoCleaningError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @app.post(
        "/api/v1/projects/{pid}/sketch/slice",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def sketch_slice_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .cad_sketcher import slice_point_cloud_plane

        try:
            p_pt = np.asarray(body.get("plane_point", [0, 0, 0]), dtype=np.float64)
            p_norm = np.asarray(body.get("plane_normal", [0, 0, 1]), dtype=np.float64)
            thickness = float(body.get("thickness_mm", 1.0))
            pts = body.get("points")
            if pts is None:
                pts = np.zeros((0, 3), dtype=np.float64)
            else:
                pts = np.asarray(pts, dtype=np.float64)
            res = slice_point_cloud_plane(pts, p_pt, p_norm, thickness_mm=thickness)
            return {
                "point_count": res["point_count"],
                "points_2d": res["points_2d"].tolist()
                if isinstance(res["points_2d"], np.ndarray)
                else res["points_2d"],
                "plane_point": res["plane_point"],
                "plane_normal": res["plane_normal"],
                "u_axis": res["u_axis"],
                "v_axis": res["v_axis"],
            }
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, detail={"code": "INVALID_INPUT"}) from exc

    @app.post(
        "/api/v1/projects/{pid}/sketch/fit",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def sketch_fit_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .cad_sketcher import (
            fit_slice_line,
            fit_slice_circle,
            fit_slice_arc,
            SketcherError,
        )

        try:
            prim_type = body.get("primitive_type", "line").lower()
            pts_2d = np.asarray(body.get("points_2d", []), dtype=np.float64)
            if prim_type == "circle":
                return fit_slice_circle(pts_2d)
            elif prim_type == "arc":
                return fit_slice_arc(pts_2d)
            else:
                return fit_slice_line(pts_2d)
        except (SketcherError, ValueError, TypeError) as exc:
            detail_code = (
                str(exc) if isinstance(exc, SketcherError) else "INVALID_INPUT"
            )
            raise HTTPException(422, detail={"code": detail_code}) from exc

    @app.post(
        "/api/v1/projects/{pid}/sketch/compile",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def sketch_compile_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .cad_sketcher import compile_sketch_to_cadquery, SketcherError

        try:
            entities = body.get("entities", [])
            depth = float(body.get("depth_mm", 10.0))
            op = body.get("operation", "extrude")
            res = compile_sketch_to_cadquery(entities, depth_mm=depth, operation=op)
            return {
                "is_solid": res["is_solid"],
                "volume_mm3": res["volume_mm3"],
                "surface_area_mm2": res["surface_area_mm2"],
                "python_code": res["python_code"],
                "step_bytes_len": len(res["step_bytes"]),
            }
        except (SketcherError, ValueError, TypeError) as exc:
            detail_code = (
                str(exc) if isinstance(exc, SketcherError) else "INVALID_INPUT"
            )
            raise HTTPException(422, detail={"code": detail_code}) from exc

    @app.post(
        "/api/v1/projects/{pid}/cad/auto-surface",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def cad_auto_surface_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .auto_surfacing import fit_auto_surface_solid, AutoSurfacingError

        try:
            pts = np.asarray(body.get("points", []), dtype=np.float64)
            target_patches = int(body.get("target_patches", 16))
            closed_solid = bool(body.get("closed_solid", True))
            hybrid = bool(body.get("hybrid", True))
            res = fit_auto_surface_solid(
                pts,
                target_patches=target_patches,
                closed_solid=closed_solid,
                hybrid=hybrid,
            )
            return {
                "is_solid": res["is_solid"],
                "topology": res["topology"],
                "patch_count": res["patch_count"],
                "surface_area_mm2": res["surface_area_mm2"],
                "volume_mm3": res["volume_mm3"],
                "rms_residual_mm": res["rms_residual_mm"],
                "step_bytes_len": len(res["step_bytes"]),
            }
        except (AutoSurfacingError, ValueError, TypeError) as exc:
            detail_code = (
                str(exc) if isinstance(exc, AutoSurfacingError) else "INVALID_INPUT"
            )
            raise HTTPException(422, detail={"code": detail_code}) from exc

    @app.post(
        "/api/v1/projects/{pid}/cad/generic-brep",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def cad_generic_brep_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .generic_brep_reconstruction import (
            reconstruct_generic_brep,
            GenericBRepError,
        )

        try:
            pts = np.asarray(body.get("points", []), dtype=np.float64)
            res = reconstruct_generic_brep(pts)
            return {
                "is_solid": res["is_solid"],
                "reconstruction_mode": res["reconstruction_mode"],
                "planes_count": res["planes_count"],
                "cylinders_count": res["cylinders_count"],
                "cylinders_cut": res["cylinders_cut"],
                "volume_mm3": res["volume_mm3"],
                "step_bytes_len": len(res["step_bytes"]),
            }
        except (GenericBRepError, ValueError, TypeError) as exc:
            detail_code = (
                str(exc) if isinstance(exc, GenericBRepError) else "INVALID_INPUT"
            )
            raise HTTPException(422, detail={"code": detail_code}) from exc

    @app.post(
        "/api/v1/projects/{pid}/slicer/open",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def slicer_open_api(pid: str, body: dict[str, Any]) -> dict[str, Any]:
        from .slicer_integration import open_in_slicer, SlicerIntegrationError

        with store.connect() as c:
            store.project(c, pid)
        slicer = body.get("slicer", "bambu")
        model_path = body.get("model_path")
        dry_run = bool(body.get("dry_run", False))
        if not model_path:
            raise HTTPException(422, detail={"code": "MODEL_PATH_REQUIRED"})
        try:
            return open_in_slicer(model_path, slicer_name=slicer, dry_run=dry_run)
        except SlicerIntegrationError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @app.post(
        "/api/v1/projects/{pid}/export/3mf",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def export_3mf_api(pid: str, body: dict[str, Any]) -> Response:
        import io
        from urllib.parse import quote
        import trimesh
        from .threemf_export import export_3mf_bytes, ThreeMfExportError

        candidate_id = body.get("candidate_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise HTTPException(422, detail={"code": "CANDIDATE_ID_REQUIRED"})
        title = body.get("title", "Scan2CAD Model")
        if not isinstance(title, str) or len(title) > 255 or "\x00" in title:
            raise HTTPException(422, detail={"code": "INVALID_3MF_TITLE"})

        with store.connect() as c:
            store.project(c, pid)
            kinds, docs = candidate_documents(
                c, pid, candidate_id, verify_payloads=True
            )
        lineage = docs["lineage.json"]
        validation = docs["validation.json"]
        if (
            lineage.get("status") != "USER_CONFIRMED"
            or validation.get("status") != "VALID"
            or validation.get("is_valid") is not True
            or validation.get("step_roundtrip_valid") is not True
            or type(validation.get("solid_count")) is not int
            or validation["solid_count"] < 1
        ):
            raise HTTPException(
                409, detail={"code": "CANDIDATE_NOT_MANUFACTURING_READY"}
            )

        try:
            mesh_raw = store.read_checked(
                pid, kinds["model.stl"]["relative_path"], kinds["model.stl"]["sha256"]
            )
            mesh = trimesh.load(
                io.BytesIO(mesh_raw), file_type="stl", force="mesh", process=True
            )
            if (
                not isinstance(mesh, trimesh.Trimesh)
                or mesh.is_empty
                or not mesh.is_watertight
                or not mesh.is_winding_consistent
            ):
                raise ThreeMfExportError(
                    "Candidate STL must be a closed, consistently wound mesh"
                )
            pkg_bytes = export_3mf_bytes(
                np.asarray(mesh.vertices, dtype=np.float64),
                np.asarray(mesh.faces, dtype=np.int64),
                title=title,
            )
            return Response(
                content=pkg_bytes,
                media_type="application/vnd.ms-package.3dmanufacturing-3dmodel+xml",
                headers={
                    "Content-Disposition": (
                        'attachment; filename="scan2cad-model.3mf"; '
                        f"filename*=UTF-8''{quote(title, safe='')}.3mf"
                    ),
                    "X-Scan2CAD-Candidate-ID": candidate_id,
                    "X-Scan2CAD-Candidate-SHA256": kinds["model.stl"]["sha256"],
                    "Cache-Control": "no-store",
                },
            )
        except (ThreeMfExportError, ValueError, TypeError, OSError) as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @app.get(
        "/api/v1/projects/{pid}/octree/meta",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def octree_meta_api(pid: str) -> dict[str, Any]:
        oct_dir = store.root / "project_files" / pid / "octree"
        meta_file = oct_dir / "octree.json"
        if not meta_file.is_file():
            raise HTTPException(404, detail={"code": "OCTREE_NOT_BUILT"})
        metadata = json.loads(meta_file.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            raise HTTPException(500, detail={"code": "OCTREE_METADATA_INVALID"})
        return metadata

    @app.get(
        "/api/v1/projects/{pid}/octree/node/{node_id}",
        dependencies=[Depends(auth)],
        response_model=None,
    )
    def octree_node_api(pid: str, node_id: str) -> Response:
        from .pointcloud_octree import PointCloudOctreeBuilder, OctreeError

        oct_dir = store.root / "project_files" / pid / "octree"
        builder = PointCloudOctreeBuilder(oct_dir)
        try:
            tile_bytes = builder.get_node_bytes(node_id)
            return Response(content=tile_bytes, media_type="application/octet-stream")
        except OctreeError as exc:
            raise HTTPException(404, detail={"code": str(exc)}) from exc

    # VR preview uses exactly the existing bounded scan/CAD preview engines.
    from .quest_workspace_api import register_quest_workspace_routes

    register_quest_workspace_routes(
        app, store, auth, scan_viewer_preview, candidate_preview
    )

    def studio_entry(request: Request) -> FileResponse:
        response = FileResponse(studio_web_root / "index.html", media_type="text/html")
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(
            key="scan2cad_session",
            value=token,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/api/v1",
        )
        return response

    app.add_api_route("/studio", studio_entry, methods=["GET"], include_in_schema=False)
    app.add_api_route(
        "/studio/", studio_entry, methods=["GET"], include_in_schema=False
    )
    app.mount(
        "/studio", StaticFiles(directory=studio_web_root, html=True), name="studio"
    )
    return app
