"""Tests for ISO/DIN machining standards, fastener clearances, and tolerancing."""

from __future__ import annotations

import pytest

from scan2cad_recovery.machining_standards import (
    classify_hole_standard,
    classify_shaft_standard,
    snap_to_machining_standard,
)

pytestmark = pytest.mark.unit


def test_classify_hole_clearance_standard():
    # Test M5 clearance holes (ISO 273)
    # Measured 5.31 mm -> Fine M5 clearance hole (nominal 5.3 mm)
    res_m5_fine = classify_hole_standard(5.31, tolerance_mm=0.1)
    assert res_m5_fine["matched"] is True
    assert res_m5_fine["standard"] == "ISO 273"
    assert res_m5_fine["thread_size"] == "M5"
    assert res_m5_fine["fit_series"] == "fine"
    assert res_m5_fine["standard_diameter_mm"] == 5.3

    # Measured 5.49 mm -> Medium M5 clearance hole (nominal 5.5 mm)
    res_m5_med = classify_hole_standard(5.49, tolerance_mm=0.1)
    assert res_m5_med["matched"] is True
    assert res_m5_med["standard"] == "ISO 273"
    assert res_m5_med["thread_size"] == "M5"
    assert res_m5_med["fit_series"] == "medium"
    assert res_m5_med["standard_diameter_mm"] == 5.5

    # Test M6 clearance hole (6.6 mm)
    res_m6 = classify_hole_standard(6.62, tolerance_mm=0.15)
    assert res_m6["matched"] is True
    assert res_m6["thread_size"] == "M6"
    assert res_m6["standard_diameter_mm"] == 6.6


def test_classify_tap_drill_standard():
    # M5 tap drill is 4.20 mm
    res_m5_tap = classify_hole_standard(4.18, tolerance_mm=0.08)
    assert res_m5_tap["matched"] is True
    assert res_m5_tap["category"] == "THREAD_TAP_DRILL"
    assert res_m5_tap["standard"] == "ISO 261"
    assert res_m5_tap["thread_size"] == "M5"
    assert res_m5_tap["pitch_mm"] == 0.8
    assert res_m5_tap["standard_diameter_mm"] == 4.20

    # M8 tap drill is 6.80 mm
    res_m8_tap = classify_hole_standard(6.82, tolerance_mm=0.08)
    assert res_m8_tap["matched"] is True
    assert res_m8_tap["thread_size"] == "M8"
    assert res_m8_tap["pitch_mm"] == 1.25
    assert res_m8_tap["standard_diameter_mm"] == 6.80


def test_classify_custom_bore():
    # An unusual diameter like 11.73 mm should not match standard holes within tight tolerance
    res_custom = classify_hole_standard(11.73, tolerance_mm=0.1)
    assert res_custom["matched"] is False
    assert res_custom["category"] == "CUSTOM_BORE"
    assert (
        res_custom["measured_diameter_mm"] == 5.0
        or res_custom["measured_diameter_mm"] == 11.73
    )


def test_classify_shaft_standard():
    # 19.98 mm shaft should match 20.0 mm nominal shaft (ISO 286)
    res_shaft_20 = classify_shaft_standard(19.98, tolerance_mm=0.1)
    assert res_shaft_20["matched"] is True
    assert res_shaft_20["standard"] == "ISO 286"
    assert res_shaft_20["standard_diameter_mm"] == 20.0

    # With prefer_thread=True, should classify as M10 external thread
    res_m10 = classify_shaft_standard(9.97, tolerance_mm=0.1, prefer_thread=True)
    assert res_m10["matched"] is True
    assert res_m10["standard"] == "ISO 261"
    assert res_m10["thread_size"] == "M10"
    assert res_m10["standard_diameter_mm"] == 10.0


def test_snap_to_machining_standard():
    # Hole 4.98 mm should snap to 5.0 mm (nominal bore)
    snapped_5 = snap_to_machining_standard(4.98, "HOLE", max_snap_delta_mm=0.1)
    assert snapped_5 == 5.0

    # Hole 5.28 mm should snap to 5.3 mm (M5 fine clearance)
    snapped_clearance = snap_to_machining_standard(5.28, "HOLE", max_snap_delta_mm=0.1)
    assert snapped_clearance == 5.3

    # Diameter outside snap tolerance stays unchanged
    custom_dia = 7.82
    assert (
        snap_to_machining_standard(custom_dia, "HOLE", max_snap_delta_mm=0.05)
        == custom_dia
    )
