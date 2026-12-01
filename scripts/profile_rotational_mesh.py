"""Profile a complete four-sector synthetic rotational mesh review."""

from __future__ import annotations

import cProfile
import hashlib
import json
import pstats
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.scan_cleaning import propose_rotational_mesh


def main() -> None:
    vertices = []
    faces = []
    for z in np.arange(1000) * 0.1:
        base = np.array([[2.0, 0.3, z], [2.1, 0.4, z], [2.0, 0.4, z + 0.02]])
        for sector in range(4):
            angle = sector * np.pi / 2
            rotation = np.array([[np.cos(angle), -np.sin(angle), 0],
                                 [np.sin(angle), np.cos(angle), 0], [0, 0, 1]])
            faces.append([len(vertices), len(vertices) + 1, len(vertices) + 2])
            vertices.extend(base @ rotation.T)
    vertices = np.asarray(vertices)
    faces = np.asarray(faces, dtype=np.int64)
    kwargs = {"axis_origin": [0, 0, 0], "axis_direction": [0, 0, 1], "tolerance": 0.001}
    profile = cProfile.Profile()
    start = time.perf_counter()
    profile.enable()
    result = propose_rotational_mesh(vertices, faces, **kwargs)
    profile.disable()
    elapsed = time.perf_counter() - start
    rows = sorted(pstats.Stats(profile).stats.items(), key=lambda row: row[1][3], reverse=True)
    payload = {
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
