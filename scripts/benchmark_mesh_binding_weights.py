"""Compare complete bound mesh previews using scalar and vectorized lookup."""

from __future__ import annotations

import inspect
import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery import viewer_preview


def main() -> None:
    code = inspect.getsource(viewer_preview.sample_mesh_for_viewer)
    scalar = """        weights = np.asarray(
            [sampling_p[np.searchsorted(valid_faces, index)] for index in remaining]
        )"""
    vector = "        weights = sampling_p[np.searchsorted(valid_faces, remaining)]"
    if scalar in code:
        baseline_code, candidate_code = code, code.replace(scalar, vector)
    elif vector in code:
        baseline_code, candidate_code = code.replace(vector, scalar), code
    else:
        raise RuntimeError("Unexpected source; update benchmark")
    functions: list[Callable[..., dict[str, Any]]] = []
    for source in (baseline_code, candidate_code):
        namespace = dict(vars(viewer_preview))
        exec(compile(source, viewer_preview.__file__, "exec"), namespace)
        functions.append(
            cast(Callable[..., dict[str, Any]], namespace["sample_mesh_for_viewer"])
        )

    path = Path(__file__).resolve().parents[1] / "fixtures/real_scans/bunny.ply"
    mesh = trimesh.load(path, process=True)
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError("Bunny fixture did not load as a triangle mesh")
    bindings: list[dict[str, str] | None] = [None] * len(mesh.faces)
    for index in range(0, len(bindings), 500):
        bindings[index] = {"feature_id": str(index), "parameter_key": "radius", "surface_type": "cylinder"}
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    expected: str | None = None
    for iteration in range(7):
        order = (("baseline", functions[0]), ("candidate", functions[1]))
        for label, function in (order if iteration % 2 == 0 else reversed(order)):
            start = time.perf_counter()
            result = function(mesh.vertices, mesh.faces, seed=42, max_display_faces=10000,
                              max_display_points=120, face_bindings=bindings)
            samples[label].append((time.perf_counter() - start) * 1000)
            encoded = json.dumps(result, separators=(",", ":"))
            if expected is None:
                expected = encoded
            assert encoded == expected
    print(json.dumps({"faces": len(mesh.faces), "bound_faces": sum(item is not None for item in bindings),
                      "display_faces": 10000, "samples_ms": samples,
                      "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                      "exact_json_parity": True}, indent=2))


if __name__ == "__main__":
    main()
