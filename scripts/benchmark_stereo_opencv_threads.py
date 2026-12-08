"""Compare OpenCV thread requests through the real synthetic stereo backend."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    child = r"""
import cv2, json, runpy, sys
cv2.setNumThreads(int(sys.argv[1]))
actual=cv2.getNumThreads()
runpy.run_path('scripts/screen_photo_hash_real_stereo.py',run_name='__main__')
print('OPENCV_THREADS=' + str(actual))
"""
    samples: dict[str, list[dict[str, Any]]] = {str(n): [] for n in (1, 2, 4, 8)}
    with tempfile.TemporaryDirectory(prefix="scan2cad-stereo-threads-") as temp_dir:
        for i in range(2):
            for count in (1, 2, 4, 8) if i == 0 else (8, 4, 2, 1):
                path = Path(temp_dir) / f"{i}-{count}.json"
                env = {
                    **os.environ,
                    "PYTHONPATH": str(root) + os.pathsep + str(root / "scripts"),
                    "OPENBLAS_NUM_THREADS": "1",
                    "OMP_NUM_THREADS": "1",
                    "CUDA_VISIBLE_DEVICES": "-1",
                    "SCAN2CAD_STEREO_SCREEN_OUTPUT": str(path),
                }
                process = subprocess.run(
                    [sys.executable, "-c", child, str(count)],
                    cwd=root,
                    env=env,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                report = json.loads(path.read_text(encoding="utf-8"))
                reported = int(process.stdout.rsplit("OPENCV_THREADS=", 1)[1].strip())
                samples[str(count)].append(
                    {
                        "opencv_reported_threads": reported,
                        "original_ms": report["milliseconds"]["original"],
                        "signature": report["result_signature_sha256"],
                        "points": report["points"],
                    }
                )
    evidence = {
        "workload": "synthetic images; real dense stereo and CPU hull; thread count requested via OpenCV",
        "samples": samples,
        "median_ms": {
            key: statistics.median(x for sample in group for x in sample["original_ms"])
            for key, group in samples.items()
        },
        "distinct_signatures": len(
            {sample["signature"] for group in samples.values() for sample in group}
        ),
    }
    Path(
        "docs/superpowers/evidence/photo-opencv-threads-screen-2026-12-01.json"
    ).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
