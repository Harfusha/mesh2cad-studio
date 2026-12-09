import pytest

from scripts.fetch_and_generate_large_benchmark_suite import gen_stepped_shaft


def test_stepped_shaft_rejects_empty_stages() -> None:
    with pytest.raises(ValueError, match="at least one stage"):
        gen_stepped_shaft([])
