"""Canonicalization helper for deterministic STEP byte identity across interfaces (§26, S2C-100-107)."""

from __future__ import annotations

from pathlib import Path
import re


def canonicalize_step(path: Path | str) -> bytes:
    """Normalize non-deterministic OpenCASCADE product counter and timestamp in STEP header."""
    p = Path(path)
    text = p.read_text(encoding="latin-1", errors="replace")

    # Scope normalization strictly to the HEADER; ... ENDSEC; section.
    header_match = re.search(r"(HEADER;.*?ENDSEC;)", text, flags=re.DOTALL)
    if header_match:
        header = header_match.group(1)
        # Normalize ISO generation timestamp to fixed reference only in header
        norm_header = re.sub(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", "2026-01-01T00:00:00", header
        )
        text = text[: header_match.start(1)] + norm_header + text[header_match.end(1) :]

    # Normalize OpenCASCADE incremental counter across header and DATA section (PRODUCT entities)
    text = re.sub(
        r"Open CASCADE STEP translator ([\d\.]+) \d+",
        r"Open CASCADE STEP translator \1 1",
        text,
    )

    data = text.encode("latin-1")
    p.write_bytes(data)
    return data
