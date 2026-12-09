import numpy as np

from scan2cad_recovery.planar_patches import group_coplanar_triangle_patches
import pytest
pytestmark = pytest.mark.unit


def test_stepped_prism_keeps_each_observed_height_level() -> None:
    profile_xz = np.asarray([
        [0.0, 0.0],
        [8.0, 0.0],
        [8.0, 2.0],
        [8.0, 4.0],
        [5.0, 4.0],
        [5.0, 2.0],
        [0.0, 2.0],
    ])
    vertices = np.asarray(
        [[x, y, z] for y in (0.0, 1.0) for x, z in profile_xz],
        dtype=np.float64,
    )
    faces = [
        [0, 1, 2], [0, 2, 5], [0, 5, 6],
        [2, 3, 4], [2, 4, 5],
        [7, 9, 8], [7, 12, 9], [7, 13, 12],
        [9, 11, 10], [9, 12, 11],
    ]
    for start, end in zip([0, 1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6, 0]):
        faces.extend(([start, end, end + 7], [start, end + 7, start + 7]))

    patches = group_coplanar_triangle_patches(
        vertices, np.asarray(faces, dtype=np.int64), tolerance=1e-9
    )

    levels = set()
    for patch in patches:
        normal = np.asarray(patch["normal"], dtype=np.float64)
        if abs(normal[2]) > 0.999:
            if normal[2] < 0:
                normal = -normal
            levels.add(round(float(np.dot(patch["origin"], normal)), 6))

    assert levels == {0.0, 2.0, 4.0}
