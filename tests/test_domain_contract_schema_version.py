import math

import pytest
from pydantic import ValidationError

from scan2cad_recovery.contracts import AiRepairRequest, Analyze, Calibrate
pytestmark = pytest.mark.unit


def test_scan_analysis_defaults_to_unclassified_general_route():
    request = Analyze(expected_revision=0, asset_id="scan-1")

    assert request.family == "GENERAL_ARBITRARY"


def test_scan_analysis_preserves_an_explicit_family_choice():
    request = Analyze(
        expected_revision=0,
        asset_id="scan-1",
        family="PLATE_FOUR_HOLES",
    )

    assert request.family == "PLATE_FOUR_HOLES"


def test_analysis_worker_requires_an_explicit_family(tmp_path):
    from scan2cad_recovery.analysis_worker import main

    with pytest.raises(SystemExit) as error:
        main([
            "--source", str(tmp_path / "scan.ply"),
            "--kind", "ply",
            "--scale", "1",
            "--output", str(tmp_path / "proposal.json"),
            "--workspace-root", str(tmp_path),
        ])

    assert error.value.code == 2


def test_request_contracts_default_to_schema_version_one_and_reject_unknown_versions():
    payload = {
        "expected_revision": 1,
        "asset_id": "asset-1",
        "scale_mm_per_source_unit": 1.0,
        "reference_id": "measured-reference",
        "user_confirmed": True,
    }
    assert Calibrate(**payload).schema_version == 1
    assert Calibrate(**payload, schema_version=1).schema_version == 1

    with pytest.raises(ValidationError):
        Calibrate(**payload, schema_version=2)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_ai_repair_parameters_reject_non_finite_values(value):
    with pytest.raises(ValidationError):
        AiRepairRequest(family="PLATE_FOUR_HOLES", parameters={"length": value})


def test_ai_repair_accepts_finite_parameters():
    request = AiRepairRequest(family="PLATE_FOUR_HOLES", parameters={"length": 10.0})
    assert request.parameters == {"length": 10.0}
