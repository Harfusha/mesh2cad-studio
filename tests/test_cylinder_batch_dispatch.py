from __future__ import annotations

import numpy as np
import pytest

import scan2cad_recovery.geometric_segmenter as module

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("count", [4, 250, 500])
@pytest.mark.parametrize("threshold", [0.0, 0.05, 1000.0])
def test_cylinder_batch_matches_scalar_and_rng(monkeypatch, count, threshold):
    rng = np.random.default_rng(77)
    theta = rng.uniform(0, 2 * np.pi, count)
    points = np.column_stack(
        (10 * np.cos(theta), 10 * np.sin(theta), rng.uniform(-5, 5, count))
    )
    worker = module.GeometricPointSegmenter(distance_threshold_mm=threshold)
    for seed in range(5):
        state_a = np.random.default_rng(seed)
        actual = worker._fit_cylinder_ransac(points, state_a)
        monkeypatch.setattr(module, "_CYLINDER_BATCH_MAX_POINTS", 0)
        state_b = np.random.default_rng(seed)
        expected = worker._fit_cylinder_ransac(points, state_b)
        monkeypatch.setattr(module, "_CYLINDER_BATCH_MAX_POINTS", 500)
        assert np.array_equal(actual[0], expected[0])
        assert actual[1] == expected[1]
        assert state_a.bit_generator.state == state_b.bit_generator.state


def test_cylinder_batch_skips_large_inputs(monkeypatch):
    monkeypatch.setattr(
        module.GeometricPointSegmenter,
        "_fit_cylinder_ransac_batched",
        lambda *args: pytest.fail("large inputs must use scalar path"),
    )
    points = np.random.default_rng(3).normal(size=(501, 3))
    module.GeometricPointSegmenter()._fit_cylinder_ransac(
        points, np.random.default_rng(9)
    )


def test_cylinder_batch_handles_degenerate_points(monkeypatch):
    points = np.zeros((250, 3))
    worker = module.GeometricPointSegmenter()
    actual_rng = np.random.default_rng(42)
    actual = worker._fit_cylinder_ransac(points, actual_rng)
    monkeypatch.setattr(module, "_CYLINDER_BATCH_MAX_POINTS", 0)
    expected_rng = np.random.default_rng(42)
    expected = worker._fit_cylinder_ransac(points, expected_rng)
    assert np.array_equal(actual[0], expected[0])
    assert actual[1] == expected[1]
    assert actual_rng.bit_generator.state == expected_rng.bit_generator.state


@pytest.mark.parametrize("mode", ["float32", "raise"])
def test_cylinder_batch_skips_unsupported_modes(monkeypatch, mode):
    monkeypatch.setattr(
        module.GeometricPointSegmenter,
        "_fit_cylinder_ransac_batched",
        lambda *args: pytest.fail("unsupported numeric modes must use scalar path"),
    )
    points = np.random.default_rng(3).normal(size=(250, 3))
    if mode == "float32":
        points = points.astype(np.float32)
        module.GeometricPointSegmenter()._fit_cylinder_ransac(
            points, np.random.default_rng(9)
        )
    else:
        with np.errstate(over="raise"):
            module.GeometricPointSegmenter()._fit_cylinder_ransac(
                points, np.random.default_rng(9)
            )
