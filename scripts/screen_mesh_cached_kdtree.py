"""Screen reuse of trimesh's nearest-vertex tree without changing globals."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import statistics
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np
import trimesh
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from scan2cad_recovery.metrology_benchmark import compute_point_to_mesh_distance


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--subdivisions', type=int, default=5, choices=range(1, 7))
    parser.add_argument('--samples', type=int, default=7)
    parser.add_argument('--fixture', choices=('bunny', 'fandisk'))
    parser.add_argument('--concurrent', action='store_true')
    parser.add_argument('--fuzz', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.samples <= 7:
        parser.error('samples must be 1..7')
    rng = np.random.default_rng(42)
    source_sha = None
    if args.fixture:
        path = Path(__file__).resolve().parents[1] / 'fixtures/real_scans' / f'{args.fixture}.ply'
        source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        mesh = cast(
            trimesh.Trimesh,
            trimesh.load(path, file_type='ply', force='mesh', process=True),
        )
        indices = rng.choice(len(mesh.vertices), size=min(3986, len(mesh.vertices)), replace=False)
        points = np.asarray(mesh.vertices)[indices].copy()
        points += rng.normal(scale=float(mesh.scale) * 0.0001, size=points.shape)
    else:
        mesh = trimesh.creation.icosphere(subdivisions=args.subdivisions, radius=1)
        points = rng.normal(size=(3986, 3))
        points /= np.linalg.norm(points, axis=1)[:, None]
        points *= rng.uniform(.98, 1.02, size=(len(points), 1))
    original_nearby = trimesh.proximity.nearby_faces
    original_closest = trimesh.proximity.closest_point
    if original_nearby.__closure__ or original_closest.__closure__:
        raise RuntimeError('Unexpected trimesh closures')

    def candidate(target: trimesh.Trimesh, queries: np.ndarray) -> np.ndarray:
        tree = cKDTree(target.vertices[target.referenced_vertices])
        nearby_globals = dict(original_nearby.__globals__)
        nearby_globals['cKDTree'] = lambda _vertices: tree
        nearby = types.FunctionType(original_nearby.__code__, nearby_globals, argdefs=original_nearby.__defaults__)
        closest_globals = dict(original_closest.__globals__)
        closest_globals['nearby_faces'] = nearby
        closest = types.FunctionType(original_closest.__code__, closest_globals, argdefs=original_closest.__defaults__)
        return np.concatenate([closest(target, queries[i:i + 512])[1] for i in range(0, len(queries), 512)])

    samples: dict[str, list[float]] = {'baseline': [], 'cached': []}
    expected: np.ndarray | None = None
    for iteration in range(args.samples):
        for mode in (('baseline', 'cached') if iteration % 2 == 0 else ('cached', 'baseline')):
            start = time.perf_counter()
            values = compute_point_to_mesh_distance(points, mesh, batch_size=512) if mode == 'baseline' else candidate(mesh, points)
            samples[mode].append((time.perf_counter() - start) * 1000)
            if expected is not None:
                np.testing.assert_array_equal(values, expected)
            expected = values
    if args.concurrent:
        targets = [mesh.copy(), mesh.copy()]
        queries = [points.copy(), points.copy() + float(mesh.scale) * 0.0002]
        expected_concurrent = [compute_point_to_mesh_distance(query, target, batch_size=512) for target, query in zip(targets, queries)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(candidate, targets, queries))
        for actual, expected_value in zip(results, expected_concurrent):
            np.testing.assert_array_equal(actual, expected_value)
        assert trimesh.proximity.nearby_faces is original_nearby and trimesh.proximity.closest_point is original_closest
    fuzz_cases = 0
    fuzz_outcomes: dict[str, int] = {}
    if args.fuzz:
        fuzz_rng = np.random.default_rng(20261202)
        for case in range(60):
            vertices = fuzz_rng.normal(size=(30, 3)) * (1e-6 if case % 3 == 0 else 1.0 if case % 3 == 1 else 1e5)
            if case % 4 == 0:
                vertices += np.array([1e9, -1e9, 1e9])
            faces = fuzz_rng.integers(0, 25, size=(40, 3))
            if case % 2 == 0:
                faces[::5, 1] = faces[::5, 0]
            target = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
            fuzz_queries = vertices[fuzz_rng.integers(0, len(vertices), size=73)] + fuzz_rng.normal(size=(73, 3)) * 1e-7
            def outcome(fn: Callable[[], np.ndarray]) -> tuple[str, np.ndarray | str]:
                try:
                    return ('ok', fn())
                except Exception as exc:
                    return (type(exc).__name__, str(exc))
            expected_fuzz = outcome(lambda: compute_point_to_mesh_distance(fuzz_queries, target, batch_size=512))
            actual_fuzz = outcome(lambda: candidate(target, fuzz_queries))
            assert expected_fuzz[0] == actual_fuzz[0], case
            if expected_fuzz[0] == 'ok':
                assert isinstance(expected_fuzz[1], np.ndarray)
                assert isinstance(actual_fuzz[1], np.ndarray)
                np.testing.assert_array_equal(expected_fuzz[1], actual_fuzz[1])
            else:
                assert isinstance(expected_fuzz[1], str)
                assert isinstance(actual_fuzz[1], str)
                assert expected_fuzz[1] == actual_fuzz[1], case
            fuzz_outcomes[expected_fuzz[0]] = fuzz_outcomes.get(expected_fuzz[0], 0) + 1
            fuzz_cases += 1
    assert expected is not None
    print(json.dumps({'points': len(points), 'faces': len(mesh.faces), 'fixture': args.fixture, 'source_sha256': source_sha,
                      'concurrent_parity': args.concurrent, 'fuzz_cases': fuzz_cases, 'fuzz_outcomes': fuzz_outcomes, 'bit_exact': True,
                      'sha256': hashlib.sha256(expected.tobytes()).hexdigest(), 'samples_ms': samples,
                      'median_ms': {k: statistics.median(v) for k, v in samples.items()}}, indent=2))


if __name__ == '__main__':
    main()
