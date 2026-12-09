from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _method_body(source: str, signature: str) -> str:
    start = source.index(signature)
    opening = source.index("{", start)
    depth = 1
    for index in range(opening + 1, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[opening + 1 : index]
    raise AssertionError(f"Unclosed method body: {signature}")


def test_pcvr_point_brush_uses_bounded_grid_and_exact_distance_filter() -> None:
    source = (ROOT / "pcvr/Assets/Scan2CAD/QuestSourceScanOverlay.cs").read_text()
    index_source = (ROOT / "pcvr/Assets/Scan2CAD/PointCloudSpatialIndex.cs").read_text()
    load = _method_body(source, "private IEnumerator Load(")
    erase = _method_body(source, "public int ErasePointsInSphere(")
    select = _method_body(source, "public int SelectPointsInSphere(")
    collect = _method_body(source, "private bool TryCollectBrushCandidates(")

    assert "PointCloudSpatialCellSizeMm = 25f" in source
    assert "PointCloudSpatialIndex.TryCreate(" in load and "data.xyz_mm" in load
    assert "TryCollectBrushCandidates(localCenter, radiusMeters)" in erase
    assert "TryCollectBrushCandidates(localCenter, radiusMeters)" in select
    assert "originalPoints[i] - localCenter" in erase
    assert "originalPoints[i] - localCenter" in select
    assert "pointSpatialIndex.TryGetCellRange" in collect
    assert "GetCellHead" in collect
    assert "originalPoints.Length / 8" in collect
    assert "brushCandidates.Count == maximumCandidates" in collect
    assert "brushCandidates.Clear()" in collect
    assert "MaximumCellVisits = 1_024" in index_source
