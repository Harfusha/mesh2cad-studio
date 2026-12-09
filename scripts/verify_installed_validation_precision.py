"""Run focused validation regressions against an isolated installed wheel."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from scripts.wheel_package_members import wheel_package_member
else:
    from wheel_package_members import wheel_package_member


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    dll = (
        args.dll.resolve(strict=True)
        if args.dll
        else root
        / "dist/codex-validation-precision-native-20261201/release/scan2cad_geometry_core.dll"
    )
    evidence = (
        args.evidence.resolve()
        if args.evidence
        else root
        / "docs/superpowers/evidence/validation-precision-installed-wheel-2026-12-01.json"
    )
    sources = (
        "scan2cad_recovery/adaptive/validation.py",
        "scan2cad_recovery/adaptive/evidence_map.py",
        "scan2cad_recovery/scan_cleaning.py",
        "scan2cad_recovery/triangle_distance.py",
        "scan2cad_recovery/rust_geometry.py",
        "scan2cad_recovery/adaptive/contracts.py",
    )
    tests = (
        "test_validation_threshold_precision.py",
        "test_validation_surface_distance_precision.py",
        "test_closest_surface_precision.py",
        "test_qef_topology_validation.py",
        "test_adaptive_validation_snapshot_hash.py",
        "test_evidence_map_rust_accumulation.py",
    )
    with zipfile.ZipFile(wheel) as archive:
        for path in sources:
            assert archive.read(wheel_package_member(archive, path)) == (root / path).read_bytes(), path
        assert (
            archive.read(wheel_package_member(archive, "scan2cad_recovery/scan2cad_geometry_core.dll"))
            == dll.read_bytes()
        )
    conftest = r"""
import json, os
from pathlib import Path
from scan2cad_recovery import rust_geometry, scan_cleaning, triangle_distance
from scan2cad_recovery.adaptive import validation
env = Path(os.environ['S2C_TEST_ENV']).resolve()
for module in (rust_geometry, scan_cleaning, triangle_distance, validation):
    assert Path(module.__file__).resolve().is_relative_to(env)
assert rust_geometry._find_rust_library().resolve().is_relative_to(env)
assert hasattr(rust_geometry._get_rust_lib(), 's2c_rust_point_triangle_distances')
original = rust_geometry.point_triangle_distances_rust
calls = {'success': 0, 'fallback': 0}
def observe(*args, **kwargs):
    result = original(*args, **kwargs)
    calls['fallback' if result is None else 'success'] += 1
    return result
rust_geometry.point_triangle_distances_rust = observe
def pytest_sessionfinish(session, exitstatus):
    Path(os.environ['S2C_TEST_RECEIPT']).write_text(json.dumps({'native_calls':calls, 'pytest_status':int(exitstatus)}), encoding='utf-8')
"""
    with tempfile.TemporaryDirectory(prefix="scan2cad-installed-validation-") as temp:
        workspace = Path(temp)
        env = workspace / "venv"
        project_python = subprocess.run(
            [
                "uv",
                "run",
                "--offline",
                "--no-sync",
                "python",
                "-c",
                "import sys; print(sys.executable)",
            ],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        subprocess.run(
            [project_python, "-m", "venv", "--without-pip", str(env)], check=True
        )
        python = env / "Scripts/python.exe"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--no-cache",
                "--no-deps",
                "--python",
                str(python),
                str(wheel),
            ],
            check=True,
        )
        dependencies = subprocess.run(
            [
                project_python,
                "-c",
                "import sysconfig; print(sysconfig.get_paths()['purelib'])",
            ],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        (env / "Lib/site-packages/codex-dependencies.pth").write_text(
            f"import sys; sys.path.append({ascii(dependencies)})\n", encoding="ascii"
        )
        test_dir = workspace / "tests"
        test_dir.mkdir()
        for name in tests:
            shutil.copyfile(root / "tests" / name, test_dir / name)
        (test_dir / "conftest.py").write_text(conftest, encoding="utf-8")
        fixture_dir = workspace / "fixtures/real_scans"
        fixture_dir.mkdir(parents=True)
        shutil.copyfile(
            root / "fixtures/real_scans/fandisk.ply", fixture_dir / "fandisk.ply"
        )
        (workspace / "pytest.ini").write_text(
            "[pytest]\nmarkers =\n    unit: unit tests\n    integration: integration tests\n",
            encoding="utf-8",
        )
        receipt_path = workspace / "receipt.json"
        child_env = {
            **os.environ,
            "CUDA_VISIBLE_DEVICES": "-1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "S2C_TEST_ENV": str(env),
            "S2C_TEST_RECEIPT": str(receipt_path),
        }
        child_env.pop("PYTHONPATH", None)
        run = subprocess.run(
            [
                str(python),
                "-m",
                "pytest",
                "tests",
                "-m",
                "unit or integration",
                "--strict-markers",
                "-q",
            ],
            cwd=workspace,
            env=child_env,
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode:
            raise RuntimeError(
                f"installed validation tests failed ({run.returncode}):\n{run.stdout[-5000:]}\n{run.stderr[-2000:]}"
            )
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        assert receipt["pytest_status"] == 0 and receipt["native_calls"]["success"] > 0
        summary = [
            line.strip() for line in run.stdout.splitlines() if " passed" in line
        ]
        assert summary
    report = {
        "wheel_sha256": sha(wheel),
        "dll_sha256": sha(dll),
        "source_sha256": {p: sha(root / p) for p in sources},
        "test_sha256": {p: sha(root / "tests" / p) for p in tests},
        "fixture_sha256": sha(root / "fixtures/real_scans/fandisk.ply"),
        "pytest_summary": summary[-1],
        "installed_native_calls": receipt["native_calls"],
        "limits": "Offline isolated no-deps venv borrowing development dependencies; focused tests and fixture, not normal installation, physical accuracy, GPU or VR.",
    }
    with evidence.open("x", encoding="utf-8") as output:
        output.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
