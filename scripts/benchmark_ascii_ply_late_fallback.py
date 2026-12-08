"""Screen avoiding a redundant fast-path scan after Rust rejects PLY faces."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias

from numpy.typing import NDArray

from scan2cad_recovery import importers, rust_geometry

Outcome: TypeAlias = (
    tuple[str, str] | tuple[str, str, dict[str, Any]]
)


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
        raise RuntimeError("Native PLY validator unavailable")
    native = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None)
    if native is None:
        raise RuntimeError("Native PLY validator unavailable")
    calls: list[int] = []

    def observe(*args: Any) -> int:
        value = int(native(*args))
        calls.append(value)
        return value

    setattr(library, "s2c_rust_validate_ascii_ply_triangles", observe)
    rust_geometry._get_rust_lib = lambda: library
    candidate = importers.read_ply_with_metadata
    code = inspect.getsource(candidate)
    old = '                valid = not native_rejected\n                for _ in range(element["count"] if valid else 0):'
    new = '                valid = True\n                for _ in range(element["count"]):'
    if code.count(old) != 1:
        raise RuntimeError("Face fallback source changed")
    namespace = dict(vars(importers))
    exec(compile(code.replace(old, new), importers.__file__, "exec"), namespace)
    baseline = namespace["read_ply_with_metadata"]

    def outcome(
        function: Callable[[Path], tuple[NDArray[Any], dict[str, Any]]], path: Path
    ) -> Outcome:
        try:
            points, metadata = function(path)
            return ("ok", hashlib.sha256(points.tobytes()).hexdigest(), metadata)
        except Exception as exc:
            return (type(exc).__name__, str(exc))

    header = (
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 100000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
    )
    cases: dict[str, bytes] = {
        "invalid_token": b"3 0 1 x\n",
        "invalid_index": b"3 0 1 3\n",
        "noncanonical_valid": b"03 0 1 2\n",
    }
    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-late-") as temp:
        path = Path(temp) / "late.ply"
        for name, last in cases.items():
            path.write_bytes(header + b"3 0 1 2\n" * 99_999 + last)
            reference: Outcome | None = None
            samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
            for iteration in range(3):
                for mode, function in (
                    (("baseline", baseline), ("candidate", candidate))
                    if iteration % 2 == 0
                    else (("candidate", candidate), ("baseline", baseline))
                ):
                    before = len(calls)
                    start = time.perf_counter()
                    result = outcome(function, path)
                    samples[mode].append((time.perf_counter() - start) * 1000)
                    recent = calls[before:]
                    if not recent or recent[0] != 1 or 0 not in recent:
                        raise RuntimeError("Native rejection was not exercised")
                    if reference is not None and result != reference:
                        raise RuntimeError(f"Parser output changed for {name}")
                    reference = result
            report[name] = {
                "outcome": reference,
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_parity": True,
            }
    print(
        json.dumps(
            {
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "faces": 100000,
                "cases": report,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
