"""Screen zero-copy buffer hashing against the existing array identity contract."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive.contracts import sha256_of_array


def buffer_hash(array: np.ndarray) -> str:
    contiguous = np.ascontiguousarray(array)
    digest = hashlib.sha256()
    digest.update(str(contiguous.shape).encode("ascii"))
    digest.update(str(contiguous.dtype).encode("ascii"))
    digest.update(contiguous.data.cast("B"))
    return digest.hexdigest()


def main() -> None:
    rng = np.random.default_rng(42)
    cases: dict[str, np.ndarray] = {
        "float32": rng.normal(size=(13, 3)).astype(np.float32),
        "float64": rng.normal(size=(9, 3)),
        "strided": rng.normal(size=(20, 6))[::2, ::2],
        "fortran": np.asfortranarray(rng.normal(size=(11, 3))),
        "big_endian": np.array([1.0, 2.0], dtype=">f8"),
        "scalar": np.array(3.0),
        "empty": np.empty((0, 3), dtype=np.float32),
        "structured": np.array([(1, 2.0)], dtype=[("x", "i4"), ("y", "f8")]),
        "object": np.array([object(), object()], dtype=object),
    }
    outcomes: dict[str, str | dict[str, str]] = {}
    for label, array in cases.items():
        expected = sha256_of_array(array)
        try:
            actual = buffer_hash(array)
        except Exception as exc:
            outcomes[label] = {"error": type(exc).__name__, "message": str(exc)}
        else:
            assert expected == actual, label
            outcomes[label] = "same hash"
    data = rng.normal(size=(4_000_000, 3)).astype(np.float32)
    assert sha256_of_array(data) == buffer_hash(data)
    samples: dict[str, list[float]] = {"original": [], "buffer": []}
    for i in range(5):
        order = (("original", sha256_of_array), ("buffer", buffer_hash))
        for label, func in order if i % 2 == 0 else reversed(order):
            start = time.perf_counter()
            result = func(data)
            samples[label].append((time.perf_counter() - start) * 1000)
            assert result == sha256_of_array(data)
    result = {
        "cases": outcomes,
        "input": "synthetic float32 array, 4 million 3D points",
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
    }
    Path(
        "docs/superpowers/evidence/array-hash-buffer-screen-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
