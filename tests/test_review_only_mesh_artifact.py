from scan2cad_recovery.artifact_registry import artifact_type_for_path, max_bytes_for_path
import pytest
pytestmark = pytest.mark.unit


def test_review_only_best_effort_ply_is_a_bounded_candidate_mesh_artifact() -> None:
    path = "cad/cad-0123456789abcdef01234567/review_only_best_effort.ply"

    artifact_type = artifact_type_for_path(path)

    assert artifact_type is not None
    assert artifact_type.name == "cad_mesh"
    assert artifact_type.provenance == "derived_candidate"
    assert artifact_type.retention == "immutable_history"
    assert max_bytes_for_path(path) == artifact_type.max_bytes


def test_review_only_best_effort_path_rejects_unrelated_candidate_files() -> None:
    assert artifact_type_for_path(
        "cad/cad-0123456789abcdef01234567/arbitrary.ply"
    ) is None


def test_tessellated_candidate_script_is_an_allowed_cad_document() -> None:
    path = "cad/cad-0123456789abcdef01234567/model.mesh.py"

    artifact_type = artifact_type_for_path(path)

    assert artifact_type is not None
    assert artifact_type.name == "cad_document"
    assert max_bytes_for_path(path) == artifact_type.max_bytes
