"""Compare boundary-loop membership during complete planar patch grouping."""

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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixture', choices=('bunny', 'fandisk'))
    parser.add_argument('--samples', type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.samples <= 7:
        parser.error('samples must be 1..7')
    code = inspect.getsource(planar_patches._boundary_loops)
    assert code.count('        seen = {start}') == 1
    assert code.count('            if following in seen:') == 1
    assert code.count('            seen.add(following)') == 1
    code = code.replace('        seen = {start}\n', '')
    code = code.replace('            if following in seen:', '            if following in loop:')
    code = code.replace('            seen.add(following)\n', '')
    namespace = dict(vars(planar_patches))
    exec(compile(code, planar_patches.__file__, 'exec'), namespace)
    original = namespace['_boundary_loops']
    candidate = planar_patches._boundary_loops
    samples: dict[str, dict[str, object]] = {}
    cases: list[tuple[str, np.ndarray, np.ndarray]] = []
    if args.fixture:
        path = Path(__file__).resolve().parents[1] / 'fixtures/real_scans' / f'{args.fixture}.ply'
        mesh = trimesh.load(path, file_type='ply', force='mesh', process=True)
        if not isinstance(mesh, trimesh.Trimesh):
            raise TypeError('Expected a triangular mesh fixture')
        cases.append((args.fixture, np.asarray(mesh.vertices), np.asarray(mesh.faces)))
    else:
        for boundary_count in (200, 2000, 10000):
            angles = np.arange(boundary_count) * (2 * np.pi / boundary_count)
            vertices = np.vstack(([0.0, 0.0, 0.0], np.column_stack((np.cos(angles), np.sin(angles), np.zeros(boundary_count)))))
            faces = np.column_stack((np.zeros(boundary_count, dtype=np.int64), np.arange(1, boundary_count + 1), np.roll(np.arange(1, boundary_count + 1), -1)))
            cases.append((str(boundary_count), vertices, faces))
    for label, vertices, faces in cases:
        times: dict[str, list[float]] = {'baseline': [], 'candidate': []}
        expected: bytes | None = None
        boundary_calls: list[list[dict[str, int]]] = []
        for iteration in range(args.samples):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                function = original if mode == 'baseline' else candidate
                calls = []
                def observed(faces: np.ndarray) -> list[list[int]] | None:
                    result = function(faces)
                    calls.append({'faces': len(faces), 'loop_vertices': sum(map(len, result)) if result else 0})
                    return result
                planar_patches._boundary_loops = observed
                start = time.perf_counter()
                value = planar_patches.group_coplanar_triangle_patches(vertices, faces, tolerance=1e-5)
                times[mode].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(value, sort_keys=True).encode()
                if expected is not None:
                    assert expected == encoded
                expected = encoded
                boundary_calls.append(calls)
        planar_patches._boundary_loops = candidate
        assert all(calls == boundary_calls[0] for calls in boundary_calls)
        assert expected is not None
        samples[label] = {'input_faces': len(faces), 'patch_count': len(value), 'boundary_calls': boundary_calls[0],
                          'samples_ms': times, 'median_ms': {k: statistics.median(v) for k, v in times.items()},
                          'result_sha256': hashlib.sha256(expected).hexdigest(), 'parity': True}
    print(json.dumps(samples, indent=2))


if __name__ == '__main__':
    main()
