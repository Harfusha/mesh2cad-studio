"""Exact, conservative comparison of saved candidate mesh artifacts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def annotate_candidate_geometry(
    candidates: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Mark candidates whose STL bytes exactly match an earlier candidate.

    A different STL hash is deliberately not treated as proof of changed shape:
    serialization or triangle ordering can change while geometry stays equal.
    """
    result = [dict(candidate) for candidate in candidates]
    ordered = sorted(
        enumerate(result),
        key=lambda pair: (str(pair[1].get("created_at") or ""), pair[0]),
    )
    prior_by_hash: dict[str, str] = {}

    for _, candidate in ordered:
        artifacts = candidate.get("artifacts")
        mesh = artifacts.get("model.stl") if isinstance(artifacts, Mapping) else None
        digest = mesh.get("sha256") if isinstance(mesh, Mapping) else None
        candidate_id = candidate.get("candidate_id")
        if (
            not isinstance(digest, str)
            or not digest
            or not isinstance(candidate_id, str)
        ):
            comparison = {
                "status": "NOT_COMPARABLE",
                "same_as_candidate_id": None,
                "basis": "model.stl.sha256",
            }
        else:
            same_as = prior_by_hash.get(digest)
            comparison = {
                "status": "IDENTICAL_FILE" if same_as else "NEW_FILE",
                "same_as_candidate_id": same_as,
                "basis": "model.stl.sha256",
            }
            prior_by_hash[digest] = candidate_id
        candidate["geometry_comparison"] = comparison

    return result
