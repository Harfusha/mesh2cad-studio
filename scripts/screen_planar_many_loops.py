"""Screen deterministic boundary starts on meshes with many loops."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery import planar_patches


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--grid', action='store_true')
    parser.add_argument('--fan', action='store_true')
    parser.add_argument('--fixture', choices=('many_small_holes', 'fandisk'))
    args = parser.parse_args()
    if sum(bool(value) for value in (args.grid, args.fan, args.fixture)) > 1:
        parser.error('choose only one input')
    code = inspect.getsource(planar_patches._boundary_loops)
    old = '''    while remaining:
        start = min(min(edge) for edge in remaining)'''
    new = '''    starts = iter(sorted(adjacency))
    while remaining:
        start = next(starts)
        while not any(tuple(sorted((start, neighbor))) in remaining for neighbor in adjacency[start]):
            start = next(starts)'''
    assert code.count(new) == 1
    namespace = dict(vars(planar_patches))
    exec(compile(code.replace(new, old), planar_patches.__file__, 'exec'), namespace)
    planar_patches_original = namespace['_boundary_loops']
    candidate = planar_patches._boundary_loops
    times = {}
    if args.grid or args.fixture:
        if args.grid:
            side = 64
            vertices = np.asarray([(float(x), float(y), 0.0) for y in range(side + 1) for x in range(side + 1)])
            face_list = []
            for y in range(side):
                for x in range(side):
                    if 1 <= x < side - 1 and 1 <= y < side - 1 and x % 3 == 1 and y % 3 == 1:
                        continue
                    a = y * (side + 1) + x
                    face_list.extend(((a, a + 1, a + side + 2), (a, a + side + 2, a + side + 1)))
            faces = np.asarray(face_list, dtype=np.int64)
        else:
            path = Path(__file__).resolve().parents[1] / 'fixtures/real_scans' / f'{args.fixture}.ply'
            mesh = trimesh.load(path, file_type='ply', force='mesh', process=True)
            vertices, faces = np.asarray(mesh.vertices), np.asarray(mesh.faces)
        measurements = {'baseline': [], 'candidate': []}
        expected = None
        for iteration in range(5):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                planar_patches._boundary_loops = planar_patches_original if mode == 'baseline' else candidate
                start = time.perf_counter()
                result = planar_patches.group_coplanar_triangle_patches(vertices, faces, tolerance=1e-8)
                measurements[mode].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(result, sort_keys=True, separators=(',', ':')).encode()
                if expected is not None:
                    assert expected == encoded
                expected = encoded
        if args.grid:
            assert len(result) == 1 and len(result[0]['boundary_loops']) > 100
        print(json.dumps({'fixture': args.fixture, 'faces': len(faces), 'patches': len(result),
                          'max_loops_per_patch': max((len(patch['boundary_loops']) for patch in result), default=0),
                          'samples_ms': measurements, 'median_ms': {k: statistics.median(v) for k, v in measurements.items()},
                          'sha256': hashlib.sha256(expected).hexdigest(), 'parity': True}, indent=2))
        return
    for count in ((10000,) if args.fan else (1, 2, 10, 100, 1000)):
        if args.fan:
            ring = np.arange(1, count + 1)
            faces = np.column_stack((np.zeros(count, dtype=np.int64), ring, np.roll(ring, -1)))
        else:
            faces = np.arange(count * 3, dtype=np.int64).reshape(-1, 3)
        expected = None
        measurements = {'baseline': [], 'candidate': []}
        for iteration in range(5):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                function = planar_patches_original if mode == 'baseline' else candidate
                start = time.perf_counter()
                result = function(faces)
                measurements[mode].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(result, separators=(',', ':')).encode()
                if expected is not None:
                    assert expected == encoded
                expected = encoded
        times[str(count)] = {'samples_ms': measurements, 'median_ms': {k: statistics.median(v) for k, v in measurements.items()},
                             'sha256': hashlib.sha256(expected).hexdigest(), 'parity': True}
    print(json.dumps(times, indent=2))


if __name__ == '__main__':
    main()
