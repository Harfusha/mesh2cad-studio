"""Integrity checks for persisted scan-cleaning proposals."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping


def cleaning_proposal_sha256(payload: Mapping[str, object]) -> str:
    """Hash the exact persisted proposal, excluding digest and build result ID."""
    hashed = {
        key: value
        for key, value in payload.items()
        if key
        not in (
            "proposal_sha256",
            "candidate_id",
            "derived_asset_id",
            "derived_sha256",
            "confirmation_revision",
            "candidate_revision",
            "artifacts",
        )
    }
    encoded = json.dumps(
        hashed,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_cleaning_confirmation(
    payload: Mapping[str, object], submitted_sha256: str | None, expected_revision: int
) -> dict[str, object] | None:
    """Return a fail-closed result, or ``None`` when the proposal can proceed."""
    if not submitted_sha256:
        return {"status": "PROPOSAL_HASH_REQUIRED", "candidate_created": False}
    saved_sha256 = payload.get("proposal_sha256")
    if (
        not saved_sha256
        or cleaning_proposal_sha256(payload) != saved_sha256
        or submitted_sha256 != saved_sha256
    ):
        return {"status": "PROPOSAL_HASH_MISMATCH", "candidate_created": False}
    if payload.get("candidate_id"):
        return {
            "status": "ALREADY_BUILT",
            "candidate_id": payload["candidate_id"],
            "candidate_created": False,
        }
    if payload.get("derived_asset_id"):
        return {
            "status": "ALREADY_BUILT",
            "asset_id": payload["derived_asset_id"],
            "candidate_created": False,
        }
    if payload.get("proposal_revision") != expected_revision:
        return {"status": "PROPOSAL_HASH_MISMATCH", "candidate_created": False}
    return None
