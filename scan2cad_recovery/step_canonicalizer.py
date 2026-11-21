"""Canonicalization helper for deterministic STEP byte identity across interfaces (§26, S2C-100-107)."""
from __future__ import annotations

from pathlib import Path
import re


def canonicalize_step(path: Path | str) -> bytes:
    """Normalize non-deterministic OpenCASCADE product counter and timestamp in STEP header."""
    p = Path(path)
    text = p.read_text(encoding="latin-1", errors="replace")
    # Normalize OpenCASCADE incremental counter (e.g. "Open CASCADE STEP translator 7.9 42" -> "Open CASCADE STEP translator 7.9 1")
    text = re.sub(r"Open CASCADE STEP translator [\d\.]+ \d+", "Open CASCADE STEP translator 7.9 1", text)
    # Normalize ISO generation timestamp to fixed reference
    text = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", "2026-01-01T00:00:00", text)
    data = text.encode("latin-1")
    p.write_bytes(data)
    return data
