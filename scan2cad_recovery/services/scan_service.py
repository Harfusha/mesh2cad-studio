"""Scan intake, scale validation, and format handling service (S2C-424)."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from pydantic import BaseModel, Field


class ScanIntakeModel(BaseModel):
    asset_id: str
    project_id: str
    filename: str
    file_size_bytes: int
    sha256: str
    point_count: int
    format: str
    calibrated: bool = False
    scale_mm_per_source_unit: float | None = None
    scale_reference_id: str | None = None


class ScanService:
    """Intake, parsing, and scale calibration service for scans."""

    def __init__(self, store):
        self.store = store

    @staticmethod
    def compute_sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def validate_scale_params(
        self,
        scale: float,
        reference_id: str,
        user_confirmed: bool,
    ) -> tuple[bool, str]:
        if user_confirmed is not True:
            return False, "SCALE_USER_CONFIRMATION_REQUIRED"
        if (
            isinstance(scale, bool)
            or not isinstance(scale, (int, float))
            or not math.isfinite(scale)
            or not (0.0 < scale <= 1e6)
        ):
            return False, "INVALID_SCALE"
        if not isinstance(reference_id, str):
            return False, "INVALID_REFERENCE_ID"
        ref = reference_id.strip()
        if len(ref) < 3 or len(ref) > 160:
            return False, "INVALID_REFERENCE_ID"
        return True, "OK"
