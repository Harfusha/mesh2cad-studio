"""Reconstruction state logging, offline replay, and learning-to-rank telemetry (§6.3 B-28)."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..contracts import Action, Candidate, TargetProfile

logger = logging.getLogger(__name__)


@dataclass
class ReconstructionStepRecord:
    """Telemetry record for a single adaptive reconstruction step."""
    step_id: str
    project_id: str
    timestamp: float
    state_features: dict[str, float]
    available_actions: list[str]
    chosen_action: str
    action_backend: str
    execution_status: str
    runtime_seconds: float
    user_seconds: float
    loss_before: float
    loss_after: float
    loss_reduction: float
    candidate_count: int
    was_shadow_mode: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class ReconstructionTelemetryLogger:
    """Logs structured telemetry from reconstruction workflows for offline model improvement."""

    def __init__(self, log_dir: Path | str | None = None) -> None:
        self.records: list[ReconstructionStepRecord] = []
        if log_dir is not None:
            self.log_path = Path(log_dir) / "reconstruction_telemetry.jsonl"
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            self.log_path = None

    def record_step(
        self,
        project_id: str,
        state_features: dict[str, float],
        available_actions: list[str],
        chosen_action: Action,
        status: str,
        runtime_s: float,
        loss_before: float,
        loss_after: float,
        candidates: list[Candidate],
    ) -> ReconstructionStepRecord:
        """Create and store a step telemetry record."""
        record = ReconstructionStepRecord(
            step_id=f"step_{len(self.records) + 1}_{int(time.time())}",
            project_id=project_id,
            timestamp=time.time(),
            state_features=state_features,
            available_actions=available_actions,
            chosen_action=chosen_action.operation.value,
            action_backend=chosen_action.backend_id,
            execution_status=status,
            runtime_seconds=runtime_s,
            user_seconds=0.0,
            loss_before=loss_before,
            loss_after=loss_after,
            loss_reduction=max(0.0, loss_before - loss_after),
            candidate_count=len(candidates),
        )

        self.records.append(record)

        if self.log_path is not None:
            try:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(asdict(record)) + "\n")
            except Exception as exc:
                logger.warning("Failed to write telemetry: %s", exc)

        return record
