from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_ply_upload_benchmark_rebuilds_preoptimization_functions() -> None:
    from scripts.benchmark_ply_http_upload import original_functions

    read_with_metadata, intake_counts = original_functions()

    assert callable(read_with_metadata)
    assert callable(intake_counts)
