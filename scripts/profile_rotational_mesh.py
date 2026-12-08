"""Profile a complete four-sector synthetic rotational mesh review."""

from __future__ import annotations

import cProfile
import hashlib
import json
import pstats
import time
from pathlib import Path
from typing import Any, cast

import numpy as np

from scan2cad_recovery.scan_cleaning import propose_rotational_mesh


def main() -> None:
    vertex_rows: list[list[float]] = []
    face_rows: list[list[int]] = []
    for z in np.arange(1000) * 0.1:
        base = np.array([[2.0, 0.3, z], [2.1, 0.4, z], [2.0, 0.4, z + 0.02]])
        for sector in range(4):
            angle = sector * np.pi / 2
            rotation = np.array([[np.cos(angle), -np.sin(angle), 0],
                                 [np.sin(angle), np.cos(angle), 0], [0, 0, 1]])
            face_rows.append(
                [len(vertex_rows), len(vertex_rows) + 1, len(vertex_rows) + 2]
            )
            vertex_rows.extend((base @ rotation.T).tolist())
    vertices = np.asarray(vertex_rows)
    faces = np.asarray(face_rows, dtype=np.int64)
    profile = cProfile.Profile()
    start = time.perf_counter()
    profile.enable()
    result = propose_rotational_mesh(
        vertices,
        faces,
        axis_origin=[0, 0, 0],
        axis_direction=[0, 0, 1],
        tolerance=0.001,
    )
    profile.disable()
    elapsed = time.perf_counter() - start
    stats: dict[
        tuple[str, int, str],
        tuple[int, int, float, float, dict[tuple[str, int, str], Any]],
    ] = cast(dict[Any, Any], getattr(pstats.Stats(profile), "stats"))
    rows = sorted(stats.items(), key=lambda row: row[1][3], reverse=True)
    payload: dict[str, Any] = {
        "faces": len(faces), "profiled_wall_ms": elapsed * 1000,
        "status": result.get("status"),
        "result_sha256": hashlib.sha256(
            json.dumps(result, sort_keys=True, default=lambda value: value.tolist()).encode()
        ).hexdigest(),
        "source_sha256": hashlib.sha256(Path("scan2cad_recovery/scan_cleaning.py").read_bytes()).hexdigest(),
        "note": "One synthetic profiled call; timings include instrumentation.",
        "top_cumulative": [{"file": key[0], "line": key[1], "function": key[2], "calls": value[1],
                            "total_seconds": value[2], "cumulative_seconds": value[3]}
                           for key, value in rows[:20]],
    }
    Path("docs/superpowers/evidence/rotational-mesh-profile-2026-12-01.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    print(json.dumps({key: payload[key] for key in ("faces", "profiled_wall_ms", "status")}))
    for row in payload["top_cumulative"][:10]:
        print(f"{row['function']}: {row['calls']} calls, {row['cumulative_seconds']:.3f}s cumulative")


if __name__ == "__main__":
    main()
