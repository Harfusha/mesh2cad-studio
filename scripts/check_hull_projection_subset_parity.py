"""Check OpenCV pointwise projection parity when excluding behind-camera points."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    rng = np.random.default_rng(20261201)
    cases = 0
    projected = 0
    for distortion_length in (4, 5, 8, 12, 14):
        for scale in (1e-6, 1.0, 1e6):
            for _ in range(20):
                points = rng.normal(0.0, scale, (1001, 3)).astype(np.float32)
                rvec = rng.normal(0.0, 0.8, 3)
                rotation, _ = cv2.Rodrigues(rvec)
                translation = rng.normal(0.0, scale, (3, 1))
                translation[2, 0] += 10.0
                camera_points = (rotation @ points.T + translation).T
                in_front = camera_points[:, 2] > 10.0
                if not in_front.any():
                    continue
                intrinsic = np.array(
                    [[80.0, 0.0, 32.0], [0.0, 80.0, 32.0], [0.0, 0.0, 1.0]]
                )
                distortion = rng.normal(0.0, 0.01, distortion_length)
                full, _ = cv2.projectPoints(
                    points.astype(np.float64), rvec, translation, intrinsic, distortion
                )
                subset, _ = cv2.projectPoints(
                    points[in_front].astype(np.float64),
                    rvec,
                    translation,
                    intrinsic,
                    distortion,
                )
                assert full[in_front].tobytes() == subset.tobytes(), (
                    distortion_length,
                    scale,
                )
                cases += 1
                projected += int(in_front.sum())
    assert cases > 0 and projected > 0
    result = {
        "opencv_version": cv2.__version__,
        "seed": 20261201,
        "cases": cases,
        "points": projected,
        "comparison": "byte-identical projected coordinates",
    }
    Path(
        "docs/superpowers/evidence/hull-projection-pointwise-parity-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
