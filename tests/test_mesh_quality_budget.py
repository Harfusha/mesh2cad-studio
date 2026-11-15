import pytest

from scan2cad_recovery.mesh_quality_budget import (
    FaceBudgetExhausted,
    prepare_with_adaptive_face_budget,
)
pytestmark = pytest.mark.unit


def test_face_budget_refines_from_original_input_until_deviation_passes():
    vertices = object()
    faces = object()
    calls = []

    def prepare(received_vertices, received_faces, *, max_faces):
        calls.append((received_vertices, received_faces, max_faces))
        if max_faces < 40_000:
            raise ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        return {"vertices": received_vertices, "faces": received_faces, "deviation": 0.002}

    result = prepare_with_adaptive_face_budget(
        prepare, vertices, faces, initial_faces=20_000, maximum_faces=80_000
    )

    assert [call[2] for call in calls] == [20_000, 40_000]
    assert all(call[0] is vertices and call[1] is faces for call in calls)
    assert result["face_budget"] == {
        "initial": 20_000,
        "used": 40_000,
        "maximum": 80_000,
        "refinements": 1,
    }


def test_face_budget_stops_at_ceiling_when_deviation_never_passes():
    vertices = object()
    faces = object()
    budgets = []

    def prepare(_vertices, _faces, *, max_faces):
        budgets.append(max_faces)
        raise ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")

    with pytest.raises(FaceBudgetExhausted) as raised:
        prepare_with_adaptive_face_budget(
            prepare, vertices, faces, initial_faces=20_000, maximum_faces=80_000
        )

    assert budgets == [20_000, 40_000, 80_000]
    assert raised.value.maximum_faces == 80_000
    assert str(raised.value) == "SIMPLIFICATION_DEVIATION_TOO_HIGH"


def test_face_budget_can_return_best_effort_as_review_only_at_ceiling():
    def prepare(_vertices, _faces, *, max_faces):
        error = ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        error.best_effort = {
            "vertices": [max_faces],
            "faces": [],
            "deviation": {
                "kind": "SAMPLED_ESTIMATE",
                "max_mm": 0.4 if max_faces == 8 else 0.8,
                "allowed_deviation_mm": 0.2,
                "certified": False,
                "within_limit": False,
            },
        }
        raise error

    result = prepare_with_adaptive_face_budget(
        prepare, object(), object(), initial_faces=4, maximum_faces=16,
        return_best_effort_at_cap=True,
    )

    assert result["vertices"] == [8]
    assert result["face_budget"] == {
        "initial": 4, "used": 8, "maximum": 16, "refinements": 2,
        "ceiling_reached": True,
    }
    assert result["quality_review"]["status"] == "REVIEW_REQUIRED"
    assert result["quality_review"]["reason"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
    assert result["deviation"]["within_limit"] is False


def test_face_budget_exception_keeps_best_effort_diagnostics_when_rejected():
    deviation={
        "kind":"SAMPLED_ESTIMATE",
        "max_mm":.46,
        "allowed_deviation_mm":.08,
        "within_limit":False,
        "certified":False,
    }

    def prepare(vertices,faces,*,max_faces):
        error=ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        error.best_effort={"vertices":vertices,"faces":faces,"deviation":deviation}
        raise error

    with pytest.raises(FaceBudgetExhausted) as raised:
        prepare_with_adaptive_face_budget(
            prepare,object(),object(),initial_faces=4,maximum_faces=8,
        )

    assert raised.value.best_effort["deviation"]==deviation
    assert raised.value.refinements==1


def test_face_budget_does_not_retry_topology_or_other_reducer_errors():
    calls = []

    def prepare(_vertices, _faces, *, max_faces):
        calls.append(max_faces)
        raise ValueError("MESH_TOPOLOGY_CHANGED")

    with pytest.raises(ValueError, match="MESH_TOPOLOGY_CHANGED"):
        prepare_with_adaptive_face_budget(
            prepare, object(), object(), initial_faces=20_000, maximum_faces=80_000
        )

    assert calls == [20_000]
