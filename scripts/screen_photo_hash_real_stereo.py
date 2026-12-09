"""Screen duplicate hash removal through synthetic images and real CPU stereo/hull."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import statistics
import textwrap
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from scan2cad_recovery.adaptive.backends import photogrammetry_backend as backend_module
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
from scan2cad_recovery.adaptive.photogrammetry import (
    PhotogrammetryEngine,
    PhotogrammetryResult,
)
if TYPE_CHECKING or __package__:
    from scripts.screen_photo_duplicate_hash import signature
else:
    from screen_photo_duplicate_hash import signature


def main() -> None:
    original = backend_module.PhotogrammetryBackend.execute
    source = textwrap.dedent(inspect.getsource(original))
    old = "geometry_hash=compute_geometry_hash(fused_cloud),"
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    exec(source.replace(old, "geometry_hash=cloud_hash,"), namespace)
    candidate = namespace["execute"]

    class ObservedEngine(PhotogrammetryEngine):
        last_stereo: PhotogrammetryResult | None = None

        def triangulate_dense_stereo_views(
            self, *args: Any, **kwargs: Any
        ) -> PhotogrammetryResult:
            result = super().triangulate_dense_stereo_views(*args, **kwargs)
            self.last_stereo = result
            return result

    rng = np.random.default_rng(42)
    left = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)
    images = [left, np.roll(left, -8, axis=1)]
    photos = [
        Observation(
            id=str(index),
            asset_hash=str(index),
            source_kind="REFERENCE_PHOTO",
            metadata={
                "image_bgr": image,
                "foreground_mask": np.full(image.shape[:2], 255, dtype=np.uint8),
                "k_matrix": np.array([[350.0, 0, 320.0], [0, 350.0, 240.0], [0, 0, 1]]),
                "r_mat": np.eye(3),
                "t_vec": np.array([[-20.0 * index], [0.0], [0.0]]),
                "units": "mm",
            },
        )
        for index, image in enumerate(images)
    ]
    request = ReconstructionRequest(
        request_id="screen", observations=photos, target_regions=[]
    )
    backend = backend_module.PhotogrammetryBackend()
    observed_engine = ObservedEngine()
    backend._engine = observed_engine
    first = original(backend, request)
    assert first.status == "SUCCESS"
    assert observed_engine.last_stereo is not None
    assert observed_engine.last_stereo.diagnostics.get("dense") is True
    count = len(observed_engine.last_stereo.points_3d)
    assert 0 < count <= 50_000
    expected = signature(first)
    samples: dict[str, list[float]] = {"original": [], "candidate": []}
    for i in range(3):
        order = (("original", original), ("candidate", candidate))
        for label, func in order if i % 2 == 0 else reversed(order):
            start = time.perf_counter()
            result = func(backend, request)
            samples[label].append((time.perf_counter() - start) * 1000)
            assert observed_engine.last_stereo is not None
            assert observed_engine.last_stereo.diagnostics.get("dense") is True
            assert signature(result) == expected
    evidence = {
        "source_sha256": hashlib.sha256(
            Path(backend_module.__file__).read_bytes()
        ).hexdigest(),
        "workload": "seeded shifted 640x480 synthetic images, real CPU stereo and hull",
        "points": count,
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
        "result": "complete result signature identical",
        "result_signature_sha256": hashlib.sha256(
            json.dumps(expected, sort_keys=True).encode("utf-8")
        ).hexdigest(),
    }
    output = Path(
        os.environ.get(
            "SCAN2CAD_STEREO_SCREEN_OUTPUT",
            "docs/superpowers/evidence/photo-hash-real-stereo-screen-2026-12-01.json",
        )
    )
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
