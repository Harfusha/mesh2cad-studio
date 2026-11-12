"""Quality status must distinguish STEP transfer from a complete solid."""

from __future__ import annotations

import unittest

from scan2cad_recovery.result_quality import classify_reconstruction_result


class ReconstructionResultQualityTests(unittest.TestCase):
    def test_valid_watertight_solid_is_success(self):
        self.assertEqual(
            classify_reconstruction_result("SOLID_WATERTIGHT", True),
            {"status": "SUCCESS", "validation_status": "VALID"},
        )

    def test_open_surface_with_valid_step_remains_review_only(self):
        self.assertEqual(
            classify_reconstruction_result("OPEN_SURFACE", True),
            {"status": "OPEN_SURFACE", "validation_status": "INSUFFICIENT_DATA"},
        )

    def test_failed_step_roundtrip_is_invalid_even_for_open_surface(self):
        self.assertEqual(
            classify_reconstruction_result("OPEN_SURFACE", False),
            {"status": "INVALID_GEOMETRY", "validation_status": "INVALID"},
        )

    def test_invalid_or_unknown_topology_is_never_success(self):
        for solid_status in ("INVALID_GEOMETRY", "UNKNOWN"):
            with self.subTest(solid_status=solid_status):
                self.assertEqual(
                    classify_reconstruction_result(solid_status, True),
                    {"status": "INVALID_GEOMETRY", "validation_status": "INVALID"},
                )


if __name__ == "__main__":
    unittest.main()
