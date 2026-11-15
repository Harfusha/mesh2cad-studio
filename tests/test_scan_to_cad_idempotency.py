from __future__ import annotations

import json
from pathlib import Path

from conftest import PLY
from scan2cad_recovery.store import Store
import scan2cad_recovery.mcp_server as ms
import pytest
pytestmark = pytest.mark.unit


def test_scan_to_cad_fingerprint_is_canonical_and_binds_reconstruction_inputs():
    request = {
        "source_asset_id": "asset-a",
        "source_sha256": "a" * 64,
        "scale_mm_per_source_unit": 1.0,
        "calibration_reference_id": "calibration-a",
        "enable_design_intent": True,
        "user_assertions": {"question-b": {"answer": "x"}, "question-a": {"answer": "y"}},
        "review_constraints": [{"feature": "slot", "value_mm": 4.0}],
        "multiscan_provenance": {"assets": ["asset-b", "asset-a"]},
    }
    fingerprint = ms._scan_to_cad_fingerprint(**request)

    reordered = dict(reversed(list(request.items())))
    reordered["user_assertions"] = dict(reversed(list(request["user_assertions"].items())))
    assert ms._scan_to_cad_fingerprint(**reordered) == fingerprint

    for field, value in (
        ("source_asset_id", "asset-other"),
        ("source_sha256", "b" * 64),
        ("scale_mm_per_source_unit", 0.5),
        ("calibration_reference_id", "calibration-other"),
        ("enable_design_intent", False),
        ("user_assertions", {"question-a": {"answer": "different"}}),
        ("review_constraints", [{"feature": "slot", "value_mm": 5.0}]),
        ("multiscan_provenance", {"assets": ["asset-c"]}),
    ):
        changed = {**request, field: value}
        assert ms._scan_to_cad_fingerprint(**changed) != fingerprint, field


def test_identical_scan_to_cad_request_reuses_candidate_and_changed_option_does_not(
    tmp_path, monkeypatch
):
    store = Store(tmp_path / "workspace")
    monkeypatch.setattr(ms, "_data_dir", store.root)
    monkeypatch.setattr(ms, "_store_instance", store)

    class FakeEngine:
        calls = 0

        def process_and_reconstruct(
            self, source_path, output, *, scale_mm, enable_design_intent
        ):
            self.calls += 1
            stage = Path(output)
            stage.mkdir(parents=True, exist_ok=True)
            (stage / "model.step").write_bytes(b"test-step")
            (stage / "model.stl").write_bytes(b"test-mesh")
            (stage / "model.cad.json").write_text(
                json.dumps({"family": "TEST", "design_intent": enable_design_intent}),
                encoding="utf-8",
            )
            (stage / "model.py").write_text("# test candidate\n", encoding="utf-8")
            (stage / "validation.json").write_text(
                json.dumps({"candidate_kind": "CLOSED_SOLID", "scale_mm_per_source_unit": scale_mm}),
                encoding="utf-8",
            )
            return {"status": "CANDIDATE_READY", "execution": {"device": "CPU_TEST"}}

    engine = FakeEngine()
    monkeypatch.setattr(ms, "_new_smart_gpu_engine", lambda: engine)
    monkeypatch.setattr(
        ms,
        "build_reconstruction_assessment_from_validation",
        lambda _validation, **kwargs: {
            "geometry_status": "SOLID",
            "candidate_id": kwargs["candidate_id"],
            "source_asset_id": kwargs["source_asset_id"],
            "source_sha256": kwargs["source_sha256"],
        },
    )
    monkeypatch.setattr(
        ms,
        "cad_validate",
        lambda project_id, candidate_id: {
            "status": "VALID",
            "brep_valid": True,
            "solid_count": 1,
            "candidate_id": candidate_id,
        },
    )

    imported = ms.scan_import(str(PLY))
    assert imported["status"] == "IMPORTED"
    calibrated = ms.scan_set_scale(
        imported["project_id"], imported["asset_id"], imported["revision"], 1.0, "test-reference"
    )
    assert calibrated["status"] == "CALIBRATED"

    first = ms.scan_to_cad(
        project_id=imported["project_id"],
        asset_id=imported["asset_id"],
        expected_revision=calibrated["revision"],
        scale_mm_per_source_unit=1.0,
        reference_id="test-reference",
    )
    assert first.get("revision") is not None, first
    repeated = ms.scan_to_cad(
        project_id=imported["project_id"],
        asset_id=imported["asset_id"],
        expected_revision=first["revision"],
        scale_mm_per_source_unit=1.0,
        reference_id="test-reference",
    )

    assert repeated["candidate_id"] == first["candidate_id"]
    assert repeated["candidate_reused"] is True
    assert repeated["candidate_created"] is False
    assert repeated["revision"] == first["revision"]
    assert repeated["artifacts"]["model.step"]["path"]
    assert engine.calls == 1

    changed = ms.scan_to_cad(
        project_id=imported["project_id"],
        asset_id=imported["asset_id"],
        expected_revision=first["revision"],
        scale_mm_per_source_unit=1.0,
        reference_id="test-reference",
        enable_design_intent=False,
    )
    assert changed["candidate_id"] != first["candidate_id"]
    assert changed["candidate_created"] is True
    assert engine.calls == 2

    with store.connect() as connection:
        candidates = connection.execute(
            "SELECT DISTINCT candidate_id FROM artifacts WHERE project_id=?",
            (imported["project_id"],),
        ).fetchall()
        assert {row["candidate_id"] for row in candidates} == {
            first["candidate_id"], changed["candidate_id"]
        }


def test_corrupt_prior_candidate_is_never_reused(tmp_path, monkeypatch):
    store = Store(tmp_path / "workspace")
    monkeypatch.setattr(ms, "_data_dir", store.root)
    monkeypatch.setattr(ms, "_store_instance", store)

    class FakeEngine:
        calls = 0

        def process_and_reconstruct(self, source_path, output, *, scale_mm, enable_design_intent):
            self.calls += 1
            stage = Path(output)
            stage.mkdir(parents=True, exist_ok=True)
            (stage / "model.step").write_bytes(b"test-step-" + str(self.calls).encode())
            (stage / "model.stl").write_bytes(b"test-mesh")
            (stage / "model.cad.json").write_text(json.dumps({"family": "TEST"}), encoding="utf-8")
            (stage / "model.py").write_text("# test candidate\n", encoding="utf-8")
            (stage / "validation.json").write_text(
                json.dumps({"candidate_kind": "CLOSED_SOLID", "scale_mm_per_source_unit": scale_mm}),
                encoding="utf-8",
            )
            return {"status": "CANDIDATE_READY", "execution": {"device": "CPU_TEST"}}

    engine = FakeEngine()
    monkeypatch.setattr(ms, "_new_smart_gpu_engine", lambda: engine)
    monkeypatch.setattr(
        ms,
        "build_reconstruction_assessment_from_validation",
        lambda _validation, **kwargs: {
            "geometry_status": "SOLID",
            "candidate_id": kwargs["candidate_id"],
            "source_asset_id": kwargs["source_asset_id"],
            "source_sha256": kwargs["source_sha256"],
        },
    )
    monkeypatch.setattr(
        ms,
        "cad_validate",
        lambda project_id, candidate_id: {
            "status": "VALID", "brep_valid": True, "solid_count": 1,
            "candidate_id": candidate_id,
        },
    )

    imported = ms.scan_import(str(PLY))
    calibrated = ms.scan_set_scale(
        imported["project_id"], imported["asset_id"], imported["revision"], 1.0, "test-reference"
    )
    first = ms.scan_to_cad(
        project_id=imported["project_id"], asset_id=imported["asset_id"],
        expected_revision=calibrated["revision"], scale_mm_per_source_unit=1.0,
        reference_id="test-reference",
    )
    Path(first["artifacts"]["model.step"]["path"]).write_bytes(b"tampered")

    rebuilt = ms.scan_to_cad(
        project_id=imported["project_id"], asset_id=imported["asset_id"],
        expected_revision=first["revision"], scale_mm_per_source_unit=1.0,
        reference_id="test-reference",
    )

    assert rebuilt["candidate_id"] != first["candidate_id"]
    assert rebuilt["candidate_created"] is True
    assert engine.calls == 2
