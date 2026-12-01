"""Demonstrate rounding differences between dot and explicit float32 products."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def main() -> None:
    rng = np.random.default_rng(42)
    left = rng.normal(size=(10000, 3)).astype(np.float32)
    right = rng.normal(size=(10000, 3)).astype(np.float32)
    original = np.array([np.dot(a, b) for a, b in zip(left, right)], dtype=np.float32)
    candidate = np.array(
        [a[0] * b[0] + a[1] * b[1] + a[2] * b[2] for a, b in zip(left, right)],
        dtype=np.float32,
    )
    mismatch = int(
        np.count_nonzero(original.view(np.uint32) != candidate.view(np.uint32))
    )
    max_difference = float(
        np.max(np.abs(original.astype(np.float64) - candidate.astype(np.float64)))
    )
    assert mismatch > 0
    result = {
        "seed": 42,
        "samples": len(left),
        "bit_mismatches": mismatch,
        "max_absolute_difference": max_difference,
        "limits": "random vectors, not a reconstruction accuracy measurement",
    }
    Path(
        "docs/superpowers/evidence/evidence-dot-rounding-witness-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
