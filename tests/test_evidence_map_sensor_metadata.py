import numpy as np
import pytest

from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap

pytestmark = pytest.mark.unit


def test_add_observation_accepts_numpy_camera_position_metadata() -> None:
    observation = Observation(
        id="camera-array",
        asset_hash="camera-array-hash",
        source_kind="FERRET_SCAN",
        samples=np.array([[1.0, 2.0, 3.0]], dtype=np.float32),
        metadata={"camera_position": np.array([0.0, 0.0, 0.0], dtype=np.float32)},
    )

    evidence = EvidenceMap()
    evidence.add_observation(observation, carve_free_space=False)

    assert observation.id in evidence.observations
