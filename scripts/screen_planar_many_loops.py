"""Screen deterministic boundary starts on meshes with many loops."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
from numpy.typing import NDArray
import trimesh

from scan2cad_recovery import planar_patches


BoundaryLoopFunction = Callable[[np.ndarray], list[list[int]] | None]


def python_boundary_loops_baseline(
    faces: np.ndarray,
) -> list[list[int]] | None:
    edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    edges.sort(axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    if np.any(counts > 2):
        return None
    boundary = unique[counts == 1]
    adjacency: dict[int, list[int]] = {}
    for left, right in boundary:
        a, b = int(left), int(right)
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if not adjacency or any(len(neighbors) != 2 for neighbors in adjacency.values()):
        return None

    remaining: set[tuple[int, int]] = {
        (int(edge[0]), int(edge[1])) for edge in boundary
    }
    loops: list[list[int]] = []
    while remaining:
        start = min(min(edge) for edge in remaining)
        loop = [start]
        previous: int | None = None
        current = start
        while True:
            candidates = sorted(
                neighbor
                for neighbor in adjacency[current]
                if tuple(sorted((current, neighbor))) in remaining
                and neighbor != previous
            )
            if not candidates:
                return None
            following = candidates[0]
            edge = (min(current, following), max(current, following))
            remaining.remove(edge)
            if following == start:
                break
            if following in loop:
                return None
            loop.append(following)
            previous, current = current, following
        if len(loop) < 3:
            return None
        loops.append(loop)
    return loops


def _group_with_boundary_function(
    vertices: NDArray[np.float64],
    faces: NDArray[np.int64],
    boundary_function: BoundaryLoopFunction,
) -> list[dict[str, Any]]:
    original = planar_patches._boundary_loops
    try:
        setattr(planar_patches, "_boundary_loops", boundary_function)
        return planar_patches.group_coplanar_triangle_patches(
            vertices, faces, tolerance=1e-8
        )
    finally:
        setattr(planar_patches, "_boundary_loops", original)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--grid', action='store_true')
    parser.add_argument('--fan', action='store_true')
    parser.add_argument('--fixture', choices=('many_small_holes', 'fandisk'))
    args = parser.parse_args()
    if sum(bool(value) for value in (args.grid, args.fan, args.fixture)) > 1:
        parser.error('choose only one input')
    candidate = planar_patches._boundary_loops
    times: dict[str, dict[str, Any]] = {}
    if args.grid or args.fixture:
        vertices: NDArray[np.float64]
        faces: NDArray[np.int64]
        if args.grid:
            side = 64
            vertices = np.asarray([(float(x), float(y), 0.0) for y in range(side + 1) for x in range(side + 1)])
            face_list: list[tuple[int, int, int]] = []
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
            if not isinstance(mesh, trimesh.Trimesh):
                raise TypeError(f'expected triangle mesh, got {type(mesh).__name__}')
            vertices = np.asarray(mesh.vertices, dtype=np.float64)
            faces = np.asarray(mesh.faces, dtype=np.int64)
        measurements: dict[str, list[float]] = {'baseline': [], 'candidate': []}
        expected: bytes | None = None
        result: list[dict[str, Any]] = []
        for iteration in range(5):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                start = time.perf_counter()
                boundary_function = python_boundary_loops_baseline if mode == 'baseline' else candidate
                result = _group_with_boundary_function(vertices, faces, boundary_function)
                measurements[mode].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(result, sort_keys=True, separators=(',', ':')).encode()
                if expected is not None:
                    assert expected == encoded
                expected = encoded
        if args.grid:
            assert len(result) == 1 and len(result[0]['boundary_loops']) > 100
        assert expected is not None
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
                function = python_boundary_loops_baseline if mode == 'baseline' else candidate
                start = time.perf_counter()
                loops_result = function(faces)
                measurements[mode].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(loops_result, separators=(',', ':')).encode()
                if expected is not None:
                    assert expected == encoded
                expected = encoded
        assert expected is not None
        times[str(count)] = {'samples_ms': measurements, 'median_ms': {k: statistics.median(v) for k, v in measurements.items()},
                             'sha256': hashlib.sha256(expected).hexdigest(), 'parity': True}
    print(json.dumps(times, indent=2))


if __name__ == '__main__':
    main()
