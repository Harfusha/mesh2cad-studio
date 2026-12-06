from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from scripts.large_benchmark_dataset import verify_assets, verify_registered_assets

pytestmark = pytest.mark.unit


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_verifies_materialized_model_assets_and_rejects_hash_drift(tmp_path: Path):
    ground_truth = b"ground truth model"
    ground_truth_ply = b"ground truth point cloud"
    scan = b"captured scan"
    (tmp_path / "gt.stl").write_bytes(ground_truth)
    (tmp_path / "gt.ply").write_bytes(ground_truth_ply)
    (tmp_path / "scan.ply").write_bytes(scan)
    model = {
        "ground_truth_path": "gt.stl",
        "ground_truth_sha256": sha256(ground_truth),
        "ground_truth_ply_path": "gt.ply",
        "ground_truth_ply_sha256": sha256(ground_truth_ply),
        "scan_path": "scan.ply",
        "scan_sha256": sha256(scan),
    }

    assert verify_registered_assets(tmp_path, [model]) == ()

    (tmp_path / "scan.ply").write_bytes(b"changed scan")
    with pytest.raises(ValueError, match="SHA-256 mismatch: scan.ply"):
        verify_registered_assets(tmp_path, [model])


def test_accepts_matching_lfs_pointer_as_pinned_but_not_materialized(tmp_path: Path):
    data = b"large scan stored by Git LFS"
    digest = sha256(data)
    pointer = (
        "version https://git-lfs.github.com/spec/v1\n"
        f"oid sha256:{digest}\n"
        f"size {len(data)}\n"
    ).encode("ascii")
    (tmp_path / "scan.ply").write_bytes(pointer)
    model = {
        "ground_truth_path": "scan.ply",
        "ground_truth_sha256": digest,
        "ground_truth_ply_path": "scan.ply",
        "ground_truth_ply_sha256": digest,
        "scan_path": "scan.ply",
        "scan_sha256": digest,
    }

    assert verify_registered_assets(tmp_path, [model]) == ("scan.ply",)


def test_rejects_registry_paths_that_escape_the_dataset_root(tmp_path: Path):
    model = {
        "ground_truth_path": "../outside.stl",
        "ground_truth_sha256": "0" * 64,
        "ground_truth_ply_path": "gt.ply",
        "ground_truth_ply_sha256": "0" * 64,
        "scan_path": "scan.ply",
        "scan_sha256": "0" * 64,
    }

    with pytest.raises(ValueError, match="must stay within the dataset"):
        verify_registered_assets(tmp_path, [model])


def test_rejects_lfs_pointer_with_wrong_pinned_hash(tmp_path: Path):
    data = b"pinned large scan"
    pointer = (
        "version https://git-lfs.github.com/spec/v1\n"
        f"oid sha256:{sha256(data)}\n"
        f"size {len(data)}\n"
    )
    (tmp_path / "scan.ply").write_text(pointer, encoding="ascii")

    with pytest.raises(ValueError, match="Git LFS SHA-256 mismatch: scan.ply"):
        verify_assets(tmp_path, [("scan.ply", "0" * 64)])
