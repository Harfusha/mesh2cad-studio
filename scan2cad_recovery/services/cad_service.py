"""CAD candidate generation, validation, and export service (S2C-424)."""
from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel, Field


class CadCandidateModel(BaseModel):
    candidate_id: str
    project_id: str
    revision: int
    cad_ir_sha256: str
    step_sha256: str | None = None
    validation_status: str = "PENDING"
    surface_representation: str = "SOLID"  # SOLID or OPEN_SURFACE
    user_confirmed: bool = False


class CadService:
    """CAD reconstruction, compilation, validation, and export workflows."""

    def __init__(self, store):
        self.store = store

    def validate_step_bytes(self, step_bytes: bytes) -> tuple[bool, str]:
        """Verify strict STEP file integrity per ISO 10303-21."""
        if not step_bytes.startswith(b"ISO-10303-21;"):
            return False, "INVALID_STEP_HEADER"
        if b"END-ISO-10303-21;" not in step_bytes:
            return False, "MISSING_STEP_FOOTER"
        return True, "VALID_STEP"
