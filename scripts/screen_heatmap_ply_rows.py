"""Screen chunked built-in numeric formatting in full heatmap export."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery import heatmap_generator, importers


def main() -> None:
    code = inspect.getsource(heatmap_generator.HeatmapGenerator.generate_heatmap)
    old = '''            for i in range(n):
                lines.append(
                    f"{pts[i, 0]:.4f} {pts[i, 1]:.4f} {pts[i, 2]:.4f} "
                    f"{colors[i, 0]} {colors[i, 1]} {colors[i, 2]}"
                )'''
    new = '''            for start in range(0, n, 4096):
                point_rows = pts[start : start + 4096].tolist()
                color_rows = colors[start : start + 4096].tolist()
                lines.append("\\n".join(
                    f"{x:.4f} {y:.4f} {z:.4f} {r} {g} {b}"
                    for (x, y, z), (r, g, b, _alpha) in zip(point_rows, color_rows)
                ))'''
    assert code.count(new) == 1
    namespace = dict(vars(heatmap_generator))
    exec(compile('if True:\n' + code.replace(new, old), heatmap_generator.__file__, 'exec'), namespace)
    baseline = namespace['generate_heatmap']
    generator = heatmap_generator.HeatmapGenerator()
    points = importers.load_scan(Path('fixtures/real_scans/bunny.ply'), 'ply')
    reference = points[::20]
    samples: dict[str, list[float]] = {'baseline': [], 'candidate': []}
    expected: tuple[dict[str, Any], bytes] | None = None
    with tempfile.TemporaryDirectory(prefix='scan2cad-heatmap-ply-') as temp:
        for iteration in range(7):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                path = Path(temp) / f'{mode}-{iteration}.ply'
                start = time.perf_counter()
                value = (baseline(generator, points, reference, path) if mode == 'baseline'
                         else generator.generate_heatmap(points, reference, path))
                samples[mode].append((time.perf_counter() - start) * 1000)
                result = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in value.items()}
                result['output_ply'] = None
                actual = result, path.read_bytes()
                if expected is not None:
                    assert expected == actual
                expected = actual
    if expected is None:
        raise RuntimeError("No heatmap exports were produced")
    print(json.dumps({'points': len(points), 'ply_sha256': hashlib.sha256(expected[1]).hexdigest(),
                      'parity': True, 'samples_ms': samples,
                      'median_ms': {k: statistics.median(v) for k, v in samples.items()}}, indent=2))


if __name__ == '__main__':
    main()
