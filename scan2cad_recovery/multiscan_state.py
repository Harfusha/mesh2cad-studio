"""Persisted alignment-view documents shared by workflow and upgrades."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AlignmentViewState:
    source_id: str
    status: str
    transform_4x4: list[list[float]] | None
    anchor_id: str | None = None
    reason: str | None = None
    confidence: float | None = None
    confidence_kind: str = "UNKNOWN"

    def to_document(self) -> dict:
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
    source_ids: list[str], transforms: list, pairwise: list[dict]
) -> list[dict]:
    records = []
    for index, (source_id, transform) in enumerate(
        zip(source_ids, transforms, strict=True)
    ):
        related = [
            item for item in pairwise if item.get("moving_asset_id") == source_id
        ]
        latest = related[-1] if related else {}
        state = AlignmentViewState(
            source_id=source_id,
            status="UNRESOLVED" if transform is None else "ALIGNED",
            transform_4x4=transform,
            anchor_id=source_ids[0] if index else None,
            reason=latest.get("reason") if transform is None else None,
            confidence=latest.get("confidence"),
            confidence_kind="ESTIMATED"
            if latest.get("confidence") is not None
            else "UNKNOWN",
        ).to_document()
        state["suggested_transform_4x4"] = latest.get("suggested_transform")
        records.append(state)
    return records
