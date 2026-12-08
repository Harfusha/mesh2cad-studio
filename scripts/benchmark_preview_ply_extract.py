"""Compare complete previews with separate and fused ASCII triangle parsing."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias, cast

from scan2cad_recovery import preview_worker, rust_geometry

TriangleExtractor: TypeAlias = Callable[[bytes, int, int, int, object, int], int]
RustLibraryGetter: TypeAlias = Callable[[], object | None]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=13)
    parser.add_argument("--repeat-faces", type=int, default=1)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    if not 1 <= args.repeat_faces <= 7:
        parser.error("--repeat-faces must be between 1 and 7")
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    library = rust_geometry._get_rust_lib()
    if library is None:
        raise RuntimeError("Fused PLY extraction unavailable")
    extractor = getattr(library, "s2c_rust_extract_ascii_ply_triangles", None)
    if extractor is None:
        raise RuntimeError("Fused PLY extraction unavailable")
    extractor = cast(TriangleExtractor, extractor)
    calls = []

    def observe(
        payload: bytes,
        payload_length: int,
        row_count: int,
        index_limit: int,
        output_pointer: object,
        output_size: int,
    ) -> int:
        result = extractor(payload, payload_length, row_count, index_limit, output_pointer, output_size)
        calls.append(result)
        return result

    setattr(library, "s2c_rust_extract_ascii_ply_triangles", observe)

    class PreviousLibrary:
        def __getattr__(self, name: str) -> Any:
            if name == "s2c_rust_extract_ascii_ply_triangles":
                raise AttributeError(name)
            return getattr(library, name)

    old_getter = rust_geometry._get_rust_lib
    source = Path("fixtures/real_scans/bunny.ply")
    temporary = tempfile.TemporaryDirectory() if args.repeat_faces > 1 else None
    if temporary:
        lines = source.read_bytes().splitlines(keepends=True)
        header_end = lines.index(b"end_header\n") + 1
        face_start = header_end + 35_947
        if len(lines) - face_start != 69_451:
            raise RuntimeError("Unexpected benchmark fixture")
        header = b"".join(lines[:header_end]).replace(
            b"element face 69451\n", f"element face {69_451 * args.repeat_faces}\n".encode(), 1
        )
        source = Path(temporary.name) / "repeated.ply"
        source.write_bytes(header + b"".join(lines[header_end:face_start]) + b"".join(lines[face_start:]) * args.repeat_faces)
    inputs = (source, "ply", 1.0, 120, None, None, 150_000)
    samples: dict[str, list[float]] = {"baseline": [], "rust": []}
    try:
        get_rust_lib: RustLibraryGetter = PreviousLibrary
        setattr(rust_geometry, "_get_rust_lib", get_rust_lib)
        expected = preview_worker.preview(source, "ply", 1.0, 120, max_mesh_faces=150_000)
        for iteration in range(args.samples):
            variants = (("baseline", PreviousLibrary()), ("rust", library))
            for name, value in (variants if iteration % 2 == 0 else variants[::-1]):
                getter: RustLibraryGetter = lambda: value
                setattr(rust_geometry, "_get_rust_lib", getter)
                before = len(calls)
                start = time.perf_counter()
                result = preview_worker.preview(source, "ply", 1.0, 120, max_mesh_faces=150_000)
                samples[name].append((time.perf_counter() - start) * 1000)
                assert result == expected
                assert (len(calls) > before) == (name == "rust")
    finally:
        setattr(rust_geometry, "_get_rust_lib", old_getter)
        if temporary:
            temporary.cleanup()
    assert calls and all(value == 1 for value in calls)
    print(json.dumps({
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "faces": len(expected["display_faces"]), "exact_parity": True,
        "source_face_repetitions": args.repeat_faces,
        "extract_calls": len(calls), "samples_ms": samples,
        "median_ms": {name: statistics.median(values) for name, values in samples.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
