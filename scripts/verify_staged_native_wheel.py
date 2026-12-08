"""Smoke-test a wheel with a candidate DLL without modifying the source checkout."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--worker-repeats", type=int, default=1)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.worker_repeats < 1:
        parser.error("--worker-repeats must be positive")
    root = Path(__file__).resolve().parents[1]
    dll = args.dll.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="scan2cad-wheel-smoke-") as temp:
        stage = Path(temp) / "source"
        stage.mkdir()
        shutil.copy2(root / "pyproject.toml", stage)
        shutil.copy2(root / "setup.py", stage)
        shutil.copytree(
            root / "scan2cad_recovery",
            stage / "scan2cad_recovery",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(
            root / "web",
            stage / "web",
            ignore=shutil.ignore_patterns("node_modules", "__pycache__"),
        )
        shutil.copy2(dll, stage / "scan2cad_recovery/scan2cad_geometry_core.dll")
        build_metadata_path = stage / "scan2cad-build-metadata.json"
        subprocess.run(
            [
                sys.executable,
                str(root / "scripts/generate_build_metadata.py"),
                "--root",
                str(root),
                "--output",
                str(build_metadata_path),
                "--geometry-runtime",
                str(stage / "scan2cad_recovery/scan2cad_geometry_core.dll"),
            ],
            cwd=root,
            check=True,
        )
        build_metadata = json.loads(build_metadata_path.read_text(encoding="utf-8"))
        subprocess.run(
            [
                "uv",
                "build",
                "--wheel",
                "--out-dir",
                str(stage / "dist"),
            ],
            cwd=stage,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        wheels = list((stage / "dist").glob("*.whl"))
        if len(wheels) != 1:
            raise RuntimeError(f"Expected one wheel, found {len(wheels)}")
        wheel = wheels[0]
        with zipfile.ZipFile(wheel) as archive:
            wheel_metadata = next(
                name for name in archive.namelist() if name.endswith(".dist-info/WHEEL")
            )
            metadata = archive.read(wheel_metadata).decode("utf-8")
            if "Root-Is-Purelib: false" not in metadata or not any(
                line.startswith("Tag: ") and line.endswith("-win_amd64")
                for line in metadata.splitlines()
            ):
                raise RuntimeError("Wheel must carry a Windows x64 platform tag")
            name = "scan2cad_recovery/scan2cad_geometry_core.dll"
            candidate_hash = hashlib.sha256(dll.read_bytes()).hexdigest()
            if hashlib.sha256(archive.read(name)).hexdigest() != candidate_hash:
                raise RuntimeError("Wheel contains a different DLL")
            record_name = next(
                name
                for name in archive.namelist()
                if name.endswith("/share/scan2cad/scan2cad-build-metadata.json")
            )
            if (
                json.loads(archive.read(record_name)) != build_metadata
                or build_metadata.get("geometry_core_sha256") != candidate_hash
            ):
                raise RuntimeError("Wheel build identity does not match candidate")
            extracted = Path(temp) / "extracted"
            archive.extractall(extracted)
        package = extracted / "scan2cad_recovery"
        records = [
            f"{path.relative_to(package).as_posix()}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
            for path in sorted(package.rglob("*.py"))
        ]
        records.append(f"geometry_core_sha256:{candidate_hash}")
        if hashlib.sha256(
            "\n".join(records).encode("utf-8")
        ).hexdigest() != build_metadata.get("adaptive_pipeline_sha256"):
            raise RuntimeError("Wheel source files do not match build identity")
        code = """
import json, struct, sys, tempfile
from pathlib import Path
import numpy as np
sys.path.insert(0, sys.argv[1])
from scan2cad_recovery import importers, rust_geometry
from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter
lib = rust_geometry._get_rust_lib()
if lib is None or not hasattr(lib, 's2c_rust_stl_areas') or not hasattr(lib, 's2c_rust_plane_scores_guarded'):
    raise RuntimeError('Packaged native export is unavailable')
calls = []
native = rust_geometry.binary_stl_areas_rust
def counted(*args):
    result = native(*args)
    calls.append(result)
    return result
rust_geometry.binary_stl_areas_rust = counted
with tempfile.TemporaryDirectory(prefix='stl-') as tmp:
    path = Path(tmp) / 'mesh.stl'
    face = struct.pack('<12fH', 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    path.write_bytes(b'binary'.ljust(80, b' ') + struct.pack('<I', 100000) + face * 100000)
    actual = importers._sample_binary_stl(path, with_face_indices=True)
    rust_geometry._get_rust_lib = lambda: None
    baseline = importers._sample_binary_stl(path, with_face_indices=True)
    if calls != [0, None] or not all(np.array_equal(a,b) for a,b in zip(actual, baseline)):
        raise RuntimeError('Packaged STL dispatch or parity failed')
rust_geometry._get_rust_lib = lambda: lib
original_score = rust_geometry.plane_scores_guarded_rust
plane_calls = []
def counted_plane(*args):
    result = original_score(*args)
    plane_calls.append(result is not None)
    return result
rust_geometry.plane_scores_guarded_rust = counted_plane
points = np.random.default_rng(42).normal(size=(10000, 3))
points[:, 2] *= 0.05
segmenter = GeometricPointSegmenter(distance_threshold_mm=0.05)
actual = segmenter.segment(points)
rust_geometry._get_rust_lib = lambda: None
baseline = segmenter.segment(points)
if not plane_calls or not all(plane_calls) or actual != baseline:
    raise RuntimeError('Packaged plane dispatch or parity failed')
rust_geometry._RUST_LIB = None
rust_geometry._get_rust_lib = lambda: lib
plane_calls.clear()
segmenter.segment(points)
if plane_calls:
    raise RuntimeError('Cold 10k plane dispatch should use NumPy')
large = np.random.default_rng(99).normal(size=(20000, 3))
large[:, 2] *= 0.05
cold_native = segmenter.segment(large)
if not plane_calls or not all(plane_calls):
    raise RuntimeError('Cold 20k plane dispatch was not used')
rust_geometry._get_rust_lib = lambda: None
cold_baseline = segmenter.segment(large)
if cold_native != cold_baseline:
    raise RuntimeError('Cold plane dispatch parity failed')
print(json.dumps({'module': rust_geometry.__file__, 'dll': str(rust_geometry._find_rust_library()), 'stl_export': True, 'stl_dispatch_and_parity': True, 'plane_dispatch_and_parity': True, 'cold_threshold_and_parity': True}))
"""
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        result = subprocess.run(
            [sys.executable, "-c", code, str(extracted)],
            cwd=temp,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        workspace = Path(temp) / "worker-workspace"
        workspace.mkdir()
        points = np.random.default_rng(42).normal(size=(60_000, 3)).astype("<f4")
        source = workspace / "scan.ply"
        source.write_bytes(
            b"ply\nformat binary_little_endian 1.0\nelement vertex 60000\n"
            b"property float x\nproperty float y\nproperty float z\nend_header\n"
            + points.tobytes()
        )
        worker_code = """
import builtins, json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from scan2cad_recovery import preview_worker, rust_geometry
calls = []
original = rust_geometry.neighbor_centroid_deltas_rust
def observed(*args):
    value = original(*args)
    calls.append(value is not None)
    return value
rust_geometry.neighbor_centroid_deltas_rust = observed
if sys.argv[2] == 'numpy':
    rust_geometry._get_rust_lib = lambda: None
workspace = Path(sys.argv[3])
phases = []
imports = []
original_preview = preview_worker.preview
def observed_preview(*args, **kwargs):
    original_import = builtins.__import__
    def observed_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name != 'viewer_preview' or level != 1:
            return original_import(name, globals, locals, fromlist, level)
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            return original_import(name, globals, locals, fromlist, level)
        finally:
            imports.append([(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000])
    builtins.__import__ = observed_import
    wall, cpu = time.perf_counter(), time.process_time()
    try:
        return original_preview(*args, **kwargs)
    finally:
        phases.append([(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000])
        builtins.__import__ = original_import
preview_worker.preview = observed_preview
started = time.perf_counter()
started_cpu = time.process_time()
status = preview_worker.main(['--source', str(workspace / 'scan.ply'), '--kind', 'ply', '--scale', '1', '--max-points', '2500', '--output', str(workspace / sys.argv[4]), '--workspace-root', str(workspace)])
print(json.dumps({'status': status, 'native_calls': calls, 'main_ms': (time.perf_counter() - started) * 1000, 'main_cpu_ms': (time.process_time() - started_cpu) * 1000, 'preview_ms': phases, 'viewer_import_ms': imports}))
"""
        worker_ms: dict[str, list[float]] = {"numpy": [], "rust": []}
        worker_main_ms: dict[str, list[float]] = {"numpy": [], "rust": []}
        worker_phase_ms: dict[str, list[dict[str, float]]] = {
            "numpy": [],
            "rust": [],
        }
        reference = None
        for iteration in range(args.worker_repeats):
            modes = ("numpy", "rust") if iteration % 2 == 0 else ("rust", "numpy")
            for mode in modes:
                output_name = f"{mode}-{iteration}.json"
                started = time.perf_counter()
                run = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        worker_code,
                        str(extracted),
                        mode,
                        str(workspace),
                        output_name,
                    ],
                    cwd=temp,
                    env=env,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                worker_ms[mode].append((time.perf_counter() - started) * 1000)
                observed = json.loads(run.stdout.splitlines()[-1])
                expected_calls = [] if mode == "numpy" else [True]
                if observed["status"] != 0 or observed["native_calls"] != expected_calls or len(observed["preview_ms"]) != 1 or len(observed["viewer_import_ms"]) != 1:
                    raise RuntimeError(
                        f"Preview worker native dispatch failed: {observed}"
                    )
                worker_main_ms[mode].append(observed["main_ms"])
                worker_phase_ms[mode].append({
                    "preview_wall": observed["preview_ms"][0][0],
                    "preview_cpu": observed["preview_ms"][0][1],
                    "main_cpu": observed["main_cpu_ms"],
                    "viewer_import_wall": observed["viewer_import_ms"][0][0],
                    "viewer_import_cpu": observed["viewer_import_ms"][0][1],
                })
                output = json.loads(
                    (workspace / output_name).read_text(encoding="utf-8")
                )
                if reference is not None and output != reference:
                    raise RuntimeError("Preview worker output parity failed")
                reference = output
        shutil.copy2(root / "fixtures/real_scans/bunny.ply", workspace / "bunny.ply")
        ascii_worker_code = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from scan2cad_recovery import importers, preview_worker, rust_geometry
lib = rust_geometry._get_rust_lib()
native = getattr(lib, 's2c_rust_validate_ascii_ply_triangles', None) if lib else None
vertex = getattr(lib, 's2c_rust_validate_ascii_ply_vertices', None) if lib else None
if native is None or vertex is None:
    raise RuntimeError('ASCII PLY validator export missing')
calls = []
vertex_calls = []
def observed(*args):
    value = native(*args)
    calls.append(value)
    return value
lib.s2c_rust_validate_ascii_ply_triangles = observed
def observed_vertex(*args):
    value = vertex(*args)
    vertex_calls.append(value)
    return value
lib.s2c_rust_validate_ascii_ply_vertices = observed_vertex
if sys.argv[2] == 'numpy':
    rust_geometry._get_rust_lib = lambda: None
workspace = Path(sys.argv[3])
status = preview_worker.main(['--source', str(workspace / 'bunny.ply'), '--kind', 'ply', '--scale', '1', '--max-points', '2500', '--output', str(workspace / ('ascii-' + sys.argv[2] + '.json')), '--workspace-root', str(workspace)])
before = len(calls)
counts = importers._ply_intake_counts(workspace / 'bunny.ply')
print(json.dumps({'status': status, 'native_calls': calls, 'vertex_calls': vertex_calls, 'metadata_calls': calls[before:], 'counts': counts}))
"""
        ascii_reference = None
        for mode in ("numpy", "rust"):
            run = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    ascii_worker_code,
                    str(extracted),
                    mode,
                    str(workspace),
                ],
                cwd=temp,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            observed = json.loads(run.stdout.splitlines()[-1])
            calls = observed["native_calls"]
            vertex_calls = observed["vertex_calls"]
            metadata_calls = observed["metadata_calls"]
            if (
                observed["status"] != 0
                or observed["counts"] != [35947, 69451]
                or (mode == "numpy" and (calls or vertex_calls or metadata_calls))
                or (
                    mode == "rust"
                    and (
                        not calls
                        or not all(calls)
                        or not vertex_calls
                        or not all(vertex_calls)
                        or not metadata_calls
                        or not all(metadata_calls)
                    )
                )
            ):
                raise RuntimeError(f"ASCII PLY worker dispatch failed: {observed}")
            output = json.loads(
                (workspace / f"ascii-{mode}.json").read_text(encoding="utf-8")
            )
            if ascii_reference is not None and output != ascii_reference:
                raise RuntimeError("ASCII PLY worker parity failed")
            ascii_reference = output
        test_env = os.environ.copy()
        test_env["SCAN2CAD_WHEEL_PATH"] = str(wheel)
        subprocess.run(
            [
                "uv",
                "run",
                "--offline",
                "--no-sync",
                "python",
                "-m",
                "pytest",
                "tests/test_standalone_distribution.py::test_wheel_contains_studio_assets_and_native_geometry",
                "-m",
                "distribution",
                "--no-testmon",
                "-q",
            ],
            cwd=root,
            env=test_env,
            check=True,
        )
        unsupported = subprocess.run(
            [
                sys.executable,
                "-c",
                "import platform, runpy, setuptools, sys; platform.machine=lambda: 'ARM64'; sys.argv=['setup.py', 'bdist_wheel']; runpy.run_path('setup.py', run_name='__main__')",
            ],
            cwd=stage,
            capture_output=True,
            text=True,
        )
        if (
            unsupported.returncode == 0
            or "requires Windows x64" not in unsupported.stderr
        ):
            raise RuntimeError("Unsupported build architecture was not rejected")
        exported = None
        if args.output_dir:
            destination = args.output_dir.resolve()
            destination.mkdir(parents=True, exist_ok=True)
            exported = destination / wheel.name
            with wheel.open("rb") as wheel_source, exported.open("xb") as target:
                shutil.copyfileobj(wheel_source, target)
        print(
            json.dumps(
                {
                    "wheel": wheel.name,
                    "dll_sha256": candidate_hash,
                    "runtime": json.loads(result.stdout),
                    "preview_worker_dispatch_and_parity": True,
                    "ascii_ply_worker_dispatch_and_parity": True,
                    "preview_worker_ms": worker_ms,
                    "preview_worker_main_ms": worker_main_ms,
                    "preview_worker_phase_ms": worker_phase_ms,
                    "preview_worker_median_ms": {
                        mode: statistics.median(samples)
                        for mode, samples in worker_ms.items()
                    },
                    "metadata": build_metadata,
                    "exported_wheel": str(exported) if exported else None,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
