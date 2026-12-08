"""Compare complete Quest packing with previous validation checks."""

from __future__ import annotations

import argparse
import inspect
import json
import statistics
import time
from typing import Any, cast

import trimesh

from scan2cad_recovery import quest_workspace_api, viewer_preview


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("float", "index", "bindings"), default="float")
    parser.add_argument("--binding-stride", type=int, choices=(1, 4), default=1)
    args = parser.parse_args()
    mode = args.mode
    code = inspect.getsource(quest_workspace_api.pack_vr_preview)
    if mode == "float":
        current = "if not (-1e9 <= a <= 1e9 and -1e9 <= b <= 1e9 and -1e9 <= c <= 1e9):"
        previous = """if (not math.isfinite(a) or abs(a) > 10**9
                        or not math.isfinite(b) or abs(b) > 10**9
                        or not math.isfinite(c) or abs(c) > 10**9):"""
    elif mode == "index":
        current = "if triangle_indices and max(triangle_indices) >= len(vertices):"
        previous = "if any(i >= len(vertices) for i in triangle_indices):"
    else:
        start = code.index("            if type(binding) is dict:")
        end = code.index("            if (\n                not isinstance(binding, dict)", start)
        current, previous = code[start:end], ""
    if code.count(current) != 1:
        raise RuntimeError("Unexpected validation source")
    namespace: dict[str, Any] = dict(vars(quest_workspace_api))
    exec(compile(code.replace(current, previous), quest_workspace_api.__file__, "exec"), namespace)
    baseline = namespace["pack_vr_preview"]
    candidate = quest_workspace_api.pack_vr_preview
    mesh = cast(
        trimesh.Trimesh,
        trimesh.load("fixtures/real_scans/bunny.ply", process=True),
    )
    source = viewer_preview.sample_mesh_for_viewer(
        mesh.vertices, mesh.faces, seed=42, max_display_faces=150_000, max_display_points=120
    )
    source.update(status="PREVIEW_ONLY", units="source_units", frame_id="SCAN_SOURCE")
    model_type = "SOURCE_SCAN"
    if mode == "bindings":
        model_type = "CAD_CANDIDATE"
        source["display_face_bindings"] = [
            {"feature_id": f"feature-{i // 10}", "parameter_key": "radius", "surface_type": "CYLINDER"}
            if i % args.binding_stride == 0 else None
            for i in range(len(source["display_faces"]))
        ]
    expected = baseline(source, model_type=model_type, model_id="test")
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    for iteration in range(7):
        variants = (("baseline", baseline), ("candidate", candidate))
        for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
            started = time.perf_counter()
            result = function(source, model_type=model_type, model_id="test")
            samples[name].append((time.perf_counter() - started) * 1000)
            assert result == expected
    print(json.dumps({
        "mode": mode,
        "vertices": len(source["display_vertices"]),
        "faces": len(source["display_faces"]),
        "bindings": len(expected["display_face_bindings"]),
        "exact_parity": True,
        "samples_ms": samples,
        "median_ms": {name: statistics.median(values) for name, values in samples.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
