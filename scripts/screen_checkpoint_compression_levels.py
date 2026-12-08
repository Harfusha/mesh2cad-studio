"""Compare NPZ compression levels for representative synthetic checkpoint arrays."""

from __future__ import annotations

import io
import json
import statistics
import time
import zipfile
from pathlib import Path

import numpy as np


def archive(arrays: dict[str, np.ndarray], level: int) -> bytes:
    result = io.BytesIO()
    with zipfile.ZipFile(
        result,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=level,
        allowZip64=True,
    ) as output:
        for key, array in arrays.items():
            with output.open(key + ".npy", "w", force_zip64=True) as entry:
                np.lib.format.write_array(entry, array, allow_pickle=False)
    return result.getvalue()


def main() -> None:
    rng = np.random.default_rng(42)
    arrays: dict[str, np.ndarray] = {
        "points": rng.uniform(-5, 5, (300_000, 3)).astype(np.float32),
        "image": rng.integers(0, 256, (720, 1280, 3), dtype=np.uint8),
        "mask": (rng.random((720, 1280)) > 0.5).astype(np.uint8) * 255,
    }
    runs: dict[str, list[dict[str, float | int]]] = {
        str(level): [] for level in (1, 6, 9)
    }
    for iteration in range(3):
        for level in (1, 6, 9) if iteration % 2 == 0 else (9, 6, 1):
            start = time.perf_counter()
            payload = archive(arrays, level)
            save_ms = (time.perf_counter() - start) * 1000
            start = time.perf_counter()
            with np.load(io.BytesIO(payload), allow_pickle=False) as loaded:
                assert set(loaded.files) == set(arrays)
                for key, expected in arrays.items():
                    assert loaded[key].dtype == expected.dtype
                    assert loaded[key].tobytes() == expected.tobytes()
            runs[str(level)].append(
                {
                    "write_ms": save_ms,
                    "read_verify_ms": (time.perf_counter() - start) * 1000,
                    "bytes": len(payload),
                }
            )
    result = {
        "workload": "synthetic float32 cloud, random RGB photo and binary mask; in-memory NPZ",
        "samples": runs,
        "median_write_ms": {
            key: statistics.median(x["write_ms"] for x in group)
            for key, group in runs.items()
        },
        "note": "read timing includes bytewise parity checks; not full checkpoint or filesystem",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-compression-level-screen-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
