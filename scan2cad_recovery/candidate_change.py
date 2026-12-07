"""Candidate-bound, revision-fenced CAD parameter change proposals."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from typing import Any, Callable

from .store import Conflict, Corrupt, Store, ident, utc


class CandidateChangeService:
    """Persist immutable proposals and require an explicit, hash-bound confirm."""

    _CANDIDATE_ID = re.compile(r"cad-[a-f0-9]{24}\Z")

    def __init__(self, store: Store):
        self.store = store

    @staticmethod
    def _decode_parameter(value: Any) -> float:
        if isinstance(value, dict):
            value = value.get("value")
        if isinstance(value, bool):
            raise ValueError("PARAMETER_VALUE_INVALID")
        try:
            result = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("PARAMETER_VALUE_INVALID") from exc
        if not math.isfinite(result) or result <= 0 or result > 5000:
            raise ValueError("PARAMETER_VALUE_INVALID")
        return result

    def _candidate(
        self, connection: sqlite3.Connection, project_id: str, candidate_id: str
    ) -> tuple[dict[str, Any], dict[str, Any], str]:
        if not self._CANDIDATE_ID.fullmatch(candidate_id):
            raise KeyError("CANDIDATE_NOT_FOUND")
        rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=?",
            (project_id, candidate_id),
        ).fetchall()
        kinds = {row["kind"]: dict(row) for row in rows}
        required = {
            "model.cad.json",
            "lineage.json",
            "model.step",
            "model.stl",
            "model.py",
            "validation.json",
        }
        if not rows:
            raise KeyError("CANDIDATE_NOT_FOUND")
        if not required.issubset(kinds):
            raise Corrupt("CANDIDATE_ARTIFACTS_INCOMPLETE")
        ir = json.loads(
            self.store.read_checked(
                project_id,
                kinds["model.cad.json"]["relative_path"],
                kinds["model.cad.json"]["sha256"],
            )
        )
        lineage = json.loads(
            self.store.read_checked(
                project_id,
                kinds["lineage.json"]["relative_path"],
                kinds["lineage.json"]["sha256"],
            )
        )
        for name in required - {"model.cad.json", "lineage.json"}:
            self.store.verify_checked(
                project_id, kinds[name]["relative_path"], kinds[name]["sha256"]
            )
        if (
            not isinstance(ir, dict)
            or not isinstance(lineage, dict)
            or lineage.get("candidate_id") != candidate_id
        ):
            raise Corrupt("CANDIDATE_PROVENANCE_MISMATCH")
        return ir, lineage, kinds["lineage.json"]["sha256"]

    @staticmethod
    def _proposal_sha(proposal: dict[str, Any]) -> str:
        # Keep the digest inside persisted proposals without hashing itself.
        canonical = json.dumps(
            {key: value for key, value in proposal.items() if key != "proposal_sha256"},
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        ).encode()
        return hashlib.sha256(canonical).hexdigest()

    def _proposal(
        self, connection: sqlite3.Connection, project_id: str, proposal_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        row = self.store.row(connection, "workflows", proposal_id, project_id)
        if row["type"] != "CANDIDATE_CHANGE":
            raise KeyError("CANDIDATE_CHANGE_NOT_FOUND")
        proposal = json.loads(row["payload"])
        fields = {
            "schema_version",
            "proposal_id",
            "candidate_id",
            "parent_candidate_id",
            "parent_lineage_sha256",
            "family",
            "source_asset_id",
            "source_sha256",
            "scale_mm_per_source_unit",
            "calibration_reference",
            "registration_sha256",
            "source_frame_id",
            "intent",
            "parameters",
            "changed_parameters",
            "parameter_diff",
            "created_from_revision",
            "proposal_revision",
            "proposal_sha256",
        }
        if (
            not isinstance(proposal, dict)
            or set(proposal) != fields
            or proposal.get("proposal_id") != proposal_id
            or proposal.get("schema_version") != 1
            or not isinstance(proposal.get("proposal_sha256"), str)
            or proposal["proposal_sha256"] != self._proposal_sha(proposal)
        ):
            raise Corrupt("CANDIDATE_CHANGE_PROPOSAL_INVALID")
        return row, proposal

    def _recover_materialized_candidate(
        self,
        connection: sqlite3.Connection,
        project_id: str,
        proposal: dict[str, Any],
    ) -> str | None:
        """Find a fully committed build whose workflow finalization was interrupted."""
        proposal_id = proposal["proposal_id"]
        proposal_sha = self._proposal_sha(proposal)
        rows = connection.execute(
            "SELECT candidate_id,relative_path,sha256 FROM artifacts "
            "WHERE project_id=? AND kind='lineage.json' AND candidate_id IS NOT NULL "
            "AND candidate_id<>?",
            (project_id, proposal["candidate_id"]),
        ).fetchall()
        matches = []
        for row in rows:
            try:
                raw = self.store.read_checked(
                    project_id, row["relative_path"], row["sha256"]
                )
                lineage = json.loads(raw)
            except (Corrupt, OSError, TypeError, ValueError):
                continue
            if not isinstance(lineage, dict) or any(
                (
                    lineage.get("proposal_id") != proposal_id,
                    lineage.get("proposal_sha256") != proposal_sha,
                    lineage.get("proposal_kind") != "CANDIDATE_CHANGE",
                    lineage.get("parent_candidate_id") != proposal["candidate_id"],
                    lineage.get("parent_lineage_sha256")
                    != proposal["parent_lineage_sha256"],
                    lineage.get("changed_parameters") != proposal["changed_parameters"],
                    lineage.get("relocked_parameters")
                    != sorted(proposal["parameters"]),
                )
            ):
                continue
            candidate_id = row["candidate_id"]
            ir, checked_lineage, _ = self._candidate(
                connection, project_id, candidate_id
            )
            raw_parameters = ir.get("parameters") if isinstance(ir, dict) else None
            if (
                not isinstance(raw_parameters, dict)
                or set(raw_parameters) != set(proposal["parameters"])
                or checked_lineage.get("proposal_sha256") != proposal_sha
                or any(
                    self._decode_parameter(raw_parameters[key])
                    != proposal["parameters"][key]
                    for key in proposal["parameters"]
                )
            ):
                raise Corrupt("CANDIDATE_CHANGE_RECOVERY_CANDIDATE_INVALID")
            matches.append(candidate_id)
        if len(matches) > 1:
            raise Conflict("CANDIDATE_CHANGE_RECOVERY_AMBIGUOUS")
        return matches[0] if matches else None

    def propose_change(
        self,
        project_id: str,
        candidate_id: str,
        expected_revision: int,
        intent: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(intent, str) or not intent.strip() or len(intent) > 1000:
            raise ValueError("CHANGE_INTENT_INVALID")
        if not isinstance(patch, dict) or not patch:
            raise ValueError("CHANGE_PATCH_INVALID")
        with self.store.transaction() as connection:
            project = self.store.check(connection, project_id, expected_revision)
            ir, parent_lineage, parent_lineage_sha = self._candidate(
                connection, project_id, candidate_id
            )
            family = ir.get("family")
            source_asset_id = parent_lineage.get("source_asset_id")
            source_sha256 = parent_lineage.get("source_sha256")
            calibration = None
            scale = None
            if source_asset_id is not None or source_sha256 is not None:
                if not isinstance(source_asset_id, str) or not isinstance(
                    source_sha256, str
                ):
                    raise Corrupt("CANDIDATE_SOURCE_PROVENANCE_INCOMPLETE")
                source = self.store.row(
                    connection, "assets", source_asset_id, project_id
                )
                if source["sha256"] != source_sha256:
                    raise Conflict("CANDIDATE_SOURCE_STALE")
                self.store.verify_checked(
                    project_id, source["relative_path"], source["sha256"]
                )
                calibration = connection.execute(
                    "SELECT scale,reference_id FROM calibrations WHERE asset_id=? AND project_id=?",
                    (source_asset_id, project_id),
                ).fetchone()
                if calibration is None:
                    raise Conflict("CALIBRATION_REQUIRED")
                scale = float(calibration["scale"])
                if not math.isfinite(scale) or scale <= 0:
                    raise Corrupt("CALIBRATION_INVALID")

            raw_parameters = ir.get("parameters")
            if not isinstance(raw_parameters, dict) or not raw_parameters:
                raise Corrupt("CANDIDATE_PARAMETERS_MISSING")
            if not isinstance(family, str) or not family:
                raise Corrupt("CANDIDATE_FAMILY_MISSING")
            parameters = {
                key: self._decode_parameter(value)
                for key, value in raw_parameters.items()
            }
            if not set(patch).issubset(parameters):
                raise ValueError("PARAMETER_PATCH_UNKNOWN_KEY")
            updated = dict(parameters)
            updated.update(
                {key: self._decode_parameter(value) for key, value in patch.items()}
            )
            diff = {
                key: {"before": parameters[key], "after": updated[key]}
                for key in sorted(parameters)
                if parameters[key] != updated[key]
            }
            if not diff:
                return {
                    "status": "NO_CHANGES",
                    "candidate_id": candidate_id,
                    "revision": project["revision"],
                }

            proposal_id = ident("workflow")
            proposal = {
                "schema_version": 1,
                "proposal_id": proposal_id,
                "candidate_id": candidate_id,
                "parent_candidate_id": candidate_id,
                "parent_lineage_sha256": parent_lineage_sha,
                "family": family,
                "source_asset_id": source_asset_id,
                "source_sha256": source_sha256,
                "scale_mm_per_source_unit": scale,
                "calibration_reference": calibration["reference_id"]
                if calibration
                else None,
                "registration_sha256": parent_lineage.get("registration_sha256"),
                "source_frame_id": parent_lineage.get("source_frame_id"),
                "intent": intent.strip(),
                "parameters": updated,
                "changed_parameters": {
                    key: value["after"] for key, value in diff.items()
                },
                "parameter_diff": diff,
                "created_from_revision": expected_revision,
                "proposal_revision": expected_revision + 1,
            }
            digest = self._proposal_sha(proposal)
            proposal["proposal_sha256"] = digest
            raw = json.dumps(
                proposal, sort_keys=True, allow_nan=False, separators=(",", ":")
            )
            now = utc()
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    proposal_id,
                    project_id,
                    "CANDIDATE_CHANGE",
                    "PROPOSED",
                    None,
                    raw,
                    now,
                    now,
                ),
            )
            revision = self.store.bump(connection, project_id, expected_revision)
            self.store.event(
                connection,
                project_id,
                "CAD_CHANGE_PROPOSED",
                {
                    "proposal_id": proposal_id,
                    "proposal_sha256": digest,
                    "candidate_id": candidate_id,
                    "revision": revision,
                },
            )
        return {
            "status": "PROPOSAL",
            "proposal_id": proposal_id,
            "proposal_sha256": digest,
            "proposal_revision": revision,
            "candidate_id": candidate_id,
            "revision": revision,
            "diff": diff,
            "parameters": updated,
            "warnings": ["MODEL_CHANGE_REQUIRES_EXPLICIT_CONFIRMATION"],
            "evaluation": {"status": "NOT_BUILT", "validation": "PENDING_CONFIRMATION"},
        }

    def preview_change(
        self, project_id: str, proposal_id: str, expected_revision: int
    ) -> dict[str, Any]:
        with self.store.connect() as connection:
            self.store.check(connection, project_id, expected_revision)
            row, proposal = self._proposal(connection, project_id, proposal_id)
            if row["status"] == "DISMISSED":
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_DISMISSED")
            if row["status"] == "CONFIRMED":
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_ALREADY_CONFIRMED")
            proposal_revision = proposal.get(
                "proposal_revision", proposal.get("created_from_revision", 0) + 1
            )
            if expected_revision != proposal_revision:
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
            candidate_id = proposal["candidate_id"]
            _, _, current_lineage_sha = self._candidate(
                connection, project_id, candidate_id
            )
            if current_lineage_sha != proposal["parent_lineage_sha256"]:
                raise Conflict("CANDIDATE_CHANGE_PARENT_STALE")
            if proposal.get("source_asset_id") is not None:
                source = self.store.row(
                    connection, "assets", proposal["source_asset_id"], project_id
                )
                if source["sha256"] != proposal["source_sha256"]:
                    raise Conflict("CANDIDATE_SOURCE_STALE")
                self.store.verify_checked(
                    project_id, source["relative_path"], source["sha256"]
                )
            return {
                "status": "PREVIEW",
                "proposal_id": proposal_id,
                "proposal_sha256": self._proposal_sha(proposal),
                "proposal_revision": proposal_revision,
                "candidate_id": candidate_id,
                "expected_revision": expected_revision,
                "parameters": proposal["parameters"],
                "diff": proposal["parameter_diff"],
                "warnings": ["NOT_BUILT_UNTIL_CONFIRMED"],
            }

    def reject_change(
        self,
        project_id: str,
        proposal_id: str,
        proposal_sha256: str,
        expected_revision: int,
    ) -> dict[str, Any]:
        marker = {"proposal_id": proposal_id, "proposal_sha256": proposal_sha256}
        marker_raw = json.dumps(marker, sort_keys=True)
        with self.store.connect() as connection:
            project = self.store.project(connection, project_id)
            try:
                row, proposal = self._proposal(connection, project_id, proposal_id)
            except KeyError:
                raise
            if self._proposal_sha(proposal) != proposal_sha256:
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
            if row["status"] == "DISMISSED":
                return {
                    "status": "DISMISSED",
                    "proposal_id": proposal_id,
                    "revision": project["revision"],
                    "idempotent": True,
                }
            if row["status"] == "CONFIRMED":
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_ALREADY_CONFIRMED")
        with self.store.transaction() as connection:
            self.store.check(connection, project_id, expected_revision)
            row, proposal = self._proposal(connection, project_id, proposal_id)
            if self._proposal_sha(proposal) != proposal_sha256:
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
            connection.execute(
                "UPDATE workflows SET status='DISMISSED',updated_at=? WHERE id=? AND project_id=? AND status='PROPOSED'",
                (utc(), proposal_id, project_id),
            )
            self.store.event(connection, project_id, "CAD_CHANGE_REJECTED", marker)
            revision = self.store.bump(connection, project_id, expected_revision)
        return {
            "status": "DISMISSED",
            "proposal_id": proposal_id,
            "revision": revision,
            "idempotent": False,
        }

    def confirm_change(
        self,
        project_id: str,
        candidate_id: str,
        expected_revision: int,
        proposal_id: str,
        proposal_sha256: str,
        confirmed: bool,
        builder: Callable[
            [str, int, dict[str, float], dict[str, Any]], dict[str, Any]
        ],
    ) -> dict[str, Any]:
        if confirmed is not True:
            return {"status": "CONFIRMATION_REQUIRED", "proposal_id": proposal_id}
        with self.store.connect() as connection:
            project = self.store.project(connection, project_id)
            row, proposal = self._proposal(connection, project_id, proposal_id)
            if row["status"] == "CONFIRMED":
                if (
                    self._proposal_sha(proposal) != proposal_sha256
                    or proposal.get("candidate_id") != candidate_id
                ):
                    raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
                return {
                    "status": "CONFIRMED",
                    "proposal_id": proposal_id,
                    "candidate_id": row.get("current_step"),
                    "revision": project["revision"],
                    "idempotent": True,
                }
            if row["status"] == "DISMISSED":
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_DISMISSED")
            proposal_revision = proposal.get(
                "proposal_revision", proposal.get("created_from_revision", 0) + 1
            )
            if (
                expected_revision != proposal_revision
                or proposal.get("candidate_id") != candidate_id
                or self._proposal_sha(proposal) != proposal_sha256
            ):
                raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
            recovered_candidate_id = None
            if project["revision"] > proposal_revision:
                recovered_candidate_id = self._recover_materialized_candidate(
                    connection, project_id, proposal
                )
            if recovered_candidate_id:
                with self.store.transaction() as connection:
                    current_project = self.store.project(connection, project_id)
                    current_row, current_proposal = self._proposal(
                        connection, project_id, proposal_id
                    )
                    if current_row["status"] == "CONFIRMED":
                        if current_row.get("current_step") != recovered_candidate_id:
                            raise Conflict("CANDIDATE_CHANGE_RECOVERY_AMBIGUOUS")
                        return {
                            "status": "CONFIRMED",
                            "proposal_id": proposal_id,
                            "candidate_id": recovered_candidate_id,
                            "revision": current_project["revision"],
                            "idempotent": True,
                        }
                    if (
                        current_row["status"] != "PROPOSED"
                        or self._proposal_sha(current_proposal) != proposal_sha256
                        or current_proposal.get("candidate_id") != candidate_id
                        or self._recover_materialized_candidate(
                            connection, project_id, current_proposal
                        )
                        != recovered_candidate_id
                    ):
                        raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
                    connection.execute(
                        "UPDATE workflows SET status='CONFIRMED',current_step=?,updated_at=? "
                        "WHERE id=? AND project_id=? AND status='PROPOSED'",
                        (recovered_candidate_id, utc(), proposal_id, project_id),
                    )
                    self.store.event(
                        connection,
                        project_id,
                        "CAD_CHANGE_CONFIRM_RECOVERED",
                        {
                            "proposal_id": proposal_id,
                            "proposal_sha256": proposal_sha256,
                            "candidate_id": recovered_candidate_id,
                        },
                    )
                    return {
                        "status": "CONFIRMED",
                        "proposal_id": proposal_id,
                        "candidate_id": recovered_candidate_id,
                        "revision": current_project["revision"],
                        "idempotent": True,
                    }
        preview = self.preview_change(project_id, proposal_id, expected_revision)
        if (
            preview["proposal_sha256"] != proposal_sha256
            or preview["candidate_id"] != candidate_id
        ):
            raise Conflict("CANDIDATE_CHANGE_PROPOSAL_STALE")
        with self.store.connect() as connection:
            row, proposal = self._proposal(connection, project_id, proposal_id)
        lineage = {
            "proposal_id": proposal_id,
            "proposal_sha256": self._proposal_sha(proposal),
            "proposal_kind": "CANDIDATE_CHANGE",
            "source_asset_id": proposal["source_asset_id"],
            "source_sha256": proposal["source_sha256"],
            "registration_sha256": proposal.get("registration_sha256"),
            "scale_mm_per_source_unit": proposal.get("scale_mm_per_source_unit"),
            "source_frame_id": proposal.get("source_frame_id"),
            "family": proposal["family"],
            "parent_candidate_id": candidate_id,
            "parent_lineage_sha256": proposal["parent_lineage_sha256"],
            "changed_parameters": proposal["changed_parameters"],
            "relocked_parameters": sorted(proposal["parameters"]),
            "tuning_intent": proposal["intent"],
        }
        result = builder(project_id, expected_revision, proposal["parameters"], lineage)
        if result.get("candidate_id"):
            with self.store.transaction() as connection:
                workflow = self.store.row(
                    connection, "workflows", proposal_id, project_id
                )
                if workflow["status"] == "PROPOSED":
                    connection.execute(
                        "UPDATE workflows SET status='CONFIRMED',current_step=?,updated_at=? WHERE id=? AND project_id=? AND status='PROPOSED'",
                        (result["candidate_id"], utc(), proposal_id, project_id),
                    )
            return {
                **result,
                "status": "CONFIRMED",
                "proposal_id": proposal_id,
                "idempotent": False,
            }
        return result
