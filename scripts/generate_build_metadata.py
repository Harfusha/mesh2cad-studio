"""Write the build identity record consumed by the Python package."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def generate(
    root: Path, output: Path, geometry_runtime: Path | None = None
) -> dict[str, object]:
    root = root.resolve()
    build_sha: str | None = None
    try:
        build_sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip().lower()
        if len(build_sha) != 40:
            build_sha = None
            source_dirty = True
        else:
            source_dirty = bool(
                subprocess.check_output(
                    ["git", "status", "--porcelain"], cwd=root, text=True
                ).strip()
            )
    except (OSError, subprocess.CalledProcessError):
        build_sha, source_dirty = None, True

    geometry = geometry_runtime or root / "scan2cad_recovery" / "scan2cad_geometry_core.dll"
    geometry_hash = hashlib.sha256(geometry.read_bytes()).hexdigest() if geometry.is_file() else None
    package = root / "scan2cad_recovery"
    records = [
        f"{path.relative_to(package).as_posix()}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        for path in sorted(package.rglob("*.py"))
    ]
    records.append(f"geometry_core_sha256:{geometry_hash or 'unavailable'}")
    adaptive_hash = hashlib.sha256("\n".join(records).encode("utf-8")).hexdigest()
    metadata: dict[str, object] = {
        "schema_version": 1,
        "build_sha": build_sha,
        "product_version": "1.0.0",
        "engine_version": "0.6.0",
        "source_dirty": source_dirty,
        "geometry_core_sha256": geometry_hash,
        "adaptive_pipeline_sha256": adaptive_hash,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(metadata, separators=(",", ":")), encoding="utf-8")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--geometry-runtime", type=Path)
    args = parser.parse_args()
    generate(args.root, args.output, args.geometry_runtime)
