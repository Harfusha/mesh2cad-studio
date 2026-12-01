"""Screen parallel SGBM through synthetic images and the real CPU backend."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive.backends import photogrammetry_backend as backend_module
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
from scan2cad_recovery.adaptive import photogrammetry as module
from scan2cad_recovery.adaptive.photogrammetry import PhotogrammetryEngine
from screen_photo_duplicate_hash import signature
from screen_stereo_parallel_matchers import build_candidate


def main() -> None:
    original = module.compute_stereo_disparity_with_lr_check
    candidate = build_candidate()

    class ObservedEngine(PhotogrammetryEngine):
        def triangulate_dense_stereo_views(self, *args, **kwargs):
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
    backend._engine = ObservedEngine()
    cuda = module._stereo_lr_consistency_cuda
    samples = {"original": [], "candidate": []}
    try:
        module._stereo_lr_consistency_cuda = lambda *args, **kwargs: None
        first = backend.execute(request)
        assert first.status == "SUCCESS"
        assert backend.engine.last_stereo.diagnostics.get("dense") is True
        count = len(backend.engine.last_stereo.points_3d)
        assert 0 < count <= 50_000
        expected = signature(first)
        for i in range(5):
            order = (("original", original), ("candidate", candidate))
            for label, func in order if i % 2 == 0 else reversed(order):
                module.compute_stereo_disparity_with_lr_check = func
                start = time.perf_counter()
                result = backend.execute(request)
                samples[label].append((time.perf_counter() - start) * 1000)
                assert backend.engine.last_stereo.diagnostics.get("dense") is True
                assert signature(result) == expected
    finally:
        module.compute_stereo_disparity_with_lr_check = original
        module._stereo_lr_consistency_cuda = cuda
    evidence = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "workload": "seeded shifted 640x480 images, real CPU backend and hull",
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
        "docs/superpowers/evidence/photo-parallel-stereo-backend-2026-12-01.json"
    )
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
