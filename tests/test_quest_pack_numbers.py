from __future__ import annotations

import math
from typing import Any

import pytest

from scan2cad_recovery.quest_workspace_api import pack_vr_preview

pytestmark = pytest.mark.unit


def pack(vertices: Any, faces: Any = ()) -> dict[str, Any]:
    return pack_vr_preview(
        {"status": "PREVIEW_ONLY", "units": "mm", "display_vertices": vertices,
         "display_faces": list(faces)},
        model_type="SOURCE_SCAN", model_id="test",
    )


def test_float_and_mixed_coordinates_preserve_values_and_signed_zero() -> None:
    result = pack([[-0.0, 1e9, -1e9], [1, 2.0, 3]], [[0, 1, 0]])
    assert result["xyz_vertices"] == [-0.0, 1e9, -1e9, 1.0, 2.0, 3.0]
    assert math.copysign(1, result["xyz_vertices"][0]) == -1
    assert result["triangle_indices"] == [0, 1, 0]


@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize("value", [-1e9, math.nextafter(-1e9, 0.0), 0.0, math.nextafter(1e9, 0.0), 1e9])
def test_float_boundaries_are_accepted_on_each_axis(axis: int, value: float) -> None:
    vertex = [0.0, 0.0, 0.0]
    vertex[axis] = value
    assert pack([vertex])["xyz_vertices"] == vertex


@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize("value", [math.nextafter(-1e9, -math.inf), math.nextafter(1e9, math.inf), math.nan, math.inf, -math.inf])
def test_invalid_float_boundaries_are_rejected_on_each_axis(axis: int, value: float) -> None:
    vertex = [0.0, 0.0, 0.0]
    vertex[axis] = value
    with pytest.raises(ValueError, match="VR_PREVIEW_GEOMETRY_INVALID"):
        pack([vertex])


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), 1e9 + 1, True])
def test_invalid_coordinate_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="VR_PREVIEW_GEOMETRY_INVALID"):
        pack([[0.0, value, 0.0]])


@pytest.mark.parametrize("value", [-1, True, 0.0])
def test_invalid_index_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="VR_PREVIEW_INDEX_INVALID"):
        pack([[0.0, 0.0, 0.0]], [[0, value, 0]])


@pytest.mark.parametrize("position", range(3))
@pytest.mark.parametrize("index", [3, 10**100])
def test_out_of_range_index_rejected_at_each_position(position: int, index: int) -> None:
    faces = [[0, 1, 2]]
    faces[0][position] = index
    with pytest.raises(ValueError, match="VR_PREVIEW_INDEX_OUT_OF_RANGE"):
        pack([[0.0, 0.0, 0.0]] * 3, faces)


def test_faces_without_vertices_keep_geometry_error() -> None:
    with pytest.raises(ValueError, match="VR_PREVIEW_GEOMETRY_INVALID"):
        pack([], [[0, 0, 0]])


def test_numeric_subclasses_keep_conversion_behavior() -> None:
    class Coordinate(float):
        def __float__(self) -> float:
            return 7.0

    assert pack([[Coordinate(1), 2.0, 3.0]])["xyz_vertices"] == [7.0, 2.0, 3.0]
