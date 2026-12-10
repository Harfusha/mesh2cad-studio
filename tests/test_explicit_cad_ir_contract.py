from __future__ import annotations

import pytest

from scan2cad_recovery.contracts import require_explicit_cad_ir
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("payload", [
    {},
    {"cad_ir": {}},
    {"cad_ir": {"units": "mm", "bbox": {"length": 10, "width": 20, "height": 30}}},
    {"cad_ir": {"units": "mm", "features": []}},
])
def test_explicit_cad_ir_rejects_bbox_or_empty_placeholder_payloads(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match="GENERAL_ARBITRARY_REQUIRES_EXPLICIT_CAD_IR"):
        require_explicit_cad_ir(payload)


def test_explicit_cad_ir_accepts_nonempty_feature_graph() -> None:
    cad_ir = {
        "schema_version": 1,
        "units": "mm",
        "features": [{"id": "base", "operation": "EXTRUDED_RECTANGLE"}],
    }

    assert require_explicit_cad_ir({"cad_ir": cad_ir}) is cad_ir
