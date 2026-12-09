"""Measure Studio's upload, concurrent health response and first preview for large synthetic PLY files."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from pathlib import Path
from threading import Event
from typing import Any, cast
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery.importers import MAX_POINTS
from scan2cad_recovery.routes import scans
from scripts.benchmark_performance import get_rss_bytes


def build_payload(count: int) -> bytes:
    vertices = np.zeros((count, 6), dtype="<f4")
    vertices[:, :3] = np.random.default_rng(42).uniform(
        (-250, -150, -5), (250, 150, 5), size=(count, 3)
    )
    vertices[:, 5] = 1
    header = (
        f"ply\nformat binary_little_endian 1.0\nelement vertex {count}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property float nx\nproperty float ny\nproperty float nz\nend_header\n"
    )
    return header.encode("ascii") + vertices.tobytes()


def _create_benchmark_app(data_dir: Path, token: str, web_root: Path) -> Any:
    web_dist = web_root / "dist"
    web_dist.mkdir(parents=True, exist_ok=True)
    (web_root / "index.html").write_text("", encoding="utf-8")
    (web_dist / "app.js").write_text("", encoding="utf-8")
    with patch("scan2cad_recovery.api.resolve_studio_web_root", return_value=web_root):
        return create_app(data_dir, token)


def measure(
    client: TestClient, pool: ThreadPoolExecutor, count: int, runs: int
) -> dict[str, Any]:
    payload = build_payload(count)
    source_sha = hashlib.sha256(payload).hexdigest()
    measure_started = Event()
    validate = cast(Callable[..., None], getattr(scans, "validate_scan_signature"))

    def observe_validation(*args: Any, **kwargs: Any) -> None:
        measure_started.set()
        return validate(*args, **kwargs)

    samples = []
    reference_preview = None
    with patch.object(scans, "validate_scan_signature", observe_validation):
        for index in range(runs + 1):
            project = client.post("/api/v1/projects", json={"name": f"{count} points / {index}"})
            project.raise_for_status()
            route = f"/api/v1/projects/{project.json()['id']}"
            measure_started.clear()

            def upload() -> tuple[dict[str, Any], float]:
                start = time.perf_counter()
                response = client.post(
                    f"{route}/upload?expected_revision=0&filename=source.ply",
                    content=payload,
                    headers={"Content-Type": "application/octet-stream"},
                )
                response.raise_for_status()
                return response.json(), (time.perf_counter() - start) * 1000

            future = pool.submit(upload)
            if not measure_started.wait(timeout=10):
                raise RuntimeError("Scan upload did not reach validation")
            start = time.perf_counter()
            client.get("/health").raise_for_status()
            health_ms = (time.perf_counter() - start) * 1000
            uploaded, upload_ms = future.result(timeout=90)
            assert uploaded["sha256"] == source_sha and uploaded["point_count"] == count

            start = time.perf_counter()
            response = client.get(f"{route}/assets/{uploaded['asset_id']}/preview?max_points=3500")
            preview_ms = (time.perf_counter() - start) * 1000
            response.raise_for_status()
            preview = response.json()
            assert preview["source_sha256"] == source_sha and preview["status"] == "PREVIEW_ONLY"
            points = preview["display_points"]
            assert 0 < len(points) == preview["display_point_count"] <= 3500
            preview_sha = hashlib.sha256(json.dumps(points, separators=(",", ":")).encode()).hexdigest()
            if reference_preview is not None:
                assert preview_sha == reference_preview, "Preview changed between runs"
            reference_preview = preview_sha
            if index:
                samples.append({"upload_ms": upload_ms, "health_ms": health_ms, "preview_ms": preview_ms})

    return {
        "points": count,
        "source_bytes": len(payload),
        "source_sha256": source_sha,
        "preview_points_sha256": reference_preview,
        "samples_ms": samples,
        "median_ms": {key: statistics.median(sample[key] for sample in samples) for key in samples[0]},
        "p95_ms": {key: float(np.percentile([sample[key] for sample in samples], 95)) for key in samples[0]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--points", nargs="+", type=int, default=[100_000, MAX_POINTS])
    parser.add_argument("--runs", type=int, default=5, help="Measured runs per size after one warm-up")
    args = parser.parse_args()
    if args.runs < 3 or any(not 3 <= count <= MAX_POINTS for count in args.points):
        parser.error(f"Require at least three runs and point counts between 3 and {MAX_POINTS}")

    token = "large-scan-benchmark-" + "x" * 32
    with tempfile.TemporaryDirectory(prefix="scan2cad-large-http-") as temp, ThreadPoolExecutor(max_workers=1) as pool:
        app = _create_benchmark_app(Path(temp) / "workspace", token, Path(temp) / "web")
        with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {token}"}) as client:
            results = [measure(client, pool, count, args.runs) for count in args.points]

    tracked_sources = ("routes/scans.py", "importers.py", "api.py", "preview_worker.py", "viewer_preview.py")
    source_root = Path(scans.__file__).resolve().parents[1]
    print(json.dumps({
        "scope": "Synthetic binary PLY via ASGI TestClient, with the production preview subprocess",
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "parent_peak_rss_bytes": get_rss_bytes(),
        "source_files_sha256": {name: hashlib.sha256((source_root / name).read_bytes()).hexdigest()
                                for name in tracked_sources},
        "results": results,
    }, indent=2))


if __name__ == "__main__":
    main()
