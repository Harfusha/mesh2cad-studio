"""Measure local HTTP PLY uploads with vertex checks toggled, faces held constant."""

from __future__ import annotations

import hashlib
import json
import statistics
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.api import create_app
from scan2cad_recovery.routes import scans


def main():
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "crates/scan2cad-geometry-core/target/ascii-ply-vertices/release/scan2cad_geometry_core.dll"
    )
    payload = (root / "fixtures/real_scans/bunny.ply").read_bytes()
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    library = rust_geometry._get_rust_lib()
    native = getattr(library, "s2c_rust_validate_ascii_ply_vertices", None)
    face = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None)
    if native is None or face is None:
        raise RuntimeError("Native PLY validators unavailable")
    calls = []
    face_calls = []

    def observe(*args):
        value = native(*args)
        calls.append(value)
        return value

    def observe_faces(*args):
        value = face(*args)
        face_calls.append(value)
        return value

    library.s2c_rust_validate_ascii_ply_vertices = observe
    library.s2c_rust_validate_ascii_ply_triangles = observe_faces

    class WithoutVertices:
        def __getattr__(self, name):
            if name == "s2c_rust_validate_ascii_ply_vertices":
                raise AttributeError(name)
            return getattr(library, name)

    original_load = scans.load_scan
    point_hashes = []

    def observe_load(*args, **kwargs):
        points = original_load(*args, **kwargs)
        point_hashes.append(hashlib.sha256(points.tobytes()).hexdigest())
        return points

    scans.load_scan = observe_load
    samples = {"baseline": [], "rust": []}
    reference = None
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-vertex-http-") as temp:
        app = create_app(Path(temp) / "workspace", token="T" * 48)
        with TestClient(
            app,
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer " + "T" * 48},
        ) as client:
            for iteration in range(8):
                for mode in (
                    ("baseline", "rust") if iteration % 2 == 0 else ("rust", "baseline")
                ):
                    rust_geometry._get_rust_lib = (
                        (lambda: WithoutVertices())
                        if mode == "baseline"
                        else (lambda: library)
                    )
                    project = client.post(
                        "/api/v1/projects", json={"name": f"PLY {iteration} {mode}"}
                    )
                    project.raise_for_status()
                    before, before_faces = len(calls), len(face_calls)
                    start = time.perf_counter()
                    response = client.post(
                        f"/api/v1/projects/{project.json()['id']}/upload?expected_revision=0&filename=scan.ply",
                        content=payload,
                        headers={"Content-Type": "application/octet-stream"},
                    )
                    elapsed = (time.perf_counter() - start) * 1000
                    response.raise_for_status()
                    result = response.json()
                    evidence = (
                        point_hashes[-1],
                        result["sha256"],
                        result["point_count"],
                        result["intake_metadata"],
                    )
                    recent, recent_faces = calls[before:], face_calls[before_faces:]
                    if (
                        not recent_faces
                        or not all(recent_faces)
                        or (mode == "baseline" and recent)
                        or (mode == "rust" and (not recent or not all(recent)))
                    ):
                        raise RuntimeError("Native dispatch mismatch")
                    if reference is not None and evidence != reference:
                        raise RuntimeError("Upload result changed")
                    reference = evidence
                    if iteration:
                        samples[mode].append(elapsed)
    print(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(payload).hexdigest(),
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "point_sha256": reference[0],
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "parity": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
