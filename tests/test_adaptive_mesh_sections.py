"""Unit tests for adaptive discontinuity mesh sectioning and confidence calibration."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.mesh_sections import (
    compare_mesh_sections,
    detect_adaptive_discontinuity_sections,
    validate_automatic_mesh_sections,
)

pytestmark = pytest.mark.unit


def _create_stepped_cylinder_mesh(
    r_bottom: float = 20.0,
    h_bottom: float = 20.0,
    r_top: float = 10.0,
    h_top: float = 20.0,
    n_seg: int = 32,
) -> tuple[np.ndarray, np.ndarray]:
    """Create a stepped cylinder mesh with a sharp shoulder at z = h_bottom."""
    angles = np.linspace(0, 2 * math.pi, n_seg, endpoint=False)
    cos_a = np.cos(angles)
    sin_a = np.sin(angles)

    verts = []
    # Ring 0: Bottom base center (0, 0, 0)
    verts.append([0.0, 0.0, 0.0])
    # Ring 1: Bottom base perimeter (z = 0)
    for c, s in zip(cos_a, sin_a):
        verts.append([r_bottom * c, r_bottom * s, 0.0])
    # Ring 2: Bottom cylinder top / shoulder outer (z = h_bottom)
    for c, s in zip(cos_a, sin_a):
        verts.append([r_bottom * c, r_bottom * s, h_bottom])
    # Ring 3: Shoulder inner / top cylinder bottom (z = h_bottom)
    for c, s in zip(cos_a, sin_a):
        verts.append([r_top * c, r_top * s, h_bottom])
    # Ring 4: Top cylinder top (z = h_bottom + h_top)
    for c, s in zip(cos_a, sin_a):
        verts.append([r_top * c, r_top * s, h_bottom + h_top])
    # Top center
    verts.append([0.0, 0.0, h_bottom + h_top])

    verts_arr = np.array(verts, dtype=np.float64)
    faces = []

    # Bottom cap
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        faces.append([0, 1 + nxt, 1 + i])

    # Bottom cylinder mantle: Ring 1 to Ring 2
    r1 = 1
    r2 = 1 + n_seg
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        faces.append([r1 + i, r1 + nxt, r2 + nxt])
        faces.append([r1 + i, r2 + nxt, r2 + i])

    # Annular shoulder face: Ring 2 to Ring 3 (at z = h_bottom)
    r3 = 1 + 2 * n_seg
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        faces.append([r2 + i, r2 + nxt, r3 + nxt])
        faces.append([r2 + i, r3 + nxt, r3 + i])

    # Top cylinder mantle: Ring 3 to Ring 4
    r4 = 1 + 3 * n_seg
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        faces.append([r3 + i, r3 + nxt, r4 + nxt])
        faces.append([r3 + i, r4 + nxt, r4 + i])

    # Top cap
    top_center_idx = len(verts_arr) - 1
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        faces.append([top_center_idx, r4 + i, r4 + nxt])

    faces_arr = np.array(faces, dtype=np.int64)
    return verts_arr, faces_arr


def test_confidence_interval_metrics() -> None:
    """Verify that compare_mesh_sections reports rigorous statistical uncertainty metrics."""
    v1, f1 = _create_stepped_cylinder_mesh(h_bottom=15.0, h_top=25.0)
    # v2 is slightly expanded (0.2 mm radial expansion)
    v2 = v1.copy()
    v2[:, :2] *= 1.01

    res = compare_mesh_sections(
        v1, f1, v2, f1,
        plane_origin=np.array([0.0, 0.0, 10.0]),
        plane_normal=np.array([0.0, 0.0, 1.0]),
        sample_spacing_mm=0.5,
        allowed_deviation_mm=0.5,
    )

    assert res["status"] == "WITHIN_TOLERANCE"
    assert res["max_deviation_mm"] is not None
    assert res["mean_deviation_mm"] is not None
    assert res["std_deviation_mm"] is not None
    assert res["ci95_bounds_mm"] is not None
    assert res["ci95_half_width_mm"] is not None
    assert len(res["ci95_bounds_mm"]) == 2
    assert res["ci95_bounds_mm"][0] <= res["mean_deviation_mm"] <= res["ci95_bounds_mm"][1]
    assert res["sample_count"] > 10


def test_detect_adaptive_discontinuity_sections() -> None:
    """Verify that detect_adaptive_discontinuity_sections detects the shoulder step."""
    verts, faces = _create_stepped_cylinder_mesh(
        r_bottom=25.0, h_bottom=15.0, r_top=12.0, h_top=25.0
    )
    planes = detect_adaptive_discontinuity_sections(verts, faces, axis="Z", max_transition_planes=2)

    assert len(planes) >= 1
    orig, norm = planes[0]
    assert np.allclose(norm, [0.0, 0.0, 1.0])
    # The shoulder transition is at z = 15.0
    assert 12.0 <= orig[2] <= 18.0


def test_validate_automatic_mesh_sections_with_adaptive() -> None:
    """Verify validate_automatic_mesh_sections runs with adaptive_discontinuity_detection=True."""
    v1, f1 = _create_stepped_cylinder_mesh(h_bottom=15.0, h_top=25.0)
    v2, f2 = _create_stepped_cylinder_mesh(h_bottom=15.0, h_top=25.0)

    res = validate_automatic_mesh_sections(
        v1, f1, v2, f2,
        sample_spacing_mm=0.5,
        allowed_deviation_mm=0.1,
        adaptive_discontinuity_detection=True,
    )

    assert res["status"] == "WITHIN_TOLERANCE"
    assert "ADAPTIVE" in res["axes"]
    assert res["axes"]["ADAPTIVE"]["status"] == "WITHIN_TOLERANCE"
    assert len(res["axes"]["ADAPTIVE"]["checks"]) >= 1

    # Check metrics inside the adaptive check
    check = res["axes"]["ADAPTIVE"]["checks"][0]
    assert "ci95_bounds_mm" in check
    assert "mean_deviation_mm" in check
    assert check["status"] == "WITHIN_TOLERANCE"
