from pathlib import Path
from typing import Any

import pytest
pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "asset_ids",
    [
        [],
        ["scan-1"],
        [f"scan-{index}" for index in range(9)],
        ["scan-1", "scan-1"],
    ],
)
def test_multiscan_api_rejects_counts_outside_two_to_eight_or_duplicate_assets(
    fixture_client: tuple[Any, Path], asset_ids: list[str]
) -> None:
    client, _root = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Scan count guard"}).json()
    response = client.post(
        f"/api/v1/projects/{project['id']}/multiscan/propose",
        json={"expected_revision": 0, "asset_ids": asset_ids},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "MULTISCAN_REQUIRES_2_TO_8_UNIQUE_SCANS"
    assert client.get(f"/api/v1/projects/{project['id']}").json()["revision"] == 0
