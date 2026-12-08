"""Reproduce the rejected same-read binary PLY face-capture experiment."""

from __future__ import annotations

import inspect
import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias, cast

import numpy as np
import trimesh

from scan2cad_recovery import importers, preview_worker
from scan2cad_recovery.importers import load_ply_for_preview

PreviewLoader: TypeAlias = Callable[[Path], tuple[np.ndarray, np.ndarray | None]]
PlyReader: TypeAlias = Callable[[Path], tuple[np.ndarray, dict[str, Any]]]


def main() -> None:
    code = inspect.getsource(importers.read_ply_with_metadata)
    code = code.replace("_capture_preview_faces and not binary and len(elements)",
                        "_capture_preview_faces and len(elements)")
    before = '''                start = fh.tell()
                remaining = element["count"]
                valid = True
                while remaining:
                    count = min(remaining, 65536)'''
    after = '''                start = fh.tell()
                remaining = element["count"]
                valid = True
                captured = np.empty((remaining, 3), dtype=np.int64) if capture_layout else None
                while remaining:
                    count = min(remaining, 65536)'''
    end_before = '''                    remaining -= count
                if valid:
                    continue
                fh.seek(start)
            if element["name"] == "vertex" and binary:'''
    end_after = '''                    if captured is not None:
                        start_row = element["count"] - remaining
                        captured[start_row:start_row + count] = faces["indices"]
                    remaining -= count
                if valid:
                    preview_faces = captured
                    continue
                fh.seek(start)
            if element["name"] == "vertex" and binary:'''
    if code.count(before) != 1 or code.count(end_before) != 1:
        raise RuntimeError("Unexpected PLY source")
    namespace = dict(vars(importers))
    exec(compile(code.replace(before, after).replace(end_before, end_after), importers.__file__, "exec"), namespace)
    experimental = cast(PlyReader, namespace["read_ply_with_metadata"])
    old_reader = importers.read_ply_with_metadata
    old_loader: PreviewLoader = load_ply_for_preview
    captures: list[int | None] = []

    def candidate(path: Path) -> tuple[np.ndarray, np.ndarray | None]:
        points, faces = old_loader(path)
        captures.append(None if faces is None else len(faces))
        return points, faces

    def baseline(path: Path) -> tuple[np.ndarray, None]:
        return importers.load_scan(path, "ply"), None

    with tempfile.TemporaryDirectory() as temp:
        mesh = cast(trimesh.Trimesh, trimesh.load("fixtures/real_scans/bunny.ply", file_type="ply", process=True))
        path = Path(temp) / "binary.ply"
        path.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))
        samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
        try:
            setattr(importers, "read_ply_with_metadata", experimental)
            setattr(preview_worker, "load_ply_for_preview", baseline)
            expected = preview_worker.preview(path, "ply", 1.0, 120, max_mesh_faces=150_000)
            for iteration in range(13):
                variants = (("baseline", baseline), ("candidate", candidate))
                for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
                    setattr(preview_worker, "load_ply_for_preview", function)
                    start = time.perf_counter()
                    result = preview_worker.preview(path, "ply", 1.0, 120, max_mesh_faces=150_000)
                    samples[name].append((time.perf_counter() - start) * 1000)
                    assert result == expected
        finally:
            setattr(importers, "read_ply_with_metadata", old_reader)
            setattr(preview_worker, "load_ply_for_preview", old_loader)
    assert captures == [69_451] * 13
    print(json.dumps({
        "encoding": "binary_little_endian", "exact_parity": True,
        "captured_faces": captures, "samples_ms": samples,
        "median_ms": {name: statistics.median(values) for name, values in samples.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
