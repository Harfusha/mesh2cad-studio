"""Consistent status mapping for reconstructed geometry and STEP transfer."""

from __future__ import annotations


def classify_reconstruction_result(solid_status: str, step_roundtrip: bool) -> dict[str, str]:
    """Separate a transferable STEP file from geometry fit for solid use."""
    if not isinstance(solid_status, str) or not isinstance(step_roundtrip, bool):
        raise ValueError("INVALID_RECONSTRUCTION_RESULT_STATE")

    if not step_roundtrip or solid_status not in {"SOLID_WATERTIGHT", "OPEN_SURFACE"}:
        return {"status": "INVALID_GEOMETRY", "validation_status": "INVALID"}
    if solid_status == "OPEN_SURFACE":
        return {"status": "OPEN_SURFACE", "validation_status": "INSUFFICIENT_DATA"}
    return {"status": "SUCCESS", "validation_status": "VALID"}
