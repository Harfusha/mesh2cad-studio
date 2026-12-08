"""Screen precomputed per-camera observations in the complete SfM workflow."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import runpy
import statistics
import textwrap
import time
from pathlib import Path

import cv2
import numpy as np

from scan2cad_recovery.adaptive import photogrammetry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--views", type=int, choices=(2, 3, 4), default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = textwrap.dedent(inspect.getsource(photogrammetry.PhotogrammetryEngine.reconstruct_unposed_multiview))
    anchor = "    fx, fy, cx, cy = k_mat[0, 0], k_mat[1, 1], k_mat[0, 2], k_mat[1, 2]"
    precomputed = """    view_observations = []
    for v in ordered_views:
        mask = obs_v == v
        if np.any(mask):
            view_observations.append((v, mask, obs_l[mask], obs_uv[mask]))
"""
    old = """        for v in ordered_views:
            mask = obs_v == v
            if not np.any(mask):
                continue
            xyz_v = p3[obs_l[mask]]"""
    new = """        for v, mask, point_ids, observed_uv in view_observations:
            xyz_v = p3[point_ids]"""
    if source.count(anchor) != 1 or source.count(old) != 1:
        raise RuntimeError("Unexpected SfM source")
    candidate_source = source.replace(anchor, precomputed + anchor).replace(old, new)
    candidate_source = candidate_source.replace("obs_uv[mask, 0]", "observed_uv[:, 0]").replace("obs_uv[mask, 1]", "observed_uv[:, 1]")
    namespace = dict(vars(photogrammetry))
    exec(compile(candidate_source, photogrammetry.__file__, "exec"), namespace)
    methods = {"baseline": photogrammetry.PhotogrammetryEngine.reconstruct_unposed_multiview,
               "candidate": namespace["reconstruct_unposed_multiview"]}
    images, matrix = runpy.run_path("tests/test_w2_reconstruction_algorithms.py")["_render_textured_plane_views"]()
    h, w = images[-1].shape[:2]
    images = (images + [cv2.warpAffine(images[-1], np.array([[1, 0, 3], [0, 1, -2]], dtype=np.float32), (w, h))])[:args.views]
    samples: dict[str, list[float]] = {name: [] for name in methods}
    expected = None
    for iteration in range(5):
        for mode in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
            cv2.setRNGSeed(20261203)
            engine = photogrammetry.PhotogrammetryEngine()
            engine._ensure_detectors()
            if engine._sift is None:
                raise RuntimeError("SIFT detector unavailable")
            assert engine._sift.getNFeatures() == 2000
            start = time.perf_counter()
            result = methods[mode](engine, images, matrix, min_inliers=10)
            samples[mode].append((time.perf_counter() - start) * 1000)
            if not result.diagnostics.get("bundle_adjusted"):
                raise RuntimeError(f"SfM failed: {result.diagnostics}")
            if expected is not None:
                assert result.status == expected.status and result.diagnostics == expected.diagnostics
                np.testing.assert_array_equal(result.points_3d.view(np.uint32), expected.points_3d.view(np.uint32))
                np.testing.assert_array_equal(result.confidence.view(np.uint32), expected.confidence.view(np.uint32))
                for a, b in zip(result.camera_poses, expected.camera_poses, strict=True):
                    np.testing.assert_array_equal(a.r_mat.view(np.uint64), b.r_mat.view(np.uint64))
                    np.testing.assert_array_equal(a.t_vec.view(np.uint64), b.t_vec.view(np.uint64))
            else:
                expected = result
    assert expected is not None
    result = {"views": args.views, "feature_limit": 2000, "samples_ms": samples,
              "median_ms": {name: statistics.median(values) for name, values in samples.items()},
              "source_sha256": hashlib.sha256(Path(photogrammetry.__file__).read_bytes()).hexdigest(),
              "diagnostics": expected.diagnostics, "exact_output_parity": True}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("views", "median_ms", "diagnostics")}))


if __name__ == "__main__":
    main()
