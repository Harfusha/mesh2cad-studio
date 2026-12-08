"""Compare streaming evidence snapshot hashing through full candidate validation."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import inspect
import json
import statistics
import textwrap
import time
import tracemalloc
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive import validation
from scan2cad_recovery.adaptive.contracts import (
    Candidate,
    CandidateRepresentation,
    Observation,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def main() -> None:
    original = validation.validate_candidate
    source = textwrap.dedent(inspect.getsource(original))
    start = source.index("    snap_hash = hashlib.sha256(\n")
    end = source.index("\n    if not candidate.artifact_hash:", start)
    replacement = """    digest = hashlib.sha256()
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), default=_snapshot_json_default)
    for chunk in encoder.iterencode(snapshot):
        digest.update(chunk.encode("utf-8"))
    snap_hash = digest.hexdigest()
"""
    namespace = dict(original.__globals__)
    exec(source[:start] + replacement + source[end:], namespace)
    candidate = namespace["validate_candidate"]
    rng = np.random.default_rng(42)
    evidence = EvidenceMap()
    for i in range(2):
        evidence.add_observation(
            Observation(
                id=f"photo-{i}",
                asset_hash=f"hash-{i}",
                source_kind="REFERENCE_PHOTO",
                metadata={
                    "image_bgr": rng.integers(0, 256, (480, 640, 3), dtype=np.uint8),
                    "image_bytes": rng.bytes(300_000),
                    "caption": "český díl",
                },
            )
        )
    model = Candidate(
        id="candidate",
        representation=CandidateRepresentation.POINT_CLOUD,
        geometry_ref=np.zeros((0, 3), dtype=np.float32),
    )
    outputs: dict[str, str] = {}
    samples: dict[str, list[float]] = {"original": [], "stream": []}
    peak: dict[str, list[int]] = {"original": [], "stream": []}
    for iteration in range(3):
        order = (("original", original), ("stream", candidate))
        for label, func in order if iteration % 2 == 0 else reversed(order):
            tracemalloc.start()
            start_time = time.perf_counter()
            result = func(copy.deepcopy(model), evidence)
            elapsed = (time.perf_counter() - start_time) * 1000
            _, max_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            result_dict = dataclasses.asdict(result)
            result_dict.pop("receipt_id")
            serialized = json.dumps(result_dict, sort_keys=True, default=str)
            outputs[label] = serialized
            samples[label].append(elapsed)
            peak[label].append(max_bytes)
            if len(outputs) == 2:
                assert outputs["original"] == outputs["stream"]
    report = {
        "source_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "workload": "full validation with two synthetic images and byte buffers; empty candidate",
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
        "tracemalloc_peak_bytes": peak,
        "median_peak_mib": {
            key: statistics.median(values) / 2**20 for key, values in peak.items()
        },
        "result": "all receipt fields match except generated receipt id",
    }
    Path(
        "docs/superpowers/evidence/validation-snapshot-stream-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
