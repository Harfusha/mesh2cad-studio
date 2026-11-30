from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore

pytestmark = pytest.mark.unit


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
