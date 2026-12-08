"""Screen removing a duplicate hash within the synthetic photogrammetry backend."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import inspect
import json
import statistics
import textwrap
import time
from enum import Enum
from pathlib import Path
from typing import Any, TypeAlias

import numpy as np
from numpy.typing import NDArray

from scan2cad_recovery.adaptive.backends import photogrammetry_backend as module
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
from scan2cad_recovery.adaptive.photogrammetry import (
    PhotogrammetryEngine,
    PhotogrammetryResult,
)


JSONValue: TypeAlias = (
    None
    | bool
    | int
    | float
    | str
    | tuple["JSONValue", ...]
    | list["JSONValue"]
    | dict[str, "JSONValue"]
)


def signature(value: object) -> JSONValue:
    if isinstance(value, np.ndarray):
        return (
            value.shape,
            value.dtype.str,
            hashlib.sha256(value.tobytes()).hexdigest(),
        )
    if dataclasses.is_dataclass(value):
        return {
            field.name: signature(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, Enum):
        return signature(value.value)
    if isinstance(value, dict):
        return {str(key): signature(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [signature(item) for item in value]
    if isinstance(value, set):
        return sorted((signature(item) for item in value), key=str)
    if isinstance(value, np.generic):
        return signature(value.item())
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"Unsupported signature value: {type(value).__name__}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--points", type=int, default=2_000_000)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "docs/superpowers/evidence/photo-duplicate-hash-screen-2026-12-01.json"
        ),
    )
    options = parser.parse_args()
    if options.points < 1:
        parser.error("--points must be positive")
    original = module.PhotogrammetryBackend.execute
    source = textwrap.dedent(inspect.getsource(original))
    old = "geometry_hash=compute_geometry_hash(fused_cloud),"
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    exec(source.replace(old, "geometry_hash=cloud_hash,"), namespace)
    candidate = namespace["execute"]
    rng = np.random.default_rng(42)
    points = rng.normal(size=(options.points, 3)).astype(np.float32)

    class Engine(PhotogrammetryEngine):
        def triangulate_dense_stereo_views(
            self, *args: Any, **kwargs: Any
        ) -> PhotogrammetryResult:
            return PhotogrammetryResult(
                points_3d=points,
                colors=None,
                reprojection_errors=None,
            )

        def compute_visual_hull(
            self, *args: Any, **kwargs: Any
        ) -> NDArray[np.float32]:
            return np.empty((0, 3), dtype=np.float32)

    photos = [
        Observation(
            id=str(index),
            asset_hash=str(index),
            source_kind="REFERENCE_PHOTO",
            metadata={
                "image_bgr": np.full((16, 16, 3), index + 10, dtype=np.uint8),
                "foreground_mask": np.full((16, 16), 255, dtype=np.uint8),
                "k_matrix": np.eye(3),
                "r_mat": np.eye(3),
                "t_vec": np.array([[0.0], [0.0], [50.0]]),
                "units": "mm",
            },
        )
        for index in range(2)
    ]
    request = ReconstructionRequest(
        request_id="screen", observations=photos, target_regions=[]
    )
    backend = module.PhotogrammetryBackend()
    backend._engine = Engine()
    expected = signature(original(backend, request))
    assert signature(candidate(backend, request)) == expected
    assert isinstance(expected, dict)
    assert expected["status"] == "SUCCESS"
    samples: dict[str, list[float]] = {"original": [], "candidate": []}
    for i in range(5):
        order = (("original", original), ("candidate", candidate))
        for label, func in order if i % 2 == 0 else reversed(order):
            start = time.perf_counter()
            result = func(backend, request)
            samples[label].append((time.perf_counter() - start) * 1000)
            assert signature(result) == expected
    evidence = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "workload": "synthetic backend, stub stereo and hull",
        "points": options.points,
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
        "result": "complete result signature identical",
    }
    options.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
