"""Screen vectorized heatmap coloring inside the full generator."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from scan2cad_recovery import heatmap_generator, importers


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--mesh', action='store_true')
    parser.add_argument('--ply', action='store_true')
    args = parser.parse_args()
    code = inspect.getsource(heatmap_generator.HeatmapGenerator.generate_heatmap)
    old = '''        for i, val in enumerate(distances):
            r, g, b = _scalar_to_rgb(
                float(val), v_min, v_max, tol=self.tolerance_band_mm
            )
            colors[i, 0] = r
            colors[i, 1] = g
            colors[i, 2] = b'''
    begin = '        if n < 64:'
    end = '        # 4. Optional PLY export'
    assert code.count(begin) == code.count(end) == 1
    prefix, tail = code.split(begin, 1)
    _, suffix = tail.split(end, 1)
    namespace = dict(vars(heatmap_generator))
    exec(compile("if True:\n" + prefix + old + '\n\n' + end + suffix, heatmap_generator.__file__, "exec"), namespace)
    baseline = namespace['generate_heatmap']
    generator = heatmap_generator.HeatmapGenerator()
    points = importers.load_scan(Path('fixtures/real_scans/bunny.ply'), 'ply')
    if args.mesh:
        points = points[::18]
    reference = trimesh.creation.box() if args.mesh else points[::20]
    samples: dict[str, list[float]] = {'baseline': [], 'candidate': []}
    expected: tuple[dict[str, Any], bytes | None] | None = None
    with tempfile.TemporaryDirectory(prefix='scan2cad-heatmap-benchmark-') as temp:
        for iteration in range(7):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                output = Path(temp) / f'{mode}-{iteration}.ply' if args.ply else None
                start = time.perf_counter()
                value = (baseline(generator, points, reference, output) if mode == 'baseline'
                         else generator.generate_heatmap(points, reference, output))
                samples[mode].append((time.perf_counter() - start) * 1000)
                result = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in value.items()}
                result['output_ply'] = None
                encoded = output.read_bytes() if output is not None else None
                if expected is not None:
                    assert (result, encoded) == expected
                expected = result, encoded
    if expected is None:
        raise RuntimeError("No heatmap samples were produced")
    result, encoded = expected
    print(json.dumps({'points': len(points), 'result_sha256': hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest(),
                      'mesh': args.mesh, 'ply_sha256': hashlib.sha256(encoded).hexdigest() if encoded else None,
                      'parity': True, 'samples_ms': samples,
                      'median_ms': {k: statistics.median(v) for k, v in samples.items()}}, indent=2))


if __name__ == '__main__':
    main()
