from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.quest_symmetry import symmetry_candidates


pytestmark = pytest.mark.unit


def test_finds_rotated_axes_and_scores_an_edited_axis_against_the_model() -> None:
    angles = np.arange(60) * (2 * np.pi / 60)
    points = np.array(
        [[14 * np.cos(a), 14 * np.sin(a), z] for z in range(-20, 21, 5) for a in angles]
    )
    theta = np.deg2rad(28)
    turn = np.array(
        [
            [np.cos(theta), 0, np.sin(theta)],
            [0, 1, 0],
            [-np.sin(theta), 0, np.cos(theta)],
        ]
    )
    model = points @ turn.T + [21, 19, -10]
    candidates = symmetry_candidates(model)
    axis = next(
        item for item in candidates if item["kind"] == "rotation" and item["order"] > 2
    )
    assert abs(np.array(axis["axis"]) @ turn[:, 2]) > 0.99
    assert axis["agreement"] > 0.95
    wrong = {**axis, "origin": (np.asarray(axis["origin"]) + [8, 3, 0]).tolist()}
    adjusted = symmetry_candidates(model, wrong)
    assert adjusted[0]["agreement"] < 0.75
