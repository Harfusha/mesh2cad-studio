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
        """Import and verify actual STEP geometry; text markers are not evidence."""
        if not isinstance(step_bytes, bytes) or not step_bytes.lstrip().startswith(
            b"ISO-10303-21;"
        ):
            return False, "INVALID_STEP_HEADER"
        if b"END-ISO-10303-21;" not in step_bytes:
            return False, "MISSING_STEP_FOOTER"
        if len(step_bytes) > 128 * 1024 * 1024:
            return False, "STEP_SIZE_LIMIT"
        try:
            import cadquery as cq
            import tempfile

            with tempfile.TemporaryDirectory(prefix="s2c-cad-check-") as tmp:
                path = Path(tmp) / "checked.step"
                path.write_bytes(step_bytes)
                shape = cq.importers.importStep(str(path)).val()
                if not shape.isValid():
                    return False, "INVALID_STEP_GEOMETRY"
                solids = shape.Solids()
                if not solids or any(
                    not solid.isValid() or solid.Volume() <= 0 for solid in solids
                ):
                    return False, "STEP_NOT_VALID_CLOSED_SOLID"
                return True, "VALID_STEP"
        except (ImportError, OSError):
            return False, "CAD_RUNTIME_UNAVAILABLE"
        except Exception:
            return False, "INVALID_STEP_GEOMETRY"
