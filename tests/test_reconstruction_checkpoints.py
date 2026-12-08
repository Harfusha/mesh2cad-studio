from __future__ import annotations

import json
import hashlib
import io
import os
import struct
import zipfile
import numpy as np
import pytest

from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore

pytestmark = pytest.mark.unit


def test_header_size_boundary_is_exact_with_unicode_metadata(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={"název": "český díl"}
    )
    state = {"popis": "žluťoučký kůň", "padding": ""}
    header = {
        **store.context,
        "stage": "mesh_prepared",
        "state": state,
        "payload_sha256": "0" * 64,
    }
    base = len(
        json.dumps(
            header, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    )
    state["padding"] = "x" * (1_000_000 - base)
    store.save("mesh_prepared", {}, state)
    path = tmp_path / "mesh_prepared.s2ccp"
    data = path.read_bytes()
    assert struct.unpack(">I", data[7:11])[0] == 1_000_000
    assert store.load("mesh_prepared")[1] == state
    state["padding"] += "x"
    with pytest.raises(ValueError, match="CHECKPOINT_STATE_TOO_LARGE"):
        store.save("mesh_prepared", {}, state)
    assert path.read_bytes() == data


def test_header_overhead_limit_skips_array_compression(tmp_path, monkeypatch):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={"padding": "y" * 300}
    )

    def unexpected_compression(*args, **kwargs):
        raise AssertionError("oversized header must be rejected before compression")

    monkeypatch.setattr(zipfile, "ZipFile", unexpected_compression)
    with pytest.raises(ValueError, match="CHECKPOINT_STATE_TOO_LARGE"):
        store.save(
            "mesh_prepared", {"points": np.ones((100, 3))}, {"large": "x" * 999_800}
        )


def test_oversized_header_does_not_replace_valid_checkpoint(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("mesh_prepared", {}, {"previous": True})
    path = tmp_path / "mesh_prepared.s2ccp"
    previous = path.read_bytes()
    with pytest.raises(ValueError, match="CHECKPOINT_STATE_TOO_LARGE"):
        store.save("mesh_prepared", {}, {"large": "x" * 1_000_000})
    assert path.read_bytes() == previous
    assert store.load("mesh_prepared")[1] == {"previous": True}


def test_oversized_state_skips_array_compression(tmp_path, monkeypatch):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )

    def unexpected_compression(*args, **kwargs):
        raise AssertionError("oversized state must be rejected before compression")

    monkeypatch.setattr(zipfile, "ZipFile", unexpected_compression)
    with pytest.raises(ValueError, match="CHECKPOINT_STATE_TOO_LARGE"):
        store.save(
            "mesh_prepared", {"points": np.ones((100, 3))}, {"large": "x" * 1_000_000}
        )


def test_checkpoint_round_trips_arrays_and_state_across_store_instances(tmp_path):
    context = {"source_sha256": "a" * 64, "parameters": {"scale_mm": 0.5}}
    first = ReconstructionCheckpointStore(tmp_path, **context)
    first.save(
        "mesh_prepared",
        {"vertices": np.array([[1.0, 2.0, 3.0]], dtype=np.float64)},
        {"face_count": 1},
    )

    arrays, state = ReconstructionCheckpointStore(tmp_path, **context).load(
        "mesh_prepared"
    )

    np.testing.assert_array_equal(arrays["vertices"], [[1.0, 2.0, 3.0]])
    assert state == {"face_count": 1}


def test_checkpoint_round_trips_array_layouts_and_special_values(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    base = np.arange(60, dtype=">i2").reshape(6, 10)
    arrays = {
        "fortran": np.asfortranarray(base),
        "strided": base[::-2, ::3],
        "empty": np.zeros((0, 3), dtype=np.float32),
        "special": np.array([0.0, -0.0, np.inf, np.nan]),
        "scalar": np.array(7, dtype=np.int64),
    }
    store.save("mesh_prepared", arrays, {"label": "číslo"})
    result, state = store.load("mesh_prepared")
    assert state == {"label": "číslo"}
    for key, expected in arrays.items():
        assert result[key].dtype == expected.dtype
        assert result[key].shape == expected.shape
        assert result[key].tobytes() == expected.tobytes()
        assert result[key].flags.c_contiguous


def test_archive_failure_preserves_previous_checkpoint(tmp_path, monkeypatch):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("mesh_prepared", {"points": np.zeros((2, 3))}, {"before": True})
    path = tmp_path / "mesh_prepared.s2ccp"
    before = path.read_bytes()

    def fail_archive(*args, **kwargs):
        raise OSError("archive failed")

    monkeypatch.setattr(zipfile, "ZipFile", fail_archive)
    with pytest.raises(OSError, match="archive failed"):
        store.save("mesh_prepared", {"points": np.ones((2, 3))}, {})
    assert path.read_bytes() == before


def test_loads_previous_numpy_compressed_archive(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    points = np.arange(60, dtype=np.float32).reshape(20, 3)
    buffer = io.BytesIO()
    np.savez_compressed(buffer, points=points)
    payload = buffer.getvalue()
    header = {
        **store.context,
        "stage": "mesh_prepared",
        "state": {"previous": True},
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
    }
    encoded = json.dumps(
        header, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    (tmp_path / "mesh_prepared.s2ccp").write_bytes(
        b"S2CCP1\n" + struct.pack(">I", len(encoded)) + encoded + payload
    )
    arrays, state = store.load("mesh_prepared")
    assert state == {"previous": True}
    np.testing.assert_array_equal(arrays["points"], points)


def test_replace_failure_preserves_prior_file_and_removes_temporary_file(
    tmp_path, monkeypatch
):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("mesh_prepared", {"points": np.zeros((2, 3))}, {"before": True})
    path = tmp_path / "mesh_prepared.s2ccp"
    before = path.read_bytes()

    def fail_replace(*args, **kwargs):
        raise PermissionError("controlled replace failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(PermissionError, match="controlled replace failure"):
        store.save("mesh_prepared", {"points": np.ones((2, 3))}, {"after": True})
    assert path.read_bytes() == before
    assert store.load("mesh_prepared")[1] == {"before": True}
    assert not list(tmp_path.glob(".mesh_prepared-*.tmp"))


def test_checkpoint_refuses_different_source_or_parameters(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={"scale_mm": 0.5}
    )
    store.save("mesh_prepared", {"vertices": np.zeros((1, 3))}, {})

    with pytest.raises(ValueError, match="CHECKPOINT_CONTEXT_MISMATCH"):
        ReconstructionCheckpointStore(
            tmp_path, source_sha256="b" * 64, parameters={"scale_mm": 0.5}
        ).load("mesh_prepared")
    with pytest.raises(ValueError, match="CHECKPOINT_CONTEXT_MISMATCH"):
        ReconstructionCheckpointStore(
            tmp_path, source_sha256="a" * 64, parameters={"scale_mm": 1.0}
        ).load("mesh_prepared")


def test_checkpoint_rejects_object_arrays_and_unknown_stages(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )

    with pytest.raises(ValueError, match="CHECKPOINT_ARRAY_INVALID"):
        store.save("mesh_prepared", {"unsafe": np.array([object()])}, {})
    with pytest.raises(ValueError, match="CHECKPOINT_STAGE_INVALID"):
        store.save("../../outside", {}, {})


def test_latest_checkpoint_is_the_last_completed_stage(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("point_cloud_analyzed", {"points": np.zeros((1, 3))}, {"phase": 1})
    store.save("mesh_prepared", {"vertices": np.ones((1, 3))}, {"phase": 2})

    stage, arrays, state = store.load_latest()

    assert stage == "mesh_prepared"
    assert state == {"phase": 2}
    np.testing.assert_array_equal(arrays["vertices"], [[1.0, 1.0, 1.0]])


def test_checkpoint_payload_corruption_fails_closed(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("scan_loaded", {"points": np.zeros((1, 3))}, {})
    path = tmp_path / "scan_loaded.s2ccp"
    damaged = bytearray(path.read_bytes())
    damaged[-1] ^= 1
    path.write_bytes(damaged)

    with pytest.raises(ValueError, match="CHECKPOINT_INVALID"):
        store.load("scan_loaded")


def test_adaptive_steps_keep_every_completed_checkpoint(tmp_path):
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="d" * 64, parameters={"workflow_id": "wf"}
    )

    store.save("adaptive_step_000001", {"points": np.ones((2, 3))}, {"step": 1})
    store.save("adaptive_step_000002", {"points": np.full((2, 3), 2)}, {"step": 2})

    latest = store.load_latest()
    assert latest is not None
    assert latest[0] == "adaptive_step_000002"
    assert latest[2]["step"] == 2
    assert store.load("adaptive_step_000001")[1]["step"] == 1

def test_smart_engine_checkpoint_round_trips_nested_arrays_and_tensors():
    import torch

    from scan2cad_recovery.smart_cad_engine import (
        _checkpoint_pack,
        _checkpoint_unpack,
    )

    arrays = {}
    value = {
        "points": np.array([[1.25, 2.5]], dtype=np.float32),
        "metadata": {"count": np.int64(2)},
        "tensor": torch.tensor([3, 4], dtype=torch.int64),
        "labels": ("left", "right"),
    }

    packed = _checkpoint_pack(value, arrays, "test")
    restored = _checkpoint_unpack(packed, arrays)

    assert isinstance(restored, dict)
    np.testing.assert_array_equal(restored["points"], value["points"])
    assert restored["metadata"] == {"count": 2}
    assert isinstance(restored["tensor"], torch.Tensor)
    torch.testing.assert_close(restored["tensor"], value["tensor"])
    assert restored["labels"] == ["left", "right"]


@pytest.mark.parametrize(
    ("chain", "error"),
    [
        ({"mesh_prepared": ({}, {})}, "CHECKPOINT_CHAIN_INCOMPLETE"),
        (
            {"metrology_complete": ({}, {"result": "not a dictionary"})},
            "CHECKPOINT_STATE_INVALID",
        ),
    ],
)
def test_smart_engine_rejects_invalid_checkpoint_resume_state(
    tmp_path, chain, error
):
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    class Checkpoints:
        def load_chain(self):
            return chain

    engine = SmartGPUEngine.__new__(SmartGPUEngine)
    with pytest.raises(ValueError, match=error):
        engine.process_and_reconstruct(
            tmp_path / "unused.ply",
            tmp_path / "out",
            checkpoint_store=Checkpoints(),
        )
