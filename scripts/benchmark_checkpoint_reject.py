"""Compare oversized checkpoint rejection before and after early size check."""

from __future__ import annotations

import inspect
import json
import statistics
import textwrap
import tempfile
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore


def main() -> None:
    current = ReconstructionCheckpointStore.save
    source = textwrap.dedent(inspect.getsource(current))
    start = source.index("    header_template = {")
    end = source.index("    payload = BytesIO()", start)
    namespace = dict(current.__globals__)
    exec(source[:start] + source[end:], namespace)
    previous = namespace["save"]
    points = np.random.default_rng(42).random((1_000_000, 3), dtype=np.float32)
    samples: dict[str, list[float]] = {"previous": [], "current": []}
    with tempfile.TemporaryDirectory(prefix="scan2cad-reject-screen-") as temp_dir:
        store = ReconstructionCheckpointStore(
            Path(temp_dir), source_sha256="a" * 64, parameters={}
        )
        for i in range(3):
            order = (("previous", previous), ("current", current))
            for label, func in order if i % 2 == 0 else reversed(order):
                started = time.perf_counter()
                try:
                    func(
                        store,
                        "mesh_prepared",
                        {"points": points},
                        {"large": "x" * 1_000_000},
                    )
                except ValueError as exc:
                    assert str(exc) == "CHECKPOINT_STATE_TOO_LARGE"
                else:
                    raise AssertionError("oversized state accepted")
                samples[label].append((time.perf_counter() - started) * 1000)
        assert not (Path(temp_dir) / "mesh_prepared.s2ccp").exists()
    result = {
        "workload": "synthetic 1M float32 points and oversized metadata, rejected save",
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
    }
    Path(
        "docs/superpowers/evidence/checkpoint-early-reject-screen-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
