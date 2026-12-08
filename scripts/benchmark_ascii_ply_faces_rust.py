"""Screen a bounded Rust triangle-row validator in complete ASCII PLY import."""

from __future__ import annotations

import ctypes
import hashlib
import inspect
import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, TypeAlias, cast

import numpy as np

from scan2cad_recovery import importers

Parser: TypeAlias = Callable[[Path], tuple[np.ndarray, dict[str, Any]]]
Outcome: TypeAlias = (
    tuple[Literal["ok"], np.ndarray, dict[str, Any]]
    | tuple[Literal["error"], str, str]
)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "crates/scan2cad-geometry-core/target/ascii_ply_faces_candidate.dll"
    library = ctypes.CDLL(str(dll))
    native_abi = library.s2c_ascii_ply_faces_candidate
    native_abi.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_uint64,
    ]
    native_abi.restype = ctypes.c_int
    accepted: list[int] = []

    def native(payload: bytes, payload_length: int, row_count: int, index_limit: int) -> int:
        value = int(native_abi(payload, payload_length, row_count, index_limit))
        accepted.append(value)
        return value

    baseline: Parser = importers.read_ply_with_metadata
    code = inspect.getsource(baseline)
    branch_start = code.index(
        '            if (\n                not binary\n                and element.get("name") == "face"'
    )
    end = code.index(
        '            if (\n                binary\n                and element["name"] == "face"',
        branch_start,
    )
    branch = """            if (not binary and element.get("name") == "face" and len(props) == 1
                and props[0][0] == "list" and props[0][-1] in ("vertex_indices", "vertex_index")):
                start = fh.tell()
                index_limit = min(vertex["count"] - 1, np.iinfo(np.dtype(TYPE_MAP[props[0][2]])).max)
                remaining = element["count"]
                valid = True
                while remaining:
                    count = min(remaining, 4096)
                    lines = []
                    for _ in range(count):
                        line = fh.readline(2049)
                        if not line or len(line) > 2048:
                            valid = False
                            break
                        lines.append(line)
                    if not valid:
                        break
                    payload = b"".join(lines)
                    if not native(payload, len(payload), count, int(index_limit)):
                        valid = False
                        break
                    remaining -= count
                if valid:
                    continue
                fh.seek(start)
"""
    namespace = dict(vars(importers), native=native)
    exec(
        compile(code[:branch_start] + branch + code[end:], importers.__file__, "exec"),
        namespace,
    )
    candidate = cast(Parser, namespace["read_ply_with_metadata"])

    def outcome(function: Parser, path: Path) -> Outcome:
        try:
            points, metadata = function(path)
            return ("ok", points, metadata)
        except Exception as exc:
            return ("error", type(exc).__name__, str(exc))

    def equivalent(left: Outcome, right: Outcome) -> bool:
        if left[0] == "ok" and right[0] == "ok":
            return np.array_equal(left[1], right[1]) and left[2] == right[2]
        if left[0] != "ok" and right[0] != "ok":
            return left == right
        return False

    header = (
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 1\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
    )
    rows = (
        b"3 0 1 2\n",
        b"3\t0 1 2\r\n",
        b"3 0 1 2",
        b"03 0 1 2\n",
        b"3 0 -1 2\n",
        b"3 0 1 3\n",
        b"4 0 1 2 2\n",
        b"3 0 1 2 extra\n",
        b"3 0 1 2\n\n",
        b"3 0 1 2\xff\n",
        b"3 " + b"0" * 2050 + b" 1 2\n",
        b"",
    )
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-rust-") as temp:
        path = Path(temp) / "case.ply"
        for row in rows:
            path.write_bytes(header + row)
            if not equivalent(outcome(baseline, path), outcome(candidate, path)):
                raise RuntimeError(f"Parser parity failed for {row[:80]!r}")
    source = root / "fixtures/real_scans/bunny.ply"
    reference = outcome(baseline, source)
    if reference[0] != "ok":
        raise RuntimeError("Fixture baseline failed")
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    previous_calls = len(accepted)
    for iteration in range(7):
        modes = (("baseline", baseline), ("candidate", candidate))
        for mode, function in modes if iteration % 2 == 0 else modes[::-1]:
            started_at = time.perf_counter()
            result = outcome(function, source)
            samples[mode].append((time.perf_counter() - started_at) * 1000)
            if not equivalent(reference, result):
                raise RuntimeError("Fixture parser parity failed")
    if not accepted[previous_calls:] or not all(accepted[previous_calls:]):
        raise RuntimeError("Native candidate did not accept all fixture chunks")
    print(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "mutation_cases": len(rows),
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_parity": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
