"""Reconstruction state logging, signed loss telemetry, and offline replay (F-027, F-064, §6.3 B-28)."""

from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..contracts import Action, Candidate

logger = logging.getLogger(__name__)


@dataclass
class ReconstructionStepRecord:
    """Telemetry record preserving signed loss changes, resource peaks, and hashes."""

    step_id: str
    project_id: str
    timestamp: float
    state_features: dict[str, Any]
    available_actions: list[str]
    chosen_action: str
    action_backend: str
    execution_status: str
    runtime_seconds: float
    user_seconds: float
    loss_before: float
    loss_after: float
    loss_reduction: float  # Signed: positive = improvement, negative = regression!
    candidate_count: int
    was_shadow_mode: bool = False
    input_hashes: list[str] = field(default_factory=list)
    validation_report_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ReconstructionTelemetryLogger:
    """Logs structured signed telemetry for replay and training without censoring regressions (F-027)."""

    def __init__(self, log_dir: Path | str | None = None) -> None:
        self.records: list[ReconstructionStepRecord] = []
        self.log_path: Path | None
        if log_dir is not None:
            self.log_path = Path(log_dir) / "reconstruction_telemetry.jsonl"
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            self.log_path = None

    def record_step(
        self,
        project_id: str,
        state_features: dict[str, Any],
        available_actions: list[str],
        chosen_action: Action,
        status: str,
        runtime_s: float,
        loss_before: float,
        loss_after: float,
        candidates: list[Candidate],
        *,
        user_seconds: float = 0.0,
        input_hashes: list[str] | None = None,
        validation_report_id: str | None = None,
    ) -> ReconstructionStepRecord:
        """Create and persist a signed step telemetry record."""
        signed_reduction = float(loss_before - loss_after)
        record = ReconstructionStepRecord(
            step_id=f"step_{uuid.uuid4().hex[:12]}",
            project_id=project_id,
            timestamp=time.time(),
            state_features=dict(state_features),
            available_actions=list(available_actions),
            chosen_action=chosen_action.operation.value,
            action_backend=chosen_action.backend_id,
            execution_status=status,
            runtime_seconds=float(runtime_s),
            user_seconds=float(user_seconds),
            loss_before=float(loss_before),
            loss_after=float(loss_after),
            loss_reduction=signed_reduction,
            candidate_count=len(candidates),
            input_hashes=list(input_hashes or []),
            validation_report_id=validation_report_id,
            metadata={
                "action_id": chosen_action.id,
                "is_solid_present": any(c.is_solid for c in candidates),
            },
        )
        self.records.append(record)

        if self.log_path is not None:
            try:
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(asdict(record), default=str) + "\n")
            except Exception as exc:
                logger.warning("Failed to append telemetry record: %s", exc)
        return record
