"""Screen short-circuiting photo applicability, including exception parity."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np

from scan2cad_recovery.adaptive.backends import photogrammetry_backend as module
from scan2cad_recovery.adaptive.contracts import (
    Observation,
    ReconstructionRequest,
    Region,
)

Applicability = Callable[
    [module.PhotogrammetryBackend, ReconstructionRequest, Region], bool
]


def main() -> None:
    original = module.PhotogrammetryBackend.applicable
    source = textwrap.dedent(inspect.getsource(original))
    old = "sum(1 for p in photos if _decode_image_bgr(p.metadata) is not None) >= 1"
    new = "any(_decode_image_bgr(p.metadata) is not None for p in photos)"
    assert source.count(old) == 1
    namespace: dict[str, Any] = dict(original.__globals__)
    exec(source.replace(old, new), namespace)
    candidate = cast(Applicability, namespace["applicable"])
    rng = np.random.default_rng(42)
    photos: list[Observation] = []
    for i in range(4):
        ok, encoded = cv2.imencode(
            ".jpg", rng.integers(0, 256, (1000, 1000, 3), dtype=np.uint8)
        )
        assert ok
        photos.append(
            Observation(
                id=str(i),
                asset_hash=str(i),
                source_kind="REFERENCE_PHOTO",
                metadata={"image_bytes": encoded.tobytes()},
            )
        )
    request = ReconstructionRequest(
        request_id="screen", observations=photos, target_regions=[]
    )
    region = Region(id="screen", bounds=((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
    backend = module.PhotogrammetryBackend()
    decode = module._decode_image_bgr
    counts: dict[str, int] = {}
    timings: dict[str, list[float]] = {"original": [], "candidate": []}
    try:
        for label, func in (("original", original), ("candidate", candidate)):
            calls = [0]

            def counted(meta: dict[str, Any]) -> np.ndarray | None:
                calls[0] += 1
                return decode(meta)

            module._decode_image_bgr = counted
            namespace["_decode_image_bgr"] = counted
            assert func(backend, request, region) is True
            counts[label] = calls[0]
        assert counts == {"original": 4, "candidate": 1}
        module._decode_image_bgr = decode
        namespace["_decode_image_bgr"] = decode
        for i in range(6):
            order = (("original", original), ("candidate", candidate))
            for label, func in order if i % 2 == 0 else reversed(order):
                start = time.perf_counter()
                assert func(backend, request, region) is True
                timings[label].append((time.perf_counter() - start) * 1000)

        def faulty(meta: dict[str, Any]) -> np.ndarray:
            if meta["first"]:
                return np.ones((1, 1, 3), dtype=np.uint8)
            raise RuntimeError("decode failed")

        module._decode_image_bgr = faulty
        namespace["_decode_image_bgr"] = faulty
        witness = ReconstructionRequest(
            request_id="witness",
            observations=[
                Observation(
                    id=str(i),
                    asset_hash=str(i),
                    source_kind="REFERENCE_PHOTO",
                    metadata={"first": i == 0},
                )
                for i in range(2)
            ],
            target_regions=[],
        )
        try:
            original(backend, witness, region)
        except RuntimeError as exc:
            assert str(exc) == "decode failed"
        else:
            raise AssertionError("original must propagate decode error")
        assert candidate(backend, witness, region) is True
    finally:
        module._decode_image_bgr = decode

    result = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "input": "four seeded synthetic 1000x1000 JPEG images",
        "decode_calls": counts,
        "milliseconds": timings,
        "median_ms": {
            key: statistics.median(values) for key, values in timings.items()
        },
        "exception_witness": "original raises RuntimeError; candidate returns true",
        "decision": "reject: exception behavior differs",
    }
    out = Path(
        "docs/superpowers/evidence/photo-applicability-shortcircuit-screen-2026-12-01.json"
    )
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
