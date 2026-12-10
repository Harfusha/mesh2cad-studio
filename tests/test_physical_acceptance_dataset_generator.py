from pathlib import Path

import numpy as np
import pytest

from fixtures.make_bracket import bracket_points
from scripts.generate_physical_acceptance_dataset import (
    make_bracket,
    make_plate,
    make_sleeve,
    save_ply,
)

pytestmark = pytest.mark.unit


def test_synthetic_acceptance_generators_return_xyz_float64_arrays() -> None:
    for points in (make_plate(), make_sleeve(), make_bracket(), bracket_points()):
        assert points.dtype == np.float64
        assert points.ndim == 2
        assert points.shape[1] == 3
        assert len(points) > 0


def test_synthetic_ply_writer_uses_the_given_path_and_point_count(tmp_path: Path) -> None:
    points = make_sleeve()
    output = tmp_path / "synthetic-sleeve.ply"

    assert save_ply(points, output) == output
    contents = output.read_text(encoding="ascii").splitlines()
    assert f"element vertex {len(points)}" in contents
    assert contents[-1].count(" ") == 2
