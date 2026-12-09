import subprocess
import sys
from importlib import import_module
from pathlib import Path

import numpy as np
import pytest

from scripts.screen_voxel_world_grid_boundaries import torch_world_grid

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def test_balanced_world_grid_screen_imports_as_project_module() -> None:
    module = import_module("scripts.screen_balanced_world_grid")

    assert module.__name__ == "scripts.screen_balanced_world_grid"


@pytest.mark.parametrize(
    "command",
    [
        ["scripts/screen_balanced_world_grid.py", "--help"],
        ["-m", "scripts.screen_balanced_world_grid", "--help"],
    ],
)
def test_balanced_world_grid_screen_help_supports_both_entrypoints(
    command: list[str],
) -> None:
    result = subprocess.run(
        [sys.executable, *command],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()


def test_torch_world_grid_averages_points_in_each_voxel() -> None:
    points = np.array(
        [[0.1, 0.1, 0.1], [0.3, 0.1, 0.1], [1.1, 0.1, 0.1]],
        dtype=np.float64,
    )

    actual = torch_world_grid(points, 1.0)

    np.testing.assert_allclose(actual, [[0.2, 0.1, 0.1], [1.1, 0.1, 0.1]])
