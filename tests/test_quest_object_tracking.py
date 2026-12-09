from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.quest_object_tracking import QuestObjectTracker


pytestmark = pytest.mark.unit


def test_tracker_keeps_scale_and_recovers_only_supported_part_pose() -> None:
    pytest.importorskip("cv2")
    rng = np.random.default_rng(42)
    reference = rng.uniform(-0.06, 0.06, (42, 3))
    features = rng.integers(0, 256, (42, 32), dtype=np.uint8)
    clutter = rng.uniform(0.13, 0.24, (8, 3))
    clutter_features = rng.integers(0, 256, (8, 32), dtype=np.uint8)
    tracker = QuestObjectTracker(reference)
    initial = np.eye(4)
    initial[:3, 3] = [0.1, 0.3, 0.5]
    points = np.vstack((reference, clutter))
    descriptors = np.vstack((features, clutter_features))
    fitted = tracker.observe(points + initial[:3, 3], descriptors, initial)
    assert fitted is not None
    assert fitted == pytest.approx(initial)

    angle = np.deg2rad(22)
    rotation = np.array(
        [
            [np.cos(angle), 0, np.sin(angle)],
            [0, 1, 0],
            [-np.sin(angle), 0, np.cos(angle)],
        ]
    )
    translation = np.array([0.11, 0.31, 0.5])
    observed = reference @ rotation.T + translation
    observed[-9:] += 0.06
    moved = tracker.observe(
        np.vstack((observed, clutter + initial[:3, 3])), descriptors, initial
    )
    assert moved is not None
    assert moved[:3, :3] == pytest.approx(rotation)
    assert moved[:3, 3] == pytest.approx(translation)
    assert tracker.observe(clutter + initial[:3, 3], clutter_features, initial) is None
    assert (
        tracker.observe(
            reference @ rotation.T + translation + [0.2, 0, 0], features, initial
        )
        is None
    )
    assert tracker.observe(
        reference @ rotation.T + translation, features, initial
    ) == pytest.approx(moved)


def test_tracker_refuses_a_bad_initial_fit_or_degenerate_features() -> None:
    reference = np.random.default_rng(52).uniform(-0.05, 0.05, (32, 3))
    features = np.random.default_rng(53).integers(0, 256, (32, 32), dtype=np.uint8)
    tracker = QuestObjectTracker(reference)
    assert tracker.observe(reference + 0.25, features, np.eye(4)) is None
    line = np.column_stack((np.linspace(-0.1, 0.1, 32), np.zeros((32, 2))))
    assert QuestObjectTracker(line).observe(line, features, np.eye(4)) is None


def test_stereo_optical_flow_bridges_one_frame_and_never_advances_anchor() -> None:
    cv2 = pytest.importorskip("cv2")
    rng = np.random.default_rng(42)
    reference = rng.uniform(-0.06, 0.06, (36, 3))
    features = rng.integers(0, 256, (36, 32), dtype=np.uint8)
    unmatched = np.zeros_like(features)
    gray = rng.integers(0, 256, (250, 250), dtype=np.uint8)
    pixels = np.array(
        [(25 + 35 * x, 25 + 35 * y) for y in range(6) for x in range(6)], np.float32
    )
    moved_gray = cv2.warpAffine(
        gray, np.array([[1, 0, 4], [0, 1, 1]], dtype=np.float32), (250, 250)
    )
    moved_pixels = pixels + np.array([4, 1], dtype=np.float32)
    displacement = np.array([0.008, -0.003, 0.002], dtype=np.float64)
    tracker = QuestObjectTracker(reference)
    initial = np.eye(4)
    assert (
        tracker.observe(reference, features, initial, pixels=pixels, gray=gray)
        is not None
    )
    preview = tracker.observe(
        reference + displacement,
        unmatched,
        initial,
        pixels=moved_pixels,
        gray=moved_gray,
    )
    assert preview is not None
    assert preview[:3, 3] == pytest.approx(displacement)
    assert not tracker.measurement_verified
    assert tracker.pose == pytest.approx(initial)
    assert (
        tracker.observe(
            reference + displacement,
            unmatched,
            initial,
            pixels=moved_pixels,
            gray=moved_gray,
        )
        is None
    )
    assert tracker.observe(
        reference + displacement,
        features,
        initial,
        pixels=moved_pixels,
        gray=moved_gray,
    ) == pytest.approx(preview)
    assert tracker.measurement_verified


def test_large_rotation_requires_relock_to_original_anchor() -> None:
    pytest.importorskip("cv2")
    rng = np.random.default_rng(52)
    reference = rng.uniform(-0.06, 0.06, (36, 3))
    features = rng.integers(0, 256, (36, 32), dtype=np.uint8)
    tracker = QuestObjectTracker(reference)
    initial = np.eye(4)
    assert tracker.observe(reference, features, initial) is not None
    angle = np.deg2rad(70)
    rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    for _ in range(3):
        assert tracker.observe(reference @ rotation.T, features, initial) is None
    relocked = tracker.observe(reference @ rotation.T, features, initial)
    assert relocked is not None
    assert relocked[:3, :3] == pytest.approx(rotation)
