import unittest

from scan2cad_recovery.candidate_comparison import annotate_candidate_geometry
import pytest
pytestmark = pytest.mark.unit


def _candidate(candidate_id, created_at, mesh_sha256):
    return {
        "candidate_id": candidate_id,
        "created_at": created_at,
        "artifacts": (
            {"model.stl": {"sha256": mesh_sha256}}
            if mesh_sha256 is not None
            else {}
        ),
    }


class CandidateGeometryComparisonTests(unittest.TestCase):
    def test_marks_identical_stl_and_points_to_prior_candidate(self):
        candidates = [
            _candidate("cad-first", "2026-11-12T10:00:00+00:00", "same"),
            _candidate("cad-repeat", "2026-11-12T11:00:00+00:00", "same"),
        ]

        result = annotate_candidate_geometry(candidates)

        self.assertEqual(result[1]["geometry_comparison"], {
            "status": "IDENTICAL_FILE",
            "same_as_candidate_id": "cad-first",
            "basis": "model.stl.sha256",
        })
        self.assertNotIn("geometry_comparison", candidates[1])

    def test_orders_candidates_by_time_even_when_input_is_newest_first(self):
        candidates = [
            _candidate("cad-repeat", "2026-11-12T11:00:00+00:00", "same"),
            _candidate("cad-first", "2026-11-12T10:00:00+00:00", "same"),
        ]

        result = annotate_candidate_geometry(candidates)

        self.assertEqual(result[0]["geometry_comparison"]["same_as_candidate_id"], "cad-first")

    def test_missing_mesh_artifact_is_not_compared(self):
        result = annotate_candidate_geometry([
            _candidate("cad-no-mesh", "2026-11-12T10:00:00+00:00", None),
        ])

        self.assertEqual(result[0]["geometry_comparison"], {
            "status": "NOT_COMPARABLE",
            "same_as_candidate_id": None,
            "basis": "model.stl.sha256",
        })


if __name__ == "__main__":
    unittest.main()
