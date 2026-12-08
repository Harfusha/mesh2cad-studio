"""Screen component counting without submesh creation for open meshes."""

from __future__ import annotations

import inspect
import json
import statistics
import time
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np
import trimesh

from scan2cad_recovery import smart_cad_engine


def main() -> None:
    candidate = smart_cad_engine.mesh_surface_topology
    code = inspect.getsource(candidate)
    start = code.index("    if (\n        (boundary_edges or nonmanifold_edges)")
    end = code.index("    closed_component_count = 0", start)
    namespace: dict[str, Any] = dict(vars(smart_cad_engine))
    exec(
        compile(
            code[:start]
            + "    components = mesh.split(only_watertight=False)\n"
            + code[end:],
            smart_cad_engine.__file__,
            "exec",
        ),
        namespace,
    )
    original = cast(
        Callable[[np.ndarray, np.ndarray], dict[str, Any]],
        namespace["mesh_surface_topology"],
    )
    sphere = trimesh.creation.icosphere(subdivisions=4)
    open_faces = sphere.faces[sphere.triangles_center[:, 2] < 0.3]
    disconnected_vertices = np.arange(600 * 9, dtype=float).reshape(-1, 3)
    disconnected_faces = np.arange(600 * 3, dtype=np.int64).reshape(-1, 3)
    root = Path(__file__).resolve().parents[1]
    bunny = trimesh.load_mesh(root / "fixtures/real_scans/bunny.ply", process=False)
    if not isinstance(bunny, trimesh.Trimesh):
        raise TypeError("Bunny fixture must load as one triangle mesh")
    cases = {
        "closed_sphere": (sphere.vertices, sphere.faces),
        "open_sphere": (sphere.vertices, open_faces),
        "isolated_triangles": (disconnected_vertices, disconnected_faces),
        "bunny": (bunny.vertices, bunny.faces),
        "nonmanifold": (
            np.array(
                [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]], dtype=float
            ),
            np.array([[0, 1, 2], [1, 0, 3], [0, 1, 4]]),
        ),
        "degenerate": (
            np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float),
            np.array([[0, 0, 1], [0, 1, 2]]),
        ),
        "negative_index": (
            np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float),
            np.array([[-1, 0, 1]]),
        ),
        "out_of_range": (
            np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float),
            np.array([[0, 1, 9]]),
        ),
        "nonfinite": (
            np.array([[0, 0, 0], [1, 0, 0], [0, np.nan, 0]], dtype=float),
            np.array([[0, 1, 2]]),
        ),
    }

    def outcome(
        function: Callable[[np.ndarray, np.ndarray], dict[str, Any]],
        vertices: np.ndarray,
        faces: np.ndarray,
    ) -> tuple[str, Any]:
        try:
            return ("ok", function(vertices, faces))
        except Exception as exc:
            return (type(exc).__name__, str(exc))

    report: dict[str, Any] = {}
    for name, (vertices, faces) in cases.items():
        samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
        reference: tuple[str, Any] | None = None
        parity = True
        for iteration in range(5):
            modes = (("baseline", original), ("candidate", candidate))
            for mode, function in modes if iteration % 2 == 0 else modes[::-1]:
                started = time.perf_counter()
                result = outcome(function, vertices, faces)
                samples[mode].append((time.perf_counter() - started) * 1000)
                if reference is not None and json.dumps(
                    result, sort_keys=True
                ) != json.dumps(reference, sort_keys=True):
                    parity = False
                if reference is None:
                    reference = result
        if reference is None:
            raise RuntimeError(f"No topology samples were recorded for {name}")
        report[name] = {
            "vertices": len(vertices),
            "faces": len(faces),
            "outcome": reference[0],
            "samples_ms": samples,
            "median_ms": {
                key: statistics.median(values) for key, values in samples.items()
            },
            "exact_parity": parity,
        }
    rng = np.random.default_rng(20261201)
    mismatches: list[dict[str, Any]] = []
    for iteration in range(300):
        count = int(rng.integers(3, 35))
        vertices = rng.normal(size=(count, 3))
        if iteration % 13 == 0:
            vertices[0, 0] = np.nan
        faces = rng.integers(
            -1 if iteration % 7 == 0 else 0,
            count + (1 if iteration % 11 == 0 else 0),
            size=(int(rng.integers(1, 70)), 3),
        )
        expected = outcome(original, vertices, faces)
        actual = outcome(candidate, vertices, faces)
        if json.dumps(expected, sort_keys=True) != json.dumps(actual, sort_keys=True):
            mismatches.append(
                {
                    "iteration": iteration,
                    "expected": repr(expected)[:500],
                    "actual": repr(actual)[:500],
                }
            )
    report["randomized"] = {"cases": 300, "mismatches": mismatches}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
