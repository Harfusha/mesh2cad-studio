"""Screen bounded NumPy flattening for complete Quest preview packing."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, TypeAlias, cast

import numpy as np
import trimesh

from scan2cad_recovery import quest_workspace_api, viewer_preview

Pack: TypeAlias = Callable[..., dict[str, Any]]
Outcome: TypeAlias = (
    tuple[Literal["ok"], dict[str, Any]] | tuple[Literal["error"], str, str]
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("numpy", "unroll"), default="numpy")
    args = parser.parse_args()
    original: Pack = quest_workspace_api.pack_vr_preview
    code = inspect.getsource(original)
    fast_start = "            if integers and type(entry) is list:\n"
    fast_end = "            for coord in entry:\n"
    has_fast_path = fast_start in code
    if has_fast_path:
        before, fast = code.split(fast_start, 1)
        _, after = fast.split(fast_end, 1)
        code = before + fast_end + after
        namespace: dict[str, Any] = dict(vars(quest_workspace_api))
        exec(compile(code, quest_workspace_api.__file__, "exec"), namespace)
        original = cast(Pack, namespace["pack_vr_preview"])
    marker = "        packed: list[int | float] = []\n        for entry in data:"
    branch = """        if len(data) >= 3000:
            import numpy as np
            native_types = (int,) if integers else (int, float)
            for entry in data:
                if type(entry) is not list or len(entry) != 3 or any(type(value) not in native_types for value in entry):
                    break
            else:
                try:
                    values = np.asarray(data, dtype=np.int64 if integers else np.float64)
                    if integers:
                        if not np.any(values < 0):
                            return values.reshape(-1).tolist()
                    elif np.isfinite(values).all() and not np.any(np.abs(values) > 10**9):
                        return values.reshape(-1).tolist()
                except (TypeError, ValueError, OverflowError):
                    pass
"""
    if args.mode == "unroll":
        marker = "            for coord in entry:\n"
        branch = """            if integers and type(entry) is list:
                a, b, c = entry
                if type(a) is not int or a < 0 or type(b) is not int or b < 0 or type(c) is not int or c < 0:
                    raise ValueError("VR_PREVIEW_INDEX_INVALID")
                packed.extend((a, b, c))
                continue
            if not integers and type(entry) is list and type(entry[0]) is float and type(entry[1]) is float and type(entry[2]) is float:
                a, b, c = entry
                if not math.isfinite(a) or abs(a) > 10**9 or not math.isfinite(b) or abs(b) > 10**9 or not math.isfinite(c) or abs(c) > 10**9:
                    raise ValueError("VR_PREVIEW_GEOMETRY_INVALID")
                packed.extend((a, b, c))
                continue
"""
    if code.count(marker) != 1:
        raise RuntimeError("Quest pack source changed")
    namespace = dict(vars(quest_workspace_api))
    exec(
        compile(
            code.replace(marker, branch + marker), quest_workspace_api.__file__, "exec"
        ),
        namespace,
    )
    candidate = cast(Pack, namespace["pack_vr_preview"])
    if has_fast_path and args.mode == "unroll":
        candidate = quest_workspace_api.pack_vr_preview
    root = Path(__file__).resolve().parents[1]
    path = root / "fixtures/real_scans/bunny.ply"
    loaded_mesh = trimesh.load(path, process=True)
    if not isinstance(loaded_mesh, trimesh.Trimesh):
        raise RuntimeError("Bunny fixture did not load as a triangle mesh")
    mesh = loaded_mesh
    source = viewer_preview.sample_mesh_for_viewer(
        mesh.vertices,
        mesh.faces,
        seed=42,
        max_display_faces=150_000,
        max_display_points=120,
    )
    source.update(
        {"status": "PREVIEW_ONLY", "units": "source_units", "frame_id": "SCAN_SOURCE"}
    )

    def outcome(function: Pack, data: dict[str, Any]) -> Outcome:
        try:
            return ("ok", function(data, model_type="SOURCE_SCAN", model_id="test"))
        except Exception as exc:
            return ("error", type(exc).__name__, str(exc))

    expected = outcome(original, source)
    if expected[0] != "ok":
        raise RuntimeError("Fixture baseline failed")
    expected_json = json.dumps(expected, separators=(",", ":"), allow_nan=True)
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    for iteration in range(7):
        for mode, function in (
            (("baseline", original), ("candidate", candidate))
            if iteration % 2 == 0
            else (("candidate", candidate), ("baseline", original))
        ):
            started = time.perf_counter()
            actual = outcome(function, source)
            samples[mode].append((time.perf_counter() - started) * 1000)
            if (
                json.dumps(actual, separators=(",", ":"), allow_nan=True)
                != expected_json
            ):
                raise RuntimeError("Fixture output changed")
    base = {
        "status": "PREVIEW_ONLY",
        "units": "mm",
        "display_vertices": [[0.0, 0.0, 0.0]] * 3000,
        "display_faces": [[0, 0, 0]] * 3000,
        "display_points": [[0.0, 0.0, 0.0]],
    }
    variants: list[tuple[str, int, list[object]] | None] = [
        None,
        ("display_vertices", 2999, [True, 0, 0]),
        ("display_vertices", 100, [float("nan"), 0, 0]),
        ("display_vertices", 10, [10**9 + 1, 0, 0]),
        ("display_vertices", 1000, [0, 0]),
        ("display_vertices", 1000, [10**500, 0, 0]),
        ("display_faces", 2999, [0, -1, 0]),
        ("display_faces", 2, [0, True, 0]),
        ("display_faces", 1000, [0, 0.0, 0]),
        ("display_faces", 1500, [0, 0, 3000]),
    ]
    for mutation in variants:
        data = dict(base)
        if mutation is not None:
            key, index, value = mutation
            values = data[key]
            if not isinstance(values, list):
                raise RuntimeError(f"Expected a list in mutation target {key}")
            mutated_values = values.copy()
            mutated_values[index] = value
            data[key] = mutated_values
        if outcome(original, data) != outcome(candidate, data):
            raise RuntimeError(f"Validation behavior changed for {mutation!r}")
    crossover = {}
    for size in (120, 3000):
        for kind, coordinate in (("float", 0.0), ("mixed", 0)):
            data = dict(base, display_vertices=[[coordinate, 0.0, 0.0]] * size,
                        display_faces=[[0, 0, 0]] * (size // 3))
            timings: dict[str, list[float]] = {"baseline": [], "candidate": []}
            expected_small = outcome(original, data)
            for iteration in range(15):
                order = (("baseline", original), ("candidate", candidate))
                for label, function in (order if iteration % 2 == 0 else reversed(order)):
                    started = time.perf_counter()
                    result = outcome(function, data)
                    timings[label].append((time.perf_counter() - started) * 1000)
                    if result != expected_small:
                        raise RuntimeError(f"Crossover output changed: {size}, {kind}")
            crossover[f"{size}_{kind}"] = {key: statistics.median(values) for key, values in timings.items()}
    print(
        json.dumps(
            {
                "mode": args.mode,
                "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "vertices": len(source["display_vertices"]),
                "faces": len(source["display_faces"]),
                "mutation_cases": len(variants),
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_parity": True,
                "crossover_median_ms": crossover,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
