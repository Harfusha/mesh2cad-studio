"""Workflow Orchestrator and Decision Engine conforming to Master Spec v10.0 §30.

Manages 10 discrete workflow lifecycle states, validated state transitions,
and context-driven decision logic (choose_next_action).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Literal

WorkflowState = Literal[
    "CREATED",
    "RUNNING",
    "WAITING_FOR_INPUT",
    "PAUSING",
    "PAUSED",
    "RESUMING",
    "COMPLETED",
    "FAILED_RECOVERABLE",
    "FAILED_TERMINAL",
    "CANCELLED",
]

ALLOWED_TRANSITIONS: dict[WorkflowState, set[WorkflowState]] = {
    "CREATED": {"RUNNING"},
    "RUNNING": {
        "WAITING_FOR_INPUT",
        "PAUSING",
        "COMPLETED",
        "FAILED_RECOVERABLE",
        "FAILED_TERMINAL",
        "CANCELLED",
    },
    "PAUSING": {"PAUSED"},
    "PAUSED": {"RESUMING", "CANCELLED"},
    "RESUMING": {"RUNNING"},
    "WAITING_FOR_INPUT": {"RUNNING", "CANCELLED"},
    "COMPLETED": set(),
    "FAILED_RECOVERABLE": {"RUNNING", "CANCELLED"},
    "FAILED_TERMINAL": set(),
    "CANCELLED": set(),
}


@dataclass
class WorkflowContext:
    project_id: str
    scale_verified: bool = False
    has_hard_constraint_conflicts: bool = False
    has_unresolved_critical_geometry: bool = False
    has_useful_untried_analysis: bool = False
    hypotheses: list[dict[str, Any]] = field(default_factory=list)
    cad_candidates: list[dict[str, Any]] = field(default_factory=list)
    has_unoptimized_candidates: bool = False
    has_unvalidated_candidates: bool = False
    has_recoverable_failures: bool = False
    data: dict[str, Any] = field(default_factory=dict)


def choose_next_action(ctx: WorkflowContext) -> str:
    """Implement specification §30.2 next-action state machine."""
    if not ctx.scale_verified:
        return "REQUEST_CALIBRATION"

    if ctx.has_hard_constraint_conflicts:
        return "RESOLVE_CONSTRAINTS"

    if ctx.has_unresolved_critical_geometry:
        if ctx.has_useful_untried_analysis:
            return "RUN_GEOMETRY_ANALYSIS"
        return "ASK_USER"

    if not ctx.hypotheses:
        return "GENERATE_HYPOTHESES"

    if not ctx.cad_candidates:
        return "BUILD_CAD_CANDIDATES"

    if ctx.has_unoptimized_candidates:
        return "OPTIMIZE_CANDIDATES"

    if ctx.has_unvalidated_candidates:
        return "VALIDATE_CANDIDATES"

    if ctx.has_recoverable_failures:
        return "DIAGNOSE_AND_REPAIR"

    return "FINAL_REVIEW"


class WorkflowInstance:
    """A managed stateful workflow execution."""

    def __init__(
        self,
        workflow_id: str,
        project_id: str,
        initial_state: WorkflowState = "CREATED",
    ):
        self.workflow_id = workflow_id
        self.project_id = project_id
        self.state: WorkflowState = initial_state
        self.history: list[tuple[WorkflowState, float]] = []

    def transition_to(self, new_state: WorkflowState) -> None:
        import time

        allowed = ALLOWED_TRANSITIONS.get(self.state, set())
        if new_state not in allowed:
            raise ValueError(
                f"ILLEGAL_WORKFLOW_TRANSITION: Cannot transition from {self.state} to {new_state}"
            )
        self.history.append((self.state, time.time()))
        self.state = new_state
