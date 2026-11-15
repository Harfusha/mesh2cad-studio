from scan2cad_recovery.cleaning_proposal import (
    cleaning_proposal_sha256,
    validate_cleaning_confirmation,
)
import pytest
pytestmark = pytest.mark.unit


def _proposal():
    payload = {
        "kind": "FIXTURE_REMOVAL",
        "part_sha256": "a" * 64,
        "proposal_revision": 7,
    }
    payload["proposal_sha256"] = cleaning_proposal_sha256(payload)
    return payload


def test_proposal_hash_is_stable_and_binds_revision():
    payload = _proposal()
    digest = payload["proposal_sha256"]

    assert len(digest) == 64
    assert cleaning_proposal_sha256(payload) == digest
    assert cleaning_proposal_sha256({**payload, "candidate_id": "cad-1"}) == digest
    assert cleaning_proposal_sha256({**payload, "proposal_revision": 8}) != digest


def test_confirmation_requires_exact_hash_and_revision():
    payload = _proposal()

    assert validate_cleaning_confirmation(payload, None, 7)["status"] == "PROPOSAL_HASH_REQUIRED"
    assert validate_cleaning_confirmation(payload, "0" * 64, 7)["status"] == "PROPOSAL_HASH_MISMATCH"
    assert validate_cleaning_confirmation(payload, payload["proposal_sha256"], 8)["status"] == "PROPOSAL_HASH_MISMATCH"
    assert validate_cleaning_confirmation(payload, payload["proposal_sha256"], 7) is None


def test_repeat_confirmation_returns_existing_candidate_after_hash_check():
    payload = _proposal()
    payload["candidate_id"] = "cad-1"

    assert validate_cleaning_confirmation(payload, payload["proposal_sha256"], 8) == {
        "status": "ALREADY_BUILT",
        "candidate_id": "cad-1",
        "candidate_created": False,
    }
