"""Profile selected stages of a local PLY upload in an isolated workspace."""

from __future__ import annotations

import hashlib
import json
import statistics
import tempfile
import time
from contextlib import ExitStack
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery.pointcloud_octree import PointCloudOctreeBuilder
from scan2cad_recovery.routes import scans
from scan2cad_recovery.store import Store

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    payload = (ROOT / "fixtures/real_scans/bunny.ply").read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    stages: dict[str, float] = {}
    records: list[dict[str, Any]] = []

    def timed(name: str, original: Callable[..., object]) -> Callable[..., object]:
        def wrapper(*args: object, **kwargs: object) -> object:
            start = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                stages[name] = stages.get(name, 0.0) + time.perf_counter() - start

        return wrapper

    hooks = [
        (scans, "load_scan"),
        (scans, "scan_intake_metadata"),
        (scans, "detect_declared_units_file"),
        (PointCloudOctreeBuilder, "build"),
        (Store, "publish"),
    ]
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-profile-") as temporary:
        app = create_app(Path(temporary) / "workspace", token="T" * 48)
        with ExitStack() as stack:
            for owner, name in hooks:
                original = getattr(owner, name)
                stack.enter_context(patch.object(owner, name, timed(name, original)))
            client = stack.enter_context(
                TestClient(
                    app,
                    base_url="http://127.0.0.1",
                    headers={"Authorization": "Bearer " + "T" * 48},
                )
            )
            for index in range(22):
                project = client.post(
                    "/api/v1/projects", json={"name": f"profile {index}"}
                )
                assert project.status_code == 201, project.text
                stages.clear()
                start = time.perf_counter()
                response = client.post(
                    f"/api/v1/projects/{project.json()['id']}/upload?expected_revision=0&filename=bunny.ply",
                    content=payload,
                    headers={"Content-Type": "application/octet-stream"},
                )
                total = time.perf_counter() - start
                assert response.status_code == 201, response.text
                assert response.json()["sha256"] == digest
                if index:
                    records.append(
                        {
                            "total_s": total,
                            "stages_s": stages.copy(),
                            "other_s": total - sum(stages.values()),
                        }
                    )
    summary: dict[str, dict[str, float]] = {}
    for key in ("total_s", "other_s"):
        values = [record[key] for record in records]
        summary[key] = {
            "median": statistics.median(values),
            "p95": float(np.percentile(values, 95)),
            "max": max(values),
        }
    for name in (item[1] for item in hooks):
        values = [record["stages_s"].get(name, 0.0) for record in records]
        summary[name] = {
            "median": statistics.median(values),
            "p95": float(np.percentile(values, 95)),
            "max": max(values),
        }
    report = {
        "scenario": "instrumented local TestClient PLY upload",
        "fixture_sha256": digest,
        "runs": len(records),
        "warmups": 1,
        "summary": summary,
        "samples": records,
        "limitations": [
            "One local host and fixture, warm filesystem cache; stage timers include their own instrumentation and are not an installed-app or network measurement."
        ],
    }
    output = ROOT / "docs/superpowers/evidence/ply-upload-stage-profile-2026-11-30.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "summary": summary,
                "slowest": max(records, key=lambda record: record["total_s"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
