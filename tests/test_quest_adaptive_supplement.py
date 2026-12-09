from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.quest_adaptive_supplement import AdaptiveSupplement


pytestmark = pytest.mark.unit


def _view(x: float, z: float) -> dict[str, np.ndarray]:
    camera = np.eye(4)
    camera[:3, 3] = [x, 0, z]
    return {"camera_to_stage": camera, "object_to_stage": np.eye(4)}


def test_supplement_requires_independent_views_and_connected_observations() -> None:
    y = np.arange(-12, 13, 3)
    source = np.asarray([[x, t, 0] for x in range(-24, 1, 3) for t in y])
    extension = np.asarray([[x, t, 0] for x in range(3, 19, 3) for t in y])
    floating = np.asarray([[20, t, 27] for t in y])
    points = np.vstack([source, extension, floating]).ravel().tolist()
    session = AdaptiveSupplement(source)

    assert session.observe(_view(0, .45), points) == "VIEW_USED"
    assert session.confirmed_points() == []
    assert session.observe(_view(.01, .45), points) == "REPEATED_VIEW"
    assert session.confirmed_points() == []
    assert session.observe(_view(.24, .45), points) == "VIEW_USED"
    confirmed = np.asarray(session.confirmed_points()).reshape(-1, 3)
    assert len(confirmed) >= 30
    assert np.all(confirmed[:, 0] >= 3)
    assert np.all(confirmed[:, 2] == 0)
    assert session.summary()["useful_views"] == 2
    assert session.summary()["supported_points"] == len(confirmed)
    assert session.next_view()["status"] == "ADAPTIVE_VIEW_SUGGESTION"
    assert session.next_view()["coverage_verified"] is False


def test_coverage_overlay_distinguishes_single_view_and_open_edges_from_supported_points() -> None:
    source = np.asarray([[x, y, 0] for x in range(-24, 1, 3) for y in range(-12, 13, 3)])
    additions = np.asarray([[x, y, 0] for x in range(3, 10, 3) for y in range(-12, 13, 3)])
    edges = np.asarray([[0, -6, 0], [-24, -6, 0]])
    session = AdaptiveSupplement(source, open_edges_mm=edges)

    before = session.coverage_overlay()
    assert before["single_view_xyz_mm"] == []
    assert before["open_edge_xyz_mm"] == edges.ravel().tolist()
    view = np.vstack([source[source[:, 0] >= -9], additions]).ravel().tolist()
    assert session.observe(_view(0, .45), view) == "VIEW_USED"
    single = session.coverage_overlay()
    assert np.asarray(single["single_view_xyz_mm"]).reshape(-1, 3)[:, 0].min() >= 3
    assert single["open_edge_xyz_mm"] == edges.ravel().tolist()
    assert session.observe(_view(.01, .45), view) == "REPEATED_VIEW"
    assert session.coverage_overlay() == single

    assert session.observe(_view(.24, .45), view) == "VIEW_USED"
    supported = session.coverage_overlay()
    assert supported["single_view_xyz_mm"] == []
    assert supported["open_edge_xyz_mm"] == edges[1].tolist()
    assert len(session.confirmed_points()) >= 30


def test_supplement_corroborates_a_surface_across_voxel_boundaries() -> None:
    source = np.asarray([[x, y, 0] for x in range(-24, 1, 3) for y in range(-12, 13, 3)])
    part = np.asarray([[x - .3, y, 0] for x in range(6, 13, 3) for y in range(-12, 13, 3)])
    session = AdaptiveSupplement(source)
    first = np.vstack([source, part]).ravel().tolist()
    second = np.vstack([source, part + [.6, 0, 0]]).ravel().tolist()
    assert session.observe(_view(0, .45), first) == "VIEW_USED"
    assert session.observe(_view(.01, .45), second) == "REPEATED_VIEW"
    assert not session.confirmed_points()
    assert session.observe(_view(.24, .45), second) == "VIEW_USED"
    np.testing.assert_allclose(np.asarray(session.confirmed_points()).reshape(-1, 3), part + [.3, 0, 0])
