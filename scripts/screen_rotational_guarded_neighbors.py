"""Screen a guarded empty-neighbor fast path for rotational subdivisions."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import runpy
import statistics
import time
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

from scan2cad_recovery import scan_cleaning


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--missing-sector", action="store_true")
    parser.add_argument("--dense", action="store_true")
    parser.add_argument("--lazy-screen", action="store_true")
    parser.add_argument("--adaptive-screen", action="store_true")
    parser.add_argument("--normal-cache-screen", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("docs/superpowers/evidence/rotational-guarded-neighbors-production-2026-12-01.json"))
    args = parser.parse_args()
    if sum(bool(item) for item in (args.fixture, args.missing_sector, args.dense)) > 1:
        parser.error("choose only one geometry")
    if sum((args.lazy_screen, args.adaptive_screen, args.normal_cache_screen)) > 1:
        parser.error("choose one experimental screen")
    source = inspect.getsource(scan_cleaning.propose_rotational_mesh)
    old = """        if len(nearby) > 64:
            return None
        normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])"""
    new = """        if len(nearby) > 64:
            return None
        if not nearby and normals_safe:
            return []
        normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])"""
    position = '''        groups = []
        ambiguous = False
        has_split = False'''
    preflight = '''        expected_parts = np.asarray([tri, *(part for pattern in patterns for part in pattern)])
        normals_safe = False
        try:
            with np.errstate(all="raise"):
                check_normals = np.cross(expected_parts[:, 1] - expected_parts[:, 0],
                                         expected_parts[:, 2] - expected_parts[:, 0])
                check_normals /= np.linalg.norm(check_normals, axis=1)[:, None]
                normals_safe = bool(np.isfinite(check_normals).all())
        except FloatingPointError:
            pass
        groups = []
        ambiguous = False
        has_split = False'''
    if source.count(new) != 1 or source.count(preflight) != 1:
        raise RuntimeError("Unexpected rotational pattern source")
    namespace = dict(vars(scan_cleaning))
    exec(compile(source.replace(new, old).replace(preflight, position), scan_cleaning.__file__, "exec"), namespace)
    funcs: dict[str, Callable[..., Any]] = {
        "baseline": cast(Callable[..., Any], namespace["propose_rotational_mesh"]),
        "candidate": scan_cleaning.propose_rotational_mesh,
    }
    if args.lazy_screen or args.adaptive_screen:
        lazy = '''        if not nearby:
            nonlocal normals_safe
            if normals_safe is None:
                expected_parts = np.asarray([anchor_tri, *(part for pattern in patterns for part in pattern)])
                normals_safe = False
                try:
                    with np.errstate(all="raise"):
                        check_normals = np.cross(expected_parts[:, 1] - expected_parts[:, 0],
                                                 expected_parts[:, 2] - expected_parts[:, 0])
                        check_normals /= np.linalg.norm(check_normals, axis=1)[:, None]
                        normals_safe = bool(np.isfinite(check_normals).all())
                except FloatingPointError:
                    pass
            if normals_safe:
                return []
'''
        eager_guard = '''        if not nearby and normals_safe:
            return []
'''
        lazy_preflight = '''        anchor_tri = tri
        normals_safe = None
        groups = []
        ambiguous = False
        has_split = False'''
        if source.count(eager_guard) != 1:
            raise RuntimeError("Unexpected rotational guard")
        candidate_source = source.replace(eager_guard, lazy).replace(preflight, lazy_preflight)
        if args.adaptive_screen:
            marker = '''    requires_full_resolution = False
    for anchor in np.flatnonzero(eligible):'''
            marked = '''    requires_full_resolution = False
    dense_anchors = np.zeros(len(triangles), dtype=bool)
    for anchor in np.flatnonzero(eligible):'''
            density = '''            if len(local) > 1:
                ambiguous = True'''
            density_marked = '''            if len(local) > 1:
                dense_anchors[anchor] = len(local) > 64
                ambiguous = True'''
            eager_block = preflight.replace("        groups = []\n        ambiguous = False\n        has_split = False", "")
            conditional = "        anchor_tri = tri\n        if dense_anchors[anchor]:\n            normals_safe = None\n        else:\n" + "".join("    " + line for line in eager_block.splitlines(keepends=True)) + position
            if candidate_source.count(marker) != 1 or candidate_source.count(density) != 1:
                raise RuntimeError("Unexpected first-pass source")
            candidate_source = candidate_source.replace(marker, marked).replace(density, density_marked).replace(lazy_preflight, conditional)
        namespace = dict(vars(scan_cleaning))
        exec(compile(candidate_source,
                     scan_cleaning.__file__, "exec"), namespace)
        funcs = {
            "baseline": scan_cleaning.propose_rotational_mesh,
            "candidate": cast(Callable[..., Any], namespace["propose_rotational_mesh"]),
        }
    if args.normal_cache_screen:
        normal = '''        normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])
        normal /= np.linalg.norm(normal)'''
        cached = '''        key = id(expected)
        normal = normal_cache.get(key) if normals_safe else None
        if normal is None:
            normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])
            normal /= np.linalg.norm(normal)
            if normals_safe:
                normal_cache[key] = normal'''
        if source.count(normal) != 1 or source.count(position) != 1:
            raise RuntimeError("Unexpected rotational normal source")
        candidate_source = source.replace(normal, cached).replace(position, "        normal_cache = {}\n" + position)
        namespace = dict(vars(scan_cleaning))
        exec(compile(candidate_source, scan_cleaning.__file__, "exec"), namespace)
        funcs = {
            "baseline": scan_cleaning.propose_rotational_mesh,
            "candidate": cast(Callable[..., Any], namespace["propose_rotational_mesh"]),
        }
    fixtures = runpy.run_path("tests/test_rotational_mesh_evidence.py")
    cases: list[tuple[np.ndarray, np.ndarray]] = []
    for missing in (None, 0, 1, 2, 3):
        cases.append(fixtures["mesh"](missing))
    for edge in range(3):
        v, f, _ = fixtures["edge_split_mesh"](edge)
        cases.extend(((v, f), (v, f[:-1]), (v, np.vstack((f, f[-1])))))
    v, f = fixtures["mesh"]()
    cases.extend(((v, f[:, [0, 2, 1]]), (v * 1e15, f), (v * 1e-8, f)))
    rng = np.random.default_rng(20261203)
    for _ in range(60):
        noisy = v + rng.normal(0.0, rng.choice((1e-8, 1e-4, .005)), size=v.shape)
        shuffled_faces = f[rng.permutation(len(f))].copy()
        if rng.integers(2):
            shuffled_faces = np.vstack((shuffled_faces, shuffled_faces[rng.integers(len(f))]))
        cases.append((noisy, shuffled_faces))
    kwargs: dict[str, Any] = {"axis_origin": [0, 0, 0], "axis_direction": [0, 0, 1], "tolerance": .01}

    def outcome(
        fn: Callable[..., Any], v: np.ndarray, f: np.ndarray, strict: bool
    ) -> tuple[str | tuple[str, str], list[tuple[str, str]]]:
        with warnings.catch_warnings(record=True) as caught, np.errstate(all="raise" if strict else "warn"):
            warnings.simplefilter("always")
            try:
                result = fn(v, f, **kwargs)
                value: str | tuple[str, str] = json.dumps(
                    result, sort_keys=True, default=lambda x: x.tolist()
                )
            except Exception as exc:
                value = (type(exc).__name__, str(exc))
        return value, [(type(item.message).__name__, str(item.message)) for item in caught]

    for v, f in cases:
        for strict in (False, True):
            if outcome(funcs["baseline"], v, f, strict) != outcome(funcs["candidate"], v, f, strict):
                raise AssertionError(f"Differential mismatch, strict={strict}, faces={len(f)}")
    extreme = np.array([[1e16, 1e16, 0], [1e16 + 2, 1e16, 0], [1e16, 1e16 + 2, 0]])
    triangle = np.array([[0, 1, 2]], dtype=np.int64)
    old_outcome = outcome(funcs["baseline"], extreme, triangle, False)
    new_outcome = outcome(funcs["candidate"], extreme, triangle, False)
    if old_outcome != new_outcome:
        raise AssertionError("Extreme-coordinate warning parity failed")
    if outcome(funcs["baseline"], extreme, triangle, True) != outcome(funcs["candidate"], extreme, triangle, True):
        raise AssertionError("Extreme-coordinate strict parity failed")
    if args.fixture:
        import trimesh

        mesh = trimesh.load(args.fixture, file_type="ply", force="mesh", process=True)
        if not isinstance(mesh, trimesh.Trimesh):
            raise TypeError("Expected the fixture to load as one triangle mesh")
        vertices = np.asarray(mesh.vertices, dtype=np.float64)
        vertices = (vertices - (vertices.min(axis=0) + vertices.max(axis=0)) / 2) * (
            10.0 / np.ptp(vertices, axis=0).max()
        )
        faces = np.asarray(mesh.faces, dtype=np.int64)
        triangles = vertices[faces]
        valid = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0],
                                        triangles[:, 2] - triangles[:, 0]), axis=1) > 1e-12
        faces = faces[valid]
        faces = faces[np.linspace(0, len(faces) - 1, min(800, len(faces)), dtype=int)]
    elif args.dense:
        vertex_rows: list[np.ndarray] = []
        face_rows: list[list[int]] = []
        tri = np.array([[2., .3, 0.], [2.001, .3, 0.], [2., .301, 0.]])
        for sector in range(4):
            a = sector * np.pi / 2
            rotation = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
            offset = len(vertex_rows)
            vertex_rows.extend(tri @ rotation.T)
            face_rows.extend([[offset, offset + 1, offset + 2]] * 100)
        vertices, faces = np.asarray(vertex_rows), np.asarray(face_rows, dtype=np.int64)
    else:
        vertex_rows = []
        face_rows = []
        for z in np.arange(200) * .1:
            tri = np.array([[2., .3, z], [2.1, .4, z], [2., .4, z + .02]])
            for sector in range(4):
                if args.missing_sector and sector == 3:
                    continue
                a = sector * np.pi / 2
                rotation = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
                face_rows.append([len(vertex_rows), len(vertex_rows) + 1, len(vertex_rows) + 2])
                vertex_rows.extend(tri @ rotation.T)
        vertices, faces = np.asarray(vertex_rows), np.asarray(face_rows, dtype=np.int64)
    timings: dict[str, list[float]] = {name: [] for name in funcs}
    expected: tuple[str | tuple[str, str], list[tuple[str, str]]] | None = None
    for i in range(5):
        for backend_name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
            start = time.perf_counter()
            value = outcome(funcs[backend_name], vertices, faces, False)
            timings[backend_name].append((time.perf_counter() - start) * 1000)
            if expected is not None and value != expected:
                raise AssertionError("Benchmark parity mismatch")
            expected = value
    if expected is None or not isinstance(expected[0], str):
        raise AssertionError("Benchmark did not produce a JSON result")
    result = json.loads(expected[0])
    if args.missing_sector and not result["added_triangles"]:
        raise AssertionError("Expected rotational repairs were not generated")
    payload = {"cases": len(cases), "strict_and_default": True, "faces": len(faces),
               "missing_sector": args.missing_sector,
               "dense": args.dense,
               "lazy_screen": args.lazy_screen,
               "adaptive_screen": args.adaptive_screen,
               "normal_cache_screen": args.normal_cache_screen,
               "repair_faces": len(result["added_triangles"]), "result_reason": result["reason"],
               "fixture": str(args.fixture) if args.fixture else None,
               "fixture_sha256": hashlib.sha256(args.fixture.read_bytes()).hexdigest() if args.fixture else None,
               "source_sha256": hashlib.sha256(Path(scan_cleaning.__file__).read_bytes()).hexdigest(),
               "extreme_warning_counts": {"baseline": len(old_outcome[1]), "candidate": len(new_outcome[1])},
               "result_sha256": hashlib.sha256(expected[0].encode()).hexdigest(),
               "samples_ms": timings,
               "median_ms": {name: statistics.median(values) for name, values in timings.items()}}
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload["median_ms"]))


if __name__ == "__main__":
    main()
