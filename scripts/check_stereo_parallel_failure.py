"""Show extra matcher work after a controlled left-matcher failure."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module
from scripts.screen_stereo_parallel_matchers import build_candidate


def main() -> None:
    original = module.compute_stereo_disparity_with_lr_check
    candidate = build_candidate()
    saved = module._require_cv2
    calls: dict[str, list[str]] = {}
    try:
        for label, func in (("original", original), ("parallel", candidate)):
            calls[label] = []

            class Matcher:
                def compute(self, left: np.ndarray, right: np.ndarray) -> np.ndarray:
                    side = "left" if int(left[0, 0]) == 1 else "right"
                    calls[label].append(side)
                    if side == "left":
                        raise RuntimeError("controlled left matcher failure")
                    return np.zeros(left.shape, dtype=np.int16)

            class OpenCv:
                def StereoSGBM_create(self, **kwargs: Any) -> Matcher:
                    return Matcher()

            module._require_cv2 = lambda: OpenCv()
            candidate.__globals__["_require_cv2"] = module._require_cv2
            try:
                func(
                    np.ones((8, 8), dtype=np.uint8), np.full((8, 8), 2, dtype=np.uint8)
                )
            except RuntimeError as exc:
                assert str(exc) == "controlled left matcher failure"
            else:
                raise AssertionError("expected failure")
    finally:
        module._require_cv2 = saved
    assert calls["original"] == ["left"]
    assert sorted(calls["parallel"]) == ["left", "right"]
    evidence = {
        "matcher_calls": calls,
        "exception": "RuntimeError: controlled left matcher failure",
        "note": "fake matcher; demonstrates side-effect and work difference",
    }
    Path(
        "docs/superpowers/evidence/stereo-parallel-failure-witness-2026-12-01.json"
    ).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
