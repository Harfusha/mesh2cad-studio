"""Compare complete local HTTP uploads before and after PLY parser fast paths."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from fastapi.testclient import TestClient

from scan2cad_recovery import importers
from scan2cad_recovery.api import create_app

ROOT = Path(__file__).resolve().parents[1]


def original_functions() -> tuple[
    Callable[..., tuple[np.ndarray, dict[str, Any]]],
    Callable[..., tuple[int | None, int | None]],
]:
    vertex_and_faces = inspect.getsource(importers.read_ply_with_metadata)
    for marker in (
        'and element.get("name") == "vertex"',
        'and element.get("name") == "face"',
        'and element["name"] == "face"',
    ):
        assert vertex_and_faces.count(marker) == 1
        vertex_and_faces = vertex_and_faces.replace(marker, "and False " + marker, 1)
    counts = inspect.getsource(importers._ply_intake_counts)
    marker = "if len(list_properties) == 1:"
    assert counts.count(marker) == 1
    counts = counts.replace(
        marker, "if False and len(list_properties) == 1:", 1
    )
    namespace = dict(vars(importers))
    exec(
        compile(vertex_and_faces + "\n" + counts, importers.__file__, "exec"), namespace
    )
    return namespace["read_ply_with_metadata"], namespace["_ply_intake_counts"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument(
        "--fixtures",
        nargs="+",
        default=["fandisk.ply", "bunny.ply"],
        choices=["fandisk.ply", "bunny.ply"],
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/superpowers/evidence/ply-http-upload-2026-11-30.json",
    )
    args = parser.parse_args()
    if args.runs < 5:
        parser.error("At least five measured pairs are required")
    baseline = original_functions()
    fast = (importers.read_ply_with_metadata, importers._ply_intake_counts)
    records = []
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-benchmark-") as temporary:
        app = create_app(Path(temporary) / "workspace", token="T" * 48)
        with TestClient(
            app,
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer " + "T" * 48},
        ) as client:
            for name in args.fixtures:
                path = ROOT / "fixtures/real_scans" / name
                payload = path.read_bytes()
                digest = hashlib.sha256(payload).hexdigest()
                timings: dict[str, list[float]] = {"baseline": [], "fast": []}
                outputs = {}
                try:
                    for index in range(args.runs + 1):
                        for mode in (
                            ("baseline", "fast")
                            if index % 2 == 0
                            else ("fast", "baseline")
                        ):
                            project = client.post(
                                "/api/v1/projects",
                                json={"name": f"{name} {mode} {index}"},
                            )
                            assert project.status_code == 201, project.text
                            selected = baseline if mode == "baseline" else fast
                            setattr(importers, "read_ply_with_metadata", selected[0])
                            setattr(importers, "_ply_intake_counts", selected[1])
                            start = time.perf_counter()
                            response = client.post(
                                f"/api/v1/projects/{project.json()['id']}/upload?expected_revision=0&filename={name}",
                                content=payload,
                                headers={"Content-Type": "application/octet-stream"},
                            )
                            elapsed = time.perf_counter() - start
                            assert response.status_code == 201, response.text
                            result = response.json()
                            assert result["sha256"] == digest
                            signature = (
                                result["point_count"],
                                result["intake_metadata"],
                                result["unit_metadata"],
                                result["calibrated"],
                            )
                            if index == 0:
                                outputs[mode] = signature
                            else:
                                assert signature == outputs[mode]
                                timings[mode].append(elapsed)
                    assert outputs["baseline"] == outputs["fast"]
                finally:
                    setattr(importers, "read_ply_with_metadata", fast[0])
                    setattr(importers, "_ply_intake_counts", fast[1])
                old, new = (
                    statistics.median(timings[mode]) for mode in ("baseline", "fast")
                )
                records.append(
                    {
                        "fixture": name,
                        "sha256": digest,
                        "point_count": outputs["fast"][0],
                        "baseline_median_s": old,
                        "fast_median_s": new,
                        "baseline_p95_s": float(np.percentile(timings["baseline"], 95)),
                        "fast_p95_s": float(np.percentile(timings["fast"], 95)),
                        "speedup": old / new,
                        "metadata_parity": True,
                        "baseline_samples_s": timings["baseline"],
                        "fast_samples_s": timings["fast"],
                    }
                )
    report = {
        "scenario": "local FastAPI TestClient complete upload to isolated temporary workspace",
        "runs_per_backend": args.runs,
        "warmups_per_backend": 1,
        "limitations": [
            "In-process HTTP client and temporary workspace, warm file cache; no network, installed app or user hardware scan."
        ],
        "cases": records,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
