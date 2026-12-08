from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from collections import Counter
from pathlib import Path

import cadquery as cq
import numpy as np
import trimesh

from scan2cad_recovery.general_reconstruction import (
    _brep_boundary_edge_count,
    _make_indexed_surface_shell,
)

ROOT = Path(__file__).resolve().parents[1]


def _legacy_count(shape: cq.Shape) -> int:
    counts = Counter(edge.hashCode() for face in shape.Faces() for edge in face.Edges())
    return sum(count == 1 for count in counts.values())


def _open_grid(subdivisions: int) -> tuple[trimesh.Trimesh, cq.Shape]:
    mesh = trimesh.creation.box(extents=(10, 10, 1))
    for _ in range(subdivisions):
        mesh = mesh.subdivide()
    mesh.update_faces(np.abs(mesh.face_normals[:, 2]) > 0.9)
    shape = cq.Shape(
        _make_indexed_surface_shell(
            np.asarray(mesh.vertices), np.asarray(mesh.faces), [], projected_vertices={}
        )[0]
    )
    return mesh, shape


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--subdivisions", type=int, nargs="+", default=[2, 3, 4])
    parser.add_argument("--repeats", type=int, default=9)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "brep-boundary-count-ocp-2026-11-30.json",
    )
    args = parser.parse_args()
    if args.repeats < 5 or any(level < 1 or level > 5 for level in args.subdivisions):
        parser.error("repeats must be >= 5 and subdivisions must be in [1, 5]")

    cases = []
    for level in args.subdivisions:
        mesh, shape = _open_grid(level)
        expected = _legacy_count(shape)
        actual = _brep_boundary_edge_count(shape)
        assert actual == expected
        old_times: list[float] = []
        native_times: list[float] = []
        for repeat in range(args.repeats):
            order = (_legacy_count, _brep_boundary_edge_count)
            if repeat % 2:
                order = order[::-1]
            for count_edges in order:
                started = time.perf_counter()
                result = count_edges(shape)
                elapsed = time.perf_counter() - started
                assert result == expected
                (old_times if count_edges is _legacy_count else native_times).append(
                    elapsed
                )
        old_median = statistics.median(old_times)
        native_median = statistics.median(native_times)
        cases.append(
            {
                "subdivisions": level,
                "face_count": len(shape.Faces()),
                "mesh_input_sha256": hashlib.sha256(
                    mesh.vertices.tobytes() + mesh.faces.tobytes()
                ).hexdigest(),
                "boundary_edge_count": expected,
                "legacy_seconds": old_times,
                "ocp_map_seconds": native_times,
                "legacy_median_seconds": old_median,
                "ocp_map_median_seconds": native_median,
                "speedup": old_median / native_median,
                "exact_parity": True,
            }
        )
    report = {
        "schema_version": 1,
        "benchmark": "CadQuery B-Rep open-boundary edge counting",
        "revision": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "cadquery": cq.__version__,
        "repeats": args.repeats,
        "parity": "exact boundary-edge counts against legacy face-edge Counter",
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
