"""Compare ASCII PLY import at configured vertex and triangle limits."""

from __future__ import annotations

import hashlib
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

from scan2cad_recovery import importers, rust_geometry


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "crates/scan2cad-geometry-core/target/ascii-ply-vertices/release/scan2cad_geometry_core.dll"
    )
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    library = rust_geometry._get_rust_lib()
    if library is None:
        raise RuntimeError("Native PLY validators unavailable")
    triangle = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None)
    vertex = getattr(library, "s2c_rust_validate_ascii_ply_vertices", None)
    if triangle is None or vertex is None:
        raise RuntimeError("Native PLY validators unavailable")
    triangle_calls: list[Any] = []
    vertex_calls: list[Any] = []

    def observe_triangle(*args: Any) -> Any:
        value = triangle(*args)
        triangle_calls.append(value)
        return value

    def observe_vertex(*args: Any) -> Any:
        value = vertex(*args)
        vertex_calls.append(value)
        return value

    setattr(library, "s2c_rust_validate_ascii_ply_triangles", observe_triangle)
    setattr(library, "s2c_rust_validate_ascii_ply_vertices", observe_vertex)
    samples: dict[str, list[dict[str, float]]] = {"python": [], "rust": []}
    reference: tuple[str, dict[str, Any], tuple[int | None, int | None]] | None = None
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-max-") as temp:
        path = Path(temp) / "maximum.ply"
        vertex_count, triangle_count = importers.MAX_POINTS, importers.MAX_TRIANGLES
        with path.open("wb") as stream:
            stream.write(
                (
                    f"ply\nformat ascii 1.0\nelement vertex {vertex_count}\nproperty float x\nproperty float y\nproperty float z\nelement face {triangle_count}\nproperty list uchar int vertex_indices\nend_header\n"
                ).encode()
            )
            vertices = (b"0.0 0.0 0.0\n", b"1.0 0.0 0.0\n", b"0.0 1.0 0.0\n")
            for offset in range(0, vertex_count, 10_000):
                stream.write(
                    b"".join(
                        vertices[index % 3]
                        for index in range(offset, min(offset + 10_000, vertex_count))
                    )
                )
            for offset in range(0, triangle_count, 10_000):
                stream.write(b"3 0 1 2\n" * min(10_000, triangle_count - offset))
        source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        source_size = path.stat().st_size
        for iteration in range(3):
            for mode in (
                ("python", "rust") if iteration % 2 == 0 else ("rust", "python")
            ):
                rust_geometry._get_rust_lib = (
                    (lambda: None) if mode == "python" else (lambda: library)
                )
                before_triangles, before_vertices = (
                    len(triangle_calls),
                    len(vertex_calls),
                )
                started_at = time.perf_counter()
                points, metadata = importers.read_ply_with_metadata(path)
                import_ms = (time.perf_counter() - started_at) * 1000
                before_metadata = len(triangle_calls)
                started_at = time.perf_counter()
                counts = importers._ply_intake_counts(path)
                metadata_ms = (time.perf_counter() - started_at) * 1000
                groups = (
                    triangle_calls[before_triangles:before_metadata],
                    vertex_calls[before_vertices:],
                    triangle_calls[before_metadata:],
                )
                if (mode == "python" and any(groups)) or (
                    mode == "rust"
                    and any(not group or not all(group) for group in groups)
                ):
                    raise RuntimeError("Native dispatch mismatch")
                result = (
                    hashlib.sha256(points.tobytes()).hexdigest(),
                    metadata,
                    counts,
                )
                if counts != (vertex_count, triangle_count) or (
                    reference is not None and result != reference
                ):
                    raise RuntimeError("Maximum-size import parity failed")
                reference = result
                samples[mode].append(
                    {"import_ms": import_ms, "metadata_ms": metadata_ms}
                )
    assert reference is not None
    print(
        json.dumps(
            {
                "source_sha256": source_hash,
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "source_bytes": source_size,
                "points": vertex_count,
                "triangles": triangle_count,
                "point_sha256": reference[0],
                "samples": samples,
                "median_ms": {
                    mode: {
                        stage: statistics.median(sample[stage] for sample in values)
                        for stage in ("import_ms", "metadata_ms")
                    }
                    for mode, values in samples.items()
                },
                "exact_parity": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
