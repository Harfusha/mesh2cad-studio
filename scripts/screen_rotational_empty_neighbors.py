"""Compare skipping normal calculation when a subdivision has no neighbors."""

from __future__ import annotations

import hashlib
import inspect
import json
import runpy
import statistics
import time
import warnings
from pathlib import Path
from typing import Any, Callable

import numpy as np

from scan2cad_recovery import scan_cleaning


def main() -> None:
    source = inspect.getsource(scan_cleaning.propose_rotational_mesh)
    old = """        if len(nearby) > 64:
            return None
        normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])"""
    new = """        if len(nearby) > 64:
            return None
        if not nearby:
            return []
        normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])"""
    if source.count(old) != 1:
        raise RuntimeError("Unexpected rotational mesh source")
    namespace = dict(vars(scan_cleaning))
    exec(compile(source.replace(old, new), scan_cleaning.__file__, "exec"), namespace)
    funcs: dict[str, Callable[..., Any]] = {
        "baseline": scan_cleaning.propose_rotational_mesh,
        "candidate": namespace["propose_rotational_mesh"],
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
    kwargs: dict[str, Any] = {
        "axis_origin": [0, 0, 0],
        "axis_direction": [0, 0, 1],
        "tolerance": .01,
    }

    def outcome(
        fn: Callable[..., Any],
        v: np.ndarray,
        f: np.ndarray,
        strict: bool,
    ) -> tuple[str | tuple[str, str], list[tuple[str, str]]]:
        with warnings.catch_warnings(record=True) as caught, np.errstate(all="raise" if strict else "warn"):
            warnings.simplefilter("always")
            value: str | tuple[str, str]
            try:
                result = fn(v, f, **kwargs)
                value = json.dumps(result, sort_keys=True, default=lambda x: x.tolist())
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
    if old_outcome[0] != new_outcome[0] or len(old_outcome[1]) != 4 or len(new_outcome[1]) != 2:
        raise AssertionError("Expected extreme-coordinate warning difference was not reproduced")
    vertices_list: list[np.ndarray] = []
    faces_list: list[list[int]] = []
    for z in np.arange(200) * .1:
        tri = np.array([[2., .3, z], [2.1, .4, z], [2., .4, z + .02]])
        for sector in range(4):
            a = sector * np.pi / 2
            rotation = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
            faces_list.append([len(vertices_list), len(vertices_list) + 1, len(vertices_list) + 2])
            vertices_list.extend(tri @ rotation.T)
    vertices = np.asarray(vertices_list)
    faces = np.asarray(faces_list, dtype=np.int64)
    timings: dict[str, list[float]] = {name: [] for name in funcs}
    expected: tuple[str | tuple[str, str], list[tuple[str, str]]] | None = None
    for i in range(5):
        for name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
            start = time.perf_counter()
            value = outcome(funcs[name], vertices, faces, False)
            timings[name].append((time.perf_counter() - start) * 1000)
            if expected is not None and value != expected:
                raise AssertionError("Benchmark parity mismatch")
            expected = value
    assert expected is not None
    if not isinstance(expected[0], str):
        raise RuntimeError("Benchmark raised instead of returning a mesh")
    payload = {"cases": len(cases), "strict_and_default": True, "faces": len(faces),
               "extreme_warning_counts": {"baseline": len(old_outcome[1]), "candidate": len(new_outcome[1])},
               "result_sha256": hashlib.sha256(expected[0].encode()).hexdigest(),
               "samples_ms": timings,
               "median_ms": {name: statistics.median(values) for name, values in timings.items()}}
    Path("docs/superpowers/evidence/rotational-empty-neighbors-screen-2026-12-01.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload["median_ms"]))


if __name__ == "__main__":
    main()
