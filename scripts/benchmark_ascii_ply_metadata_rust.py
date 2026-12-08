"""Screen bounded Rust triangle checks for ASCII PLY metadata counts."""

from __future__ import annotations

import hashlib
import inspect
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
    native_abi = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None)
    if native_abi is None:
        raise RuntimeError("Native validator unavailable")
    calls: list[Any] = []

    def native(*args: Any) -> Any:
        value = native_abi(*args)
        calls.append(value)
        return value

    code = inspect.getsource(importers._ply_intake_counts)
    fast_marker = 'if len(face_element["properties"]) == 1 and face_element["count"] >= 10_000:'
    assert code.count(fast_marker) == 1
    code = code.replace(fast_marker, "if False and " + fast_marker[3:], 1)
    baseline_namespace = dict(vars(importers))
    exec(compile(code, importers.__file__, "exec"), baseline_namespace)
    baseline = baseline_namespace["_ply_intake_counts"]
    marker = (
        '            triangles = 0\n            for _ in range(face_element["count"]):'
    )
    assert code.count(marker) == 1
    branch = """            if len(face_element["properties"]) == 1 and face_element["count"] >= 10_000:
                start = source.tell()
                remaining = face_element["count"]
                valid = True
                while remaining:
                    count = min(remaining, 4096)
                    lines = []
                    for _ in range(count):
                        line = source.readline(2049)
                        if not line or len(line) > 2048:
                            valid = False
                            break
                        lines.append(line)
                    if not valid:
                        break
                    payload = b"".join(lines)
                    if native_intake(payload, len(payload), count, 2**64 - 1) != 1:
                        valid = False
                        break
                    remaining -= count
                if valid:
                    return vertex_count, face_element["count"]
                source.seek(start)
"""
    namespace = dict(vars(importers), native_intake=native)
    exec(
        compile(code.replace(marker, branch + marker), importers.__file__, "exec"),
        namespace,
    )
    candidate = namespace["_ply_intake_counts"]
    header = (
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 10000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
    )
    variants = [
        b"3 0 1 2\n",
        b"3 0 1 3\n",
        b"03 0 1 2\n",
        b"3 -1 foo 9999999999\n",
        b"4 0 1 2 0\n",
        b"3 0 1\n",
        b"3 0 1 \xff\n",
        b"3 " + b"0" * 2050 + b" 1 2\n",
    ]
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-metadata-") as temp:
        path = Path(temp) / "case.ply"
        for variant in variants:
            rows = [b"3 0 1 2\n"] * 10_000
            rows[4096] = variant
            path.write_bytes(header + b"".join(rows))
            expected, actual = baseline(path), candidate(path)
            if expected != actual:
                raise RuntimeError(
                    f"Metadata parity failed for {variant[:40]!r}: {expected} != {actual}"
                )
    path = root / "fixtures/real_scans/bunny.ply"
    expected = baseline(path)
    samples: dict[str, list[float]] = {"baseline": [], "rust": []}
    before = len(calls)
    for iteration in range(7):
        for mode, function in (
            (("baseline", baseline), ("rust", candidate))
            if iteration % 2 == 0
            else (("rust", candidate), ("baseline", baseline))
        ):
            start = time.perf_counter()
            actual = function(path)
            samples[mode].append((time.perf_counter() - start) * 1000)
            if actual != expected:
                raise RuntimeError("Fixture metadata parity failed")
    if not calls[before:] or not all(calls[before:]):
        raise RuntimeError("Native candidate did not accept the fixture")
    print(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "counts": expected,
                "mutation_cases": len(variants),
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
