"""Immutable compiler provenance without claims about a measured source scan."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from .store import Corrupt, Store


COMPILER_ENGINES = frozenset({"CAD_IR_COMPILER_V1", "CAD_SCRIPT_COMPILER_V1"})
COMPILER_ARTIFACTS = frozenset(
    {"model.step", "model.stl", "model.cad.json", "model.py", "validation.json"}
)
_LINEAGE_FIELDS = frozenset(
    {
        "schema_version",
        "candidate_id",
        "engine",
        "status",
        "user_confirmed",
        "source_frame_id",
        "artifact_sha256",
    }
)


def compiler_origin_recorded(
    store: Store, project_id: str, candidate_id: str
) -> bool:
    """Use the creation event even when compiler markers were removed later."""
    with store.connect() as connection:
        rows = connection.execute(
            "SELECT payload FROM events WHERE project_id=? AND type IN "
            "('CAD_COMPILED','CAD_SCRIPT_COMPILED','MCP_CAD_IR_COMPILED')",
            (project_id,),
        ).fetchall()
    for row in rows:
        try:
            event = json.loads(row["payload"])
        except (ValueError, TypeError):
            continue
        if isinstance(event, dict) and event.get("candidate_id") == candidate_id:
            return True
    return False


def with_compiler_lineage(
    candidate_id: str, blobs: Mapping[str, bytes], *, engine: str
) -> dict[str, bytes]:
    """Add server-owned provenance; preserve every original compiler payload."""
    if engine not in COMPILER_ENGINES or not re.fullmatch(
        r"cad-[a-f0-9]{24}", candidate_id
    ):
        raise ValueError("COMPILER_CANDIDATE_ORIGIN_INVALID")
    if any(
        not isinstance(blobs.get(name), bytes) or not blobs[name]
        for name in COMPILER_ARTIFACTS
    ):
        raise ValueError("CAD_COMPILER_OUTPUT_INCOMPLETE")
    lineage = {
        "schema_version": 1,
        "candidate_id": candidate_id,
        "engine": engine,
        "status": "CANDIDATE_REQUIRES_REVIEW",
        "user_confirmed": False,
        "source_frame_id": "PARAMETRIC_INPUT",
        "artifact_sha256": {
            name: hashlib.sha256(blobs[name]).hexdigest()
            for name in sorted(COMPILER_ARTIFACTS)
        },
    }
    return {
        **blobs,
        "lineage.json": (
            json.dumps(lineage, sort_keys=True, allow_nan=False, indent=2) + "\n"
        ).encode("utf-8"),
    }


def checked_compiler_origin(
    candidate_id: str,
    kinds: Mapping[str, Any],
    docs: Mapping[str, Any],
) -> bool:
    """Recognize only complete compiler lineage already checked against storage.

    The caller must verify all six immutable files against the artifact registry
    before using this branch. This manifest binds the original five payloads to
    the exact candidate. It cannot introduce scan evidence or user approval.
    """
    lineage = docs.get("lineage.json")
    if not isinstance(lineage, dict):
        return False
    engine = lineage.get("engine")
    if not isinstance(engine, str) or engine not in COMPILER_ENGINES:
        return False

    digests = lineage.get("artifact_sha256")
    if (
        set(lineage) != _LINEAGE_FIELDS
        or type(lineage.get("schema_version")) is not int
        or lineage["schema_version"] != 1
        or lineage.get("candidate_id") != candidate_id
        or lineage.get("status") != "CANDIDATE_REQUIRES_REVIEW"
        or lineage.get("user_confirmed") is not False
        or lineage.get("source_frame_id") != "PARAMETRIC_INPUT"
        or not isinstance(digests, dict)
        or set(digests) != COMPILER_ARTIFACTS
        or not isinstance(docs.get("model.cad.json"), dict)
        or not isinstance(docs.get("validation.json"), dict)
    ):
        raise Corrupt("CANDIDATE_PROVENANCE_MISMATCH")
    for name in COMPILER_ARTIFACTS:
        digest = digests[name]
        if (
            name not in kinds
            or not isinstance(digest, str)
            or re.fullmatch(r"[a-f0-9]{64}", digest) is None
            or digest != kinds[name]["sha256"]
        ):
            raise Corrupt("CANDIDATE_PROVENANCE_MISMATCH")
    return True


def checked_compiler_lineage_from_store(
    store: Store, project_id: str, candidate_id: str
) -> dict[str, Any]:
    """Verify compiler provenance for consumers outside the saved-model API."""
    with store.connect() as connection:
        rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=?",
            (project_id, candidate_id),
        ).fetchall()
    kinds = {row["kind"]: row for row in rows}
    required = COMPILER_ARTIFACTS | {"lineage.json"}
    if not required.issubset(kinds):
        raise Corrupt("CANDIDATE_ARTIFACTS_INCOMPLETE")
    docs = {}
    for name in sorted(required):
        row = kinds[name]
        if name in {"model.cad.json", "validation.json", "lineage.json"}:
            raw = store.read_checked(project_id, row["relative_path"], row["sha256"])
            try:
                docs[name] = json.loads(raw)
            except ValueError as exc:
                raise Corrupt("CANDIDATE_JSON_CORRUPT") from exc
        else:
            store.verify_checked(project_id, row["relative_path"], row["sha256"])
    if not checked_compiler_origin(candidate_id, kinds, docs):
        raise Corrupt("CANDIDATE_PROVENANCE_MISMATCH")
    lineage = docs["lineage.json"]
    if not isinstance(lineage, dict):
        raise Corrupt("CANDIDATE_PROVENANCE_MISMATCH")
    return lineage
