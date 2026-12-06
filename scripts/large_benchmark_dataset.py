"""Validate the optionally materialized, hash-pinned large benchmark assets."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Mapping, Sequence

_LFS_VERSION = "version https://git-lfs.github.com/spec/v1"
_ASSETS = (
    ("ground_truth_path", "ground_truth_sha256"),
    ("ground_truth_ply_path", "ground_truth_ply_sha256"),
    ("scan_path", "scan_sha256"),
)


def _lfs_pointer(path: Path) -> tuple[str, int] | None:
    with path.open("rb") as stream:
        header = stream.read(512)
    try:
        lines = header.decode("ascii").splitlines()
    except UnicodeDecodeError:
        return None
    if not lines or lines[0] != _LFS_VERSION:
        return None
    if len(lines) != 3 or not lines[1].startswith("oid sha256:") or not lines[2].startswith("size "):
        raise ValueError(f"Malformed Git LFS pointer: {path}")
    digest = lines[1][len("oid sha256:"):]
    size_text = lines[2][len("size "):]
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or not size_text.isdecimal():
        raise ValueError(f"Malformed Git LFS pointer: {path}")
    return digest, int(size_text)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_assets(root: Path, assets: Sequence[tuple[str, str]]) -> tuple[str, ...]:
    """Return missing/LFS-pointer paths; reject path escapes or checksum drift."""
    dataset_root = root.resolve()
    unavailable: set[str] = set()

    for relative_value, expected_value in assets:
        relative = Path(relative_value)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Benchmark path must stay within the dataset: {relative_value}")
        path = (dataset_root / relative).resolve()
        if not path.is_relative_to(dataset_root):
            raise ValueError(f"Benchmark path must stay within the dataset: {relative_value}")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_value):
            raise ValueError(f"Registry SHA-256 is invalid: {relative_value}")
        if not path.is_file():
            unavailable.add(relative.as_posix())
            continue

        pointer = _lfs_pointer(path)
        if pointer is not None:
            if pointer[0] != expected_value:
                raise ValueError(f"Git LFS SHA-256 mismatch: {relative_value}")
            unavailable.add(relative.as_posix())
            continue

        if _sha256_file(path) != expected_value:
            raise ValueError(f"SHA-256 mismatch: {relative_value}")

    return tuple(sorted(unavailable))


def verify_registered_assets(root: Path, models: Sequence[Mapping[str, object]]) -> tuple[str, ...]:
    assets = []
    for model in models:
        for path_key, hash_key in _ASSETS:
            relative = model.get(path_key)
            expected = model.get(hash_key)
            if not isinstance(relative, str) or not isinstance(expected, str):
                raise ValueError(f"Registry entry requires {path_key} and {hash_key}")
            assets.append((relative, expected))
    return verify_assets(root, assets)
