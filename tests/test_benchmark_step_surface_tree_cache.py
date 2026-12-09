from __future__ import annotations

from scripts.benchmark_step_surface_tree_cache import benchmark


def test_identical_step_surface_baseline_reports_no_comparison() -> None:
    report = benchmark(repeats=1, baseline_ref="HEAD")

    assert report["status"] == "NO_COMPARISON_IDENTICAL_IMPLEMENTATIONS"
    assert report["baseline_commit"] == report["candidate_commit"]
    assert report["baseline_source_sha256"] == report["candidate_source_sha256"]
    assert report["baseline_ast_sha256"] == report[
        "candidate_ast_sha256"
    ]
    assert report["results"] == []
