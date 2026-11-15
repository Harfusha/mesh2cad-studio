from scan2cad_recovery.mcp_preview import bound_mcp_preview
import pytest
pytestmark = pytest.mark.unit


def test_mcp_geometry_previews_keep_even_sample_and_count_without_mutating_source():
    removed = [[float(i), float(i + 1), float(i + 2)] for i in range(1025)]
    uncertain = [[float(i), 0.0, 0.0] for i in range(513)]
    after = [[0.0, float(i), 0.0] for i in range(257)]
    source = {
        "status": "REVIEW_REQUIRED",
        "mesh_review": {
            "removed_preview": removed,
            "uncertain_preview": uncertain,
            "after_preview": {"display_points": after},
            "unknown_regions": [{"reason": "OCCLUDED"}],
        },
    }

    bounded = bound_mcp_preview(source, limit=128)

    review = bounded["mesh_review"]
    assert len(review["removed_preview"]) == 128
    assert review["removed_preview_total"] == len(removed)
    assert review["removed_preview_truncated"] is True
    assert len(review["uncertain_preview"]) == 128
    assert review["uncertain_preview_total"] == len(uncertain)
    assert len(review["after_preview"]["display_points"]) == 128
    assert review["after_preview"]["display_points_total"] == len(after)
    assert review["unknown_regions"] == source["mesh_review"]["unknown_regions"]
    assert review["removed_preview"][0] == removed[0]
    assert review["removed_preview"][-1] == removed[-1]
    assert len(source["mesh_review"]["removed_preview"]) == 1025


def test_default_mcp_preview_budget_is_small_enough_for_agent_context():
    points = [[float(index), 1.0, 2.0] for index in range(257)]

    bounded = bound_mcp_preview({"removed_preview": points})

    assert len(bounded["removed_preview"]) == 32
    assert bounded["removed_preview_total"] == len(points)
    assert bounded["removed_preview_truncated"] is True
