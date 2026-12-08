"""Compare complete ASGI JSON responses for a real Quest preview payload."""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

import trimesh
from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from scan2cad_recovery import quest_workspace_api, viewer_preview
from scan2cad_recovery.store import Store


def profile_workspace_models(preview: dict[str, Any]) -> dict[str, Any]:
    app = FastAPI()
    bound = {
        **preview,
        "display_face_bindings": [
            {"feature_id": "hole", "parameter_key": "radius", "surface_type": "CYLINDER"}
            if i % 4 == 0 else None
            for i in range(len(preview["display_faces"]))
        ],
    }
    results: dict[str, dict[str, Any]] = {}
    pack_ms: list[float] = []
    with tempfile.TemporaryDirectory(prefix="scan2cad-quest-json-") as temp:
        store = Store(Path(temp) / "workspace")
        quest_workspace_api.register_quest_workspace_routes(
            app,
            store,
            lambda: None,
            lambda *args, **kwargs: preview,
            lambda *args, **kwargs: bound,
        )
        pack = quest_workspace_api.pack_vr_preview

        def observe(*args: Any, **kwargs: Any) -> dict[str, Any]:
            start = time.perf_counter()
            result = pack(*args, **kwargs)
            pack_ms.append((time.perf_counter() - start) * 1000)
            return result

        with TestClient(app) as client:
            quest_workspace_api.pack_vr_preview = observe
            try:
                for route, prefix in (("source", "asset"), ("cad", "cad")):
                    url = (
                        f"/api/v1/projects/p/quest/workspace/models/{route}/{prefix}-"
                        + "f" * 24
                    )
                    reference = client.get(url)
                    reference.raise_for_status()
                    pack_ms.clear()
                    total_ms: list[float] = []
                    for _ in range(7):
                        start = time.perf_counter()
                        response = client.get(url)
                        total_ms.append((time.perf_counter() - start) * 1000)
                        assert (
                            response.status_code == 200
                            and response.content == reference.content
                        )
                    assert len(pack_ms) == len(total_ms)
                    payload = reference.json()
                    results[route] = {
                        "bytes": len(reference.content),
                        "faces": payload["triangle_count"],
                        "bindings": len(payload["display_face_bindings"]),
                        "pack_ms": pack_ms.copy(),
                        "http_ms": total_ms,
                        "pack_median_ms": statistics.median(pack_ms),
                        "http_median_ms": statistics.median(total_ms),
                        "remainder_median_ms": statistics.median(
                            t - p for t, p in zip(total_ms, pack_ms)
                        ),
                    }
            finally:
                quest_workspace_api.pack_vr_preview = pack
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace-models", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    loaded_mesh = trimesh.load(root / "fixtures/real_scans/bunny.ply", process=True)
    if not isinstance(loaded_mesh, trimesh.Trimesh):
        raise RuntimeError("Bunny fixture did not load as a triangle mesh")
    mesh = loaded_mesh
    preview = viewer_preview.sample_mesh_for_viewer(
        mesh.vertices, mesh.faces, seed=42, max_display_faces=150_000, max_display_points=120,
        _round_vertices=args.workspace_models,
    )
    preview.update(status="PREVIEW_ONLY", units="source_units", frame_id="SCAN_SOURCE")
    if args.workspace_models:
        print(json.dumps(profile_workspace_models(preview), indent=2))
        return
    payload = quest_workspace_api.pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id="test")
    arrays = ("xyz_vertices", "triangle_indices", "xyz_points")
    app = FastAPI()

    @app.get("/baseline")
    def baseline() -> dict[str, Any]:
        return payload

    @app.get("/candidate")
    def candidate() -> JSONResponse:
        encoded = jsonable_encoder({key: value for key, value in payload.items() if key not in arrays})
        encoded.update({key: payload[key] for key in arrays})
        return JSONResponse(encoded)

    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    with TestClient(app) as client:
        reference = client.get("/baseline")
        for i in range(9):
            for name in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
                started = time.perf_counter()
                response = client.get("/" + name)
                samples[name].append((time.perf_counter() - started) * 1000)
                assert response.status_code == reference.status_code
                assert response.headers["content-type"] == reference.headers["content-type"]
                assert response.json() == reference.json()
    print(json.dumps({"bytes": len(reference.content), "samples_ms": samples,
                      "median_ms": {key: statistics.median(values) for key, values in samples.items()},
                      "json_equal": True}, indent=2))


if __name__ == "__main__":
    main()
