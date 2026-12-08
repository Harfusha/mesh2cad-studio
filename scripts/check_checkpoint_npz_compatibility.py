"""Check alternate checkpoint NPZ output against NumPy for diverse arrays."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from scripts.screen_checkpoint_compression_store import level_one


def run_case(seed: int) -> bool:
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 100, (13, 17), dtype=np.int16)
    arrays = {
        "bools": rng.integers(0, 2, (5, 6), dtype=np.uint8).astype(bool),
        "scalar": np.array(seed, dtype=np.int64),
        "empty": np.zeros((0, 3), dtype=np.float32),
        "big_endian": base.astype(">i2"),
        "fortran": np.asfortranarray(base),
        "sliced": base[::-2, ::3],
        "floats": np.array([0.0, -0.0, np.inf, -np.inf, np.nan], dtype=np.float64),
    }
    writers: tuple[Callable[..., object], ...] = (np.savez_compressed, level_one)
    for writer in writers:
        stream = io.BytesIO()
        writer(stream, **arrays)
        with np.load(io.BytesIO(stream.getvalue()), allow_pickle=False) as archive:
            assert set(archive.files) == set(arrays)
            for name, expected in arrays.items():
                actual = archive[name]
                assert actual.dtype == expected.dtype
                assert actual.shape == expected.shape
                assert actual.tobytes() == expected.tobytes()
                assert actual.flags.f_contiguous == expected.flags.f_contiguous
    return True


def main() -> None:
    serial = sum(run_case(seed) for seed in range(50))
    with ThreadPoolExecutor(max_workers=4) as executor:
        concurrent = sum(executor.map(run_case, range(50, 100)))
    assert serial == concurrent == 50
    result = {
        "serial_cases": serial,
        "concurrent_cases": concurrent,
        "comparison": "dtype, shape, contents and Fortran layout match each original input",
        "limits": "in-memory NPZ only; no concurrent store writes or forced IO failure",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-npz-compatibility-screen-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
