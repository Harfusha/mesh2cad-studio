"""Screen Rust syntax checks while retaining NumPy ASCII float conversion."""

from __future__ import annotations

import ctypes
import hashlib
import inspect
import json
import random
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, TypeAlias, cast

import numpy as np

from scan2cad_recovery import importers, rust_geometry

Outcome: TypeAlias = (
    tuple[Literal["ok"], np.ndarray, dict[str, Any]]
    | tuple[Literal["error"], str, str]
)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "crates/scan2cad-geometry-core/target/ascii_ply_vertices_candidate.dll"
    native_handle = ctypes.CDLL(str(dll)).s2c_ascii_ply_vertices_candidate
    native_handle.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
    ]
    native_handle.restype = ctypes.c_int
    native_abi = cast(Callable[..., int], native_handle)
    rng = random.Random(20261201)
    alphabet = b"0123456789.+-eE nan_\xff"
    for _ in range(10_000):
        token = bytes(rng.choice(alphabet) for _ in range(rng.randrange(24)))
        fields = token.split()
        expected_token = len(fields) == 1 and bool(
            importers._ASCII_FLOAT.fullmatch(fields[0])
        )
        assert bool(native_abi(token, len(token), 1, 1)) == expected_token, token
    rust_geometry._find_rust_library = lambda: (
        root
        / "crates/scan2cad-geometry-core/target/ascii-ply/release/scan2cad_geometry_core.dll"
    )
    rust_geometry._RUST_LIB = None
    if rust_geometry._get_rust_lib() is None:
        raise RuntimeError("Rust triangle validator unavailable")
    accepted: list[int] = []

    def native(*args: Any) -> int:
        result = native_abi(*args)
        accepted.append(result)
        return result

    baseline = importers.read_ply_with_metadata
    code = inspect.getsource(baseline)
    branch_start = code.index('                while processed < element["count"]:')
    branch_end = code.index("                if valid:\n                    continue", branch_start)
    branch = """                while processed < element["count"]:
                    count = min(4096, element["count"] - processed)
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
                    if _screen_native_vertices(payload, len(payload), count, len(props)) != 1:
                        valid = False
                        break
                    with np.errstate(over="ignore", invalid="ignore"):
                        values = np.fromstring(b" ".join(lines), dtype=np.float32, sep=" ")
                    if values.size != count * len(props) or not np.isfinite(values).all():
                        valid = False
                        break
                    points[processed:processed + count] = values.reshape(count, len(props))[:, indices]
                    processed += count
"""
    namespace: dict[str, Any] = dict(vars(importers), _screen_native_vertices=native)
    exec(
        compile(
            code[:branch_start] + branch + code[branch_end:],
            importers.__file__,
            "exec",
        ),
        namespace,
    )
    ReadResult: TypeAlias = tuple[np.ndarray, dict[str, Any]]
    Reader: TypeAlias = Callable[[Path], ReadResult]
    candidate = cast(Reader, namespace["read_ply_with_metadata"])

    def outcome(function: Reader, path: Path) -> Outcome:
        try:
            points, metadata = function(path)
            return ("ok", points, metadata)
        except Exception as exc:
            return ("error", type(exc).__name__, str(exc))

    def equivalent(left: Outcome, right: Outcome) -> bool:
        if left[0] != right[0]:
            return False
        if left[0] == "ok" and right[0] == "ok":
            return np.array_equal(left[1].view(np.uint64), right[1].view(np.uint64)) and left[2] == right[2]
        if left[0] == "error" and right[0] == "error":
            return left[1:] == right[1:]
        return False

    header = b"ply\nformat ascii 1.0\nelement vertex 4097\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
    mutations = (
        b"nan 0 0\n",
        b"1e100 0 0\n",
        b"0x1 0 0\n",
        b"1e 0 0\n",
        b"0 0 0 extra\n",
        b"0 0 \xff\n",
        b"1.00000005960464477539062500000000001 -0 1\n",
    )
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-vertex-") as temp:
        path = Path(temp) / "case.ply"
        for mutation in mutations:
            rows = [b"0.1 0.2 0.3\n"] * 4097
            rows[4095] = mutation
            path.write_bytes(header + b"".join(rows))
            expected_outcome = outcome(baseline, path)
            actual_outcome = outcome(candidate, path)
            if not equivalent(expected_outcome, actual_outcome):
                raise RuntimeError(
                    f"Parser parity failed for {mutation!r}: "
                    f"{expected_outcome[:2]} != {actual_outcome[:2]}"
                )
    path = root / "fixtures/real_scans/bunny.ply"
    reference = outcome(baseline, path)
    if reference[0] != "ok":
        raise RuntimeError("Fixture baseline failed")
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    previous_calls = len(accepted)
    for iteration in range(7):
        for mode, function in (
            (("baseline", baseline), ("candidate", candidate))
            if iteration % 2 == 0
            else (("candidate", candidate), ("baseline", baseline))
        ):
            started_at = time.perf_counter()
            result = outcome(function, path)
            samples[mode].append((time.perf_counter() - started_at) * 1000)
            if not equivalent(reference, result):
                raise RuntimeError("Fixture parser parity failed")
    if not accepted[previous_calls:] or not all(accepted[previous_calls:]):
        raise RuntimeError("Native syntax checks did not accept the fixture")
    print(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "candidate_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "mutation_cases": len(mutations),
                "token_cases": 10000,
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
