import numpy as np
import pytest

from scan2cad_recovery.vision_assistant import VisionDesignAssistant

pytestmark = pytest.mark.unit


def test_top_depth_uses_nearest_positive_z_point_independent_of_input_order() -> None:
    points = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 2.0]])
    assistant = VisionDesignAssistant()

    forward = assistant.render_orthographic_depth_maps(points, resolution=8)
    reverse = assistant.render_orthographic_depth_maps(points[::-1], resolution=8)

    assert np.array_equal(forward["top_xy"], reverse["top_xy"])
    assert assistant.last_projection_metadata["top_xy"]["depth_convention"] == "MAX_Z"
    valid_pixel_mask = np.asarray(assistant.last_projection_metadata["top_xy"]["valid_pixel_mask"])
    assert np.count_nonzero(valid_pixel_mask) == 1
    assert forward["top_xy"][0, 0] == 1.1
