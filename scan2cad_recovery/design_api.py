"""Design Around Scan [D] API: immutable proposal, separate approval, native guard build.

This narrow template does not prove complete surface clearance or physical
mountability. All resulting checks remain UNKNOWN_DUE_TO_INCOMPLETE_SCAN.
"""

from __future__ import annotations
import hashlib, json, math, os, subprocess, sys, tempfile
import sqlite3
from pathlib import Path
from typing import Any, Callable, Literal
from fastapi import Depends, FastAPI, HTTPException
from pydantic import Field, field_validator, model_validator
from .contracts import Strict
from .design_around import DesignError, validate_mounting_points
from .store import Conflict, Corrupt, Store, ident, sha, utc
from .frame_registration import registered_document
from .worker_environment import sanitized_worker_environment

ROOT = Path(__file__).resolve().parent.parent


class ForbiddenVolume(Strict):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[\w -]+$")
    min_xyz_mm: list[float] = Field(min_length=3, max_length=3)
    max_xyz_mm: list[float] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def check(self) -> ForbiddenVolume:
        if any(
            not math.isfinite(v) or abs(v) > 100_000
            for v in self.min_xyz_mm + self.max_xyz_mm
        ) or any(a >= b for a, b in zip(self.min_xyz_mm, self.max_xyz_mm)):
            raise ValueError("INVALID_FORBIDDEN_BOUNDS")
        return self


class MountingPoint(Strict):
    x_mm: float
    y_mm: float

    @model_validator(mode="after")
    def finite(self) -> MountingPoint:
        if not all(
            math.isfinite(v) and abs(v) < 100_000 for v in (self.x_mm, self.y_mm)
        ):
            raise ValueError("INVALID_MOUNTING_POINT")
        return self


class DesignProposalRequest(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    reference_frame_confirmed: bool
    template: Literal[
        "NON_CONTACT_RECTANGULAR_GUARD_V1", "MOUNTING_ADAPTER_PLATE_V1"
    ] = "NON_CONTACT_RECTANGULAR_GUARD_V1"
    clearance_mm: float = Field(default=0.3, ge=0.05, le=20)
    wall_mm: float = Field(default=4.0, ge=2, le=30)
    guard_height_mm: float = Field(default=8.0, gt=0, le=500)
    hole_diameter_mm: float = Field(default=2.0, ge=0.5, le=25)
    assembly_travel_mm: float = Field(default=25.0, ge=1, le=1000)
    assembly_direction: Literal["APPROACH_NEG_Z"] = "APPROACH_NEG_Z"
    standoff_height_mm: float = Field(default=10.0, ge=2, le=100)
    plate_thickness_mm: float = Field(default=5.0, ge=2, le=50)
    margin_mm: float = Field(default=5.0, ge=1, le=50)
    forbidden_volumes: list[ForbiddenVolume] = Field(
        default_factory=list, max_length=24
    )

    @field_validator(
        "clearance_mm",
        "wall_mm",
        "guard_height_mm",
        "hole_diameter_mm",
        "assembly_travel_mm",
        "standoff_height_mm",
        "plate_thickness_mm",
        "margin_mm",
    )
    @classmethod
    def finite(cls: type[DesignProposalRequest], v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NONFINITE_DESIGN_PARAMETER")
        return v


class DesignBuildRequest(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    design_proposal_id: str
    mounting_points: list[MountingPoint] = Field(min_length=4, max_length=4)
    user_confirmed: bool
    acknowledge_incomplete_scan: bool


def install_routes(
    app: FastAPI, store: Store, auth: Callable[..., Any]
) -> None:
    """Register routes on an existing token-protected, loopback-only app."""

    def read_design_proposal(
        c: sqlite3.Connection, pid: str, proposal_id: str, asset_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        row = store.row(c, "design_proposals", proposal_id, pid)
        if row["asset_id"] != asset_id:
            raise Conflict("DESIGN_PROPOSAL_ASSET_MISMATCH")
        raw = store.read_checked(pid, row["relative_path"], row["sha256"])
        try:
            doc = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise Corrupt("INVALID_DESIGN_PROPOSAL_JSON") from exc
        if (
            doc.get("design_proposal_id") != proposal_id
            or doc.get("source_asset_id") != asset_id
            or doc.get("source_sha256") != row["source_sha256"]
            or doc.get("status") != "REVIEW_REQUIRED"
        ):
            raise Corrupt("DESIGN_PROPOSAL_PROVENANCE_MISMATCH")
        return row, doc

    @app.post(
        "/api/v1/projects/{pid}/design-around/propose",
        status_code=201,
        dependencies=[Depends(auth)],
    )
    def design_propose(pid: str, body: DesignProposalRequest) -> dict[str, Any]:
        if not body.reference_frame_confirmed:
            raise Conflict("REFERENCE_FRAME_CONFIRMATION_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            asset = store.row(c, "assets", body.asset_id, pid)
            calibration = c.execute(
                "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if calibration is None:
                raise Conflict("CALIBRATION_REQUIRED")
            if calibration["reference_id"] == "CAD_EXPORT_MM":
                raise Conflict("DERIVED_SOURCE_NOT_PHYSICAL_SCAN")
            raw = store.read_checked(pid, asset["relative_path"], asset["sha256"])
            scale = float(calibration["scale"])
            reference = calibration["reference_id"]
            reg, reg_sha = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], scale
            )
        with tempfile.TemporaryDirectory(prefix="scan2cad-design-input-") as t:
            stage = Path(t)
            source = stage / ("scan." + asset["kind"])
            source.write_bytes(raw)
            parameters = stage / "config.json"
            output = stage / "proposal.json"
            parameters.write_text(
                json.dumps(
                    {
                        "clearance_mm": body.clearance_mm,
                        "wall_mm": body.wall_mm,
                        "guard_height_mm": body.guard_height_mm,
                        "hole_diameter_mm": body.hole_diameter_mm,
                        "assembly_travel_mm": body.assembly_travel_mm,
                        "template": body.template,
                        "standoff_height_mm": body.standoff_height_mm,
                        "plate_thickness_mm": body.plate_thickness_mm,
                        "margin_mm": body.margin_mm,
                        "forbidden_volumes": [
                            f.model_dump() for f in body.forbidden_volumes
                        ],
                        "registration": reg,
                    },
                    allow_nan=False,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            env = sanitized_worker_environment()
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.design_geometry_worker",
                "--source",
                str(source),
                "--kind",
                asset["kind"],
                "--scale",
                str(scale),
                "--config",
                str(parameters),
                "--output",
                str(output),
            ]
            try:
                run = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=35,
                )
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(
                    504, detail={"code": "DESIGN_PROPOSAL_TIMEOUT"}
                ) from exc
            if (
                run.returncode != 0
                or not output.is_file()
                or output.stat().st_size > 100_000
            ):
                raise HTTPException(
                    422,
                    detail={
                        "code": "DESIGN_PROPOSAL_REFUSED",
                        "message": run.stdout[-400:],
                    },
                )
            try:
                plan = json.loads(output.read_text(encoding="utf-8"))
            except (ValueError, TypeError) as exc:
                raise HTTPException(
                    502, detail={"code": "DESIGN_WORKER_JSON_INVALID"}
                ) from exc
            plan_template = plan.get("template")
            if (
                plan.get("status") != "REVIEW_REQUIRED"
                or plan_template
                not in ("NON_CONTACT_RECTANGULAR_GUARD_V1", "MOUNTING_ADAPTER_PLATE_V1")
                or plan.get("collision_result")
                not in ("POSSIBLE_COLLISION", "UNKNOWN_DUE_TO_INCOMPLETE_SCAN")
                or plan.get("reference_surface_coverage") != "UNKNOWN"
                or len(plan.get("suggested_mounting_points", [])) != 4
            ):
                raise HTTPException(
                    502, detail={"code": "DESIGN_WORKER_SEMANTICS_INVALID"}
                )
            if (
                plan_template == "NON_CONTACT_RECTANGULAR_GUARD_V1"
                and plan.get("assembly_direction") != "APPROACH_NEG_Z"
            ):
                raise HTTPException(
                    502, detail={"code": "DESIGN_WORKER_SEMANTICS_INVALID"}
                )
        sampling = plan.pop("source_sampling")
        proposal_id = ident("dprop")
        document = {
            **plan,
            "design_proposal_id": proposal_id,
            "source_asset_id": body.asset_id,
            "source_sha256": asset["sha256"],
            "scale_mm_per_source_unit": scale,
            "calibration_reference": reference,
            "source_sampling": sampling,
            "explicit_user_frame_confirmation": True,
            "registration_sha256": reg_sha,
            "source_frame_id": "PART_LOCAL" if reg else "SCAN_CALIBRATED",
        }
        blob = (
            json.dumps(
                document, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2
            )
            + "\n"
        ).encode()
        relative = f"design_proposals/{proposal_id}.json"
        with store.transaction() as c:
            store.check(c, pid, body.expected_revision)
            updated = store.row(c, "assets", body.asset_id, pid)
            cal = c.execute(
                "SELECT scale,reference_id FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if (
                updated["sha256"] != asset["sha256"]
                or cal is None
                or cal["scale"] != scale
                or cal["reference_id"] != reference
            ):
                raise Conflict("DESIGN_SOURCE_OR_CALIBRATION_CHANGED")
            active_sha = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], scale
            )[1]
            if active_sha != reg_sha:
                raise Conflict("DESIGN_FRAME_CHANGED")
            digest = store.publish(pid, relative, blob)
            try:
                c.execute(
                    "INSERT INTO design_proposals(id,project_id,asset_id,relative_path,sha256,source_sha256,scale,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        proposal_id,
                        pid,
                        body.asset_id,
                        relative,
                        digest,
                        asset["sha256"],
                        scale,
                        utc(),
                    ),
                )
                revision = store.bump(c, pid, body.expected_revision)
                store.event(
                    c,
                    pid,
                    "DESIGN_AROUND_PROPOSED",
                    {
                        "proposal_id": proposal_id,
                        "asset_id": body.asset_id,
                        "collision_result": plan["collision_result"],
                        "status": plan["status"],
                    },
                )
            except BaseException:
                store.path(pid, relative).unlink(missing_ok=True)
                raise
        return {**document, "sha256": digest, "revision": revision}

    @app.get(
        "/api/v1/projects/{pid}/design-around/proposals", dependencies=[Depends(auth)]
    )
    def list_design_proposals(
        pid: str, asset_id: str
    ) -> list[dict[str, Any]]:
        with store.connect() as c:
            store.row(c, "assets", asset_id, pid)
            rows = c.execute(
                "SELECT id FROM design_proposals WHERE project_id=? AND asset_id=? ORDER BY created_at DESC,id DESC LIMIT 20",
                (pid, asset_id),
            ).fetchall()
            result = []
            for row in rows:
                record, doc = read_design_proposal(c, pid, row["id"], asset_id)
                result.append({**doc, "sha256": record["sha256"]})
            return result

    @app.post(
        "/api/v1/projects/{pid}/design-around/build",
        status_code=201,
        dependencies=[Depends(auth)],
    )
    def design_build(pid: str, body: DesignBuildRequest) -> dict[str, Any]:
        if not body.user_confirmed:
            raise Conflict("DESIGN_CONFIRMATION_REQUIRED")
        if not body.acknowledge_incomplete_scan:
            raise Conflict("INCOMPLETE_SCAN_ACKNOWLEDGEMENT_REQUIRED")
        with store.connect() as c:
            store.check(c, pid, body.expected_revision)
            row, doc = read_design_proposal(
                c, pid, body.design_proposal_id, body.asset_id
            )
            if doc["collision_result"] == "POSSIBLE_COLLISION":
                raise Conflict("ASSEMBLY_COLLISION_BLOCKS_BUILD")
            asset = store.row(c, "assets", body.asset_id, pid)
            cal = c.execute(
                "SELECT scale,reference_id FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if (
                asset["sha256"] != doc["source_sha256"]
                or cal is None
                or cal["scale"] != doc["scale_mm_per_source_unit"]
                or cal["reference_id"] != doc["calibration_reference"]
            ):
                raise Conflict("DESIGN_SOURCE_OR_CALIBRATION_CHANGED")
            active_frame = registered_document(
                store, c, pid, body.asset_id, asset["sha256"], float(cal["scale"])
            )[1]
            if doc.get("registration_sha256") != active_frame:
                raise Conflict("DESIGN_PROPOSAL_FRAME_STALE")
            store.read_checked(pid, asset["relative_path"], asset["sha256"])
        points = validate_mounting_points(
            doc, [p.model_dump() for p in body.mounting_points]
        )
        design_id = ident("design")
        lineage = {
            "schema_version": 1,
            "design_id": design_id,
            "source_asset_id": body.asset_id,
            "source_sha256": doc["source_sha256"],
            "design_proposal_id": body.design_proposal_id,
            "design_proposal_sha256": row["sha256"],
            "status": "USER_CONFIRMED",
            "mounting_points": points,
            "incomplete_scan_acknowledged": True,
            "coverage_status": "UNKNOWN",
            "registration_sha256": doc.get("registration_sha256"),
        }
        with tempfile.TemporaryDirectory(prefix="scan2cad-design-worker-") as t:
            folder = Path(t)
            payload = folder / "input.json"
            out = folder / "output"
            payload.write_text(
                json.dumps(
                    {"plan": doc, "mounting_points": points},
                    sort_keys=True,
                    allow_nan=False,
                )
            )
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
            cmd = [
                sys.executable,
                "-m",
                "scan2cad_recovery.design_worker",
                "--input",
                str(payload),
                "--output",
                str(out),
            ]
            try:
                run = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=75,
                )
            except subprocess.TimeoutExpired as exc:
                raise HTTPException(
                    504, detail={"code": "DESIGN_WORKER_TIMEOUT"}
                ) from exc
            if run.returncode != 0:
                raise HTTPException(
                    422,
                    detail={
                        "code": "DESIGN_WORKER_REFUSED",
                        "message": run.stdout[-400:],
                    },
                )
            files = (
                "guard.step",
                "guard.stl",
                "guard.py",
                "design.cad.json",
                "collision_report.json",
            )
            if any(
                not (out / name).is_file() or (out / name).stat().st_size > 10_000_000
                for name in files
            ):
                raise HTTPException(502, detail={"code": "INCOMPLETE_DESIGN_OUTPUT"})
            blobs = {name: (out / name).read_bytes() for name in files}
            try:
                result = json.loads(blobs["collision_report.json"])
                ir = json.loads(blobs["design.cad.json"])
            except ValueError as exc:
                raise HTTPException(
                    502, detail={"code": "INVALID_DESIGN_WORKER_OUTPUT"}
                ) from exc
            if (
                result.get("status") != "UNKNOWN_DUE_TO_INCOMPLETE_SCAN"
                or not result.get("step_reimport")
                or result.get("solid_count") != 1
                or ir.get("source_scan_coverage") != "UNKNOWN"
                or ir.get("parameters", {}).get("mounting_points") != points
            ):
                raise HTTPException(
                    502, detail={"code": "DESIGN_WORKER_RESULT_MISMATCH"}
                )
            blobs["design.lineage.json"] = (
                json.dumps(lineage, sort_keys=True, allow_nan=False, indent=2) + "\n"
            ).encode()
            with store.transaction() as c:
                store.check(c, pid, body.expected_revision)
                refreshed, checked = read_design_proposal(
                    c, pid, body.design_proposal_id, body.asset_id
                )
                if refreshed["sha256"] != row["sha256"]:
                    raise Conflict("DESIGN_PROPOSAL_STALE")
                active_asset = store.row(c, "assets", body.asset_id, pid)
                active_scale = c.execute(
                    "SELECT scale FROM calibrations WHERE asset_id=?", (body.asset_id,)
                ).fetchone()
                active_sha = registered_document(
                    store,
                    c,
                    pid,
                    body.asset_id,
                    active_asset["sha256"],
                    float(active_scale["scale"]),
                )[1]
                if doc.get("registration_sha256") != active_sha:
                    raise Conflict("DESIGN_PROPOSAL_FRAME_STALE")
                published = []
                artifacts = {}
                try:
                    for name, contents in blobs.items():
                        aid = ident("artifact")
                        relative = f"designs/{design_id}/{name}"
                        digest = store.publish(pid, relative, contents)
                        published.append(relative)
                        c.execute(
                            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                            (aid, pid, design_id, name, relative, digest, utc()),
                        )
                        artifacts[name] = {
                            "id": aid,
                            "url": f"/api/v1/projects/{pid}/artifacts/{aid}",
                            "sha256": digest,
                        }
                    revision = store.bump(c, pid, body.expected_revision)
                    store.event(
                        c,
                        pid,
                        "DESIGN_AROUND_BUILT",
                        {
                            "design_id": design_id,
                            "proposal_id": body.design_proposal_id,
                            "validation_status": result["status"],
                            "source_asset_id": body.asset_id,
                        },
                    )
                except BaseException:
                    for name in published:
                        store.path(pid, name).unlink(missing_ok=True)
                    raise
        return {
            "design_id": design_id,
            "status": "BUILT_UNVERIFIED",
            "clearance_result": "UNKNOWN_DUE_TO_INCOMPLETE_SCAN",
            "validation": result,
            "artifacts": artifacts,
            "revision": revision,
        }

    @app.get(
        "/api/v1/projects/{pid}/design-around/candidates", dependencies=[Depends(auth)]
    )
    def list_design_candidates(pid: str) -> list[dict[str, Any]]:
        with store.connect() as c:
            store.project(c, pid)
            rows = c.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id LIKE 'design-%' ORDER BY created_at,id",
                (pid,),
            ).fetchall()
            found: dict[str, dict[str, Any]] = {}
            for row in rows:
                item = found.setdefault(
                    row["candidate_id"],
                    {"design_id": row["candidate_id"], "artifacts": {}},
                )
                item["artifacts"][row["kind"]] = {
                    "id": row["id"],
                    "sha256": row["sha256"],
                    "url": f"/api/v1/projects/{pid}/artifacts/{row['id']}",
                }
            return list(found.values())
