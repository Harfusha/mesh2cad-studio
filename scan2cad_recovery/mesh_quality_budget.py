"""Bounded detail refinement for mesh simplification quality failures."""

from __future__ import annotations

from typing import Any


DEFAULT_REVIEWED_MESH_FACE_LIMIT = 320_000


class FaceBudgetExhausted(ValueError):
    """Raised when sampled simplification error remains too high at the cap."""

    code = "SIMPLIFICATION_DEVIATION_TOO_HIGH"

    def __init__(
        self,
        maximum_faces: int,
        *,
        best_effort: Any = None,
        refinements: int = 0,
        rejection_reason: str | None = None,
    ) -> None:
        self.maximum_faces = maximum_faces
        self.best_effort = dict(best_effort) if isinstance(best_effort, dict) else None
        self.refinements = refinements
        self.rejection_reason = rejection_reason or self.code
        super().__init__(self.code)


def prepare_with_adaptive_face_budget(
    prepare: Any,
    vertices: Any,
    faces: Any,
    *,
    initial_faces: int,
    maximum_faces: int,
    return_best_effort_at_cap: bool = False,
    **prepare_kwargs: Any,
) -> dict[str, Any]:
    """Retry quality-limited simplification from the original mesh at higher detail.

    Only the explicit sampled-deviation failure is retryable. Topology,
    boundary, and protected-feature failures stop immediately.
    """
    if (
        isinstance(initial_faces, bool)
        or not isinstance(initial_faces, int)
        or isinstance(maximum_faces, bool)
        or not isinstance(maximum_faces, int)
        or initial_faces < 4
        or maximum_faces < initial_faces
        or not isinstance(return_best_effort_at_cap, bool)
    ):
        raise ValueError("INVALID_FACE_BUDGET")

    budget = initial_faces
    refinements = 0
    best_effort = None
    best_effort_budget = None
    last_rejection_reason = None
    while True:
        try:
            prepared = prepare(vertices, faces, max_faces=budget, **prepare_kwargs)
        except ValueError as exc:
            if str(exc) != "SIMPLIFICATION_DEVIATION_TOO_HIGH":
                raise
            last_rejection_reason = getattr(exc, "rejection_reason", None) or str(exc)
            candidate = getattr(exc, "best_effort", None)
            if isinstance(candidate, dict) and isinstance(
                candidate.get("deviation"), dict
            ):
                try:
                    deviation = float(candidate["deviation"]["max_mm"])
                except (KeyError, TypeError, ValueError, OverflowError):
                    deviation = None
                if deviation is not None:
                    previous = (
                        float(best_effort["deviation"]["max_mm"])
                        if best_effort is not None
                        else float("inf")
                    )
                    if deviation < previous or (
                        deviation == previous
                        and (best_effort_budget is None or budget > best_effort_budget)
                    ):
                        best_effort = dict(candidate)
                        best_effort_budget = budget
            if budget >= maximum_faces:
                if return_best_effort_at_cap and best_effort is not None:
                    result = dict(best_effort)
                    result["face_budget"] = {
                        "initial": initial_faces,
                        "used": best_effort_budget,
                        "maximum": maximum_faces,
                        "refinements": refinements,
                        "ceiling_reached": True,
                    }
                    result["quality_review"] = {
                        "status": "REVIEW_REQUIRED",
                        "reason": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                    }
                    return result
                raise FaceBudgetExhausted(
                    maximum_faces,
                    best_effort=best_effort,
                    refinements=refinements,
                    rejection_reason=last_rejection_reason,
                ) from exc
            budget = min(maximum_faces, budget * 2)
            refinements += 1
            continue

        if not isinstance(prepared, dict):
            raise TypeError("MESH_PREPARER_RETURNED_INVALID_RESULT")
        result = dict(prepared)
        result["face_budget"] = {
            "initial": initial_faces,
            "used": budget,
            "maximum": maximum_faces,
            "refinements": refinements,
        }
        return result
