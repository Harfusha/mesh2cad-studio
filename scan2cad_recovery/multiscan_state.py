"""Persisted alignment-view documents shared by workflow and upgrades."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AlignmentViewState:
    source_id: str
    status: str
    transform_4x4: list[list[float]] | None
    anchor_id: str | None = None
    reason: str | None = None
    confidence: float | None = None
    confidence_kind: str = "UNKNOWN"

    def to_document(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "status": self.status,
            "transform_4x4": self.transform_4x4,
            "anchor_id": self.anchor_id,
            "reason": self.reason,
            "confidence": self.confidence,
            "confidence_kind": self.confidence_kind,
        }


def alignment_view_records(
    source_ids: list[str],
    transforms: list[list[list[float]] | None],
    pairwise: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for index, (source_id, transform) in enumerate(
        zip(source_ids, transforms, strict=True)
    ):
        related = [
            item for item in pairwise
            if source_id in (item.get("moving_asset_id"), item.get("reference_asset_id"))
        ] if index else []
        selected = next(
            (item for item in related if item.get("selected_for_asset_id") == source_id),
            None,
        )
        suggestion = next(
            (item for item in related if item.get("suggested_for_asset_id") == source_id),
            None,
        )
        latest = selected or suggestion or (related[-1] if related else {})
        state = AlignmentViewState(
            source_id=source_id,
            status="UNRESOLVED" if transform is None else "ALIGNED",
            transform_4x4=transform,
            anchor_id=source_ids[0] if index else None,
            reason=(latest.get("review_reason") or latest.get("reason")) if transform is None else None,
            confidence=latest.get("confidence"),
            confidence_kind="ESTIMATED"
            if latest.get("confidence") is not None
            else "UNKNOWN",
        ).to_document()
        state["suggested_transform_4x4"] = (
            suggestion.get("suggested_transform") if suggestion is not None
            else latest.get("suggested_transform") if latest.get("moving_asset_id") == source_id
            and not latest.get("suggested_for_asset_id") else None
        )
        records.append(state)
    return records
