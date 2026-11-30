from __future__ import annotations

import pytest
import json
from pathlib import Path

from scripts.build_audit_registry import (
    preserve_followup_audits,
    render_followup_status,
    update_followup_section,
)

pytestmark = pytest.mark.unit


def test_followup_registry_renders_findings_and_acceptance_gates():
    registry = {
        "followup_audits": [
            {
                "audit_id": "mesh2cad-studio-followup-2026-11-30",
                "overall_status": "OPEN_ACCEPTANCE_GATES",
                "source_sha256": "a" * 64,
                "reviewed_head": "f" * 40,
                "worktree_status": "dirty",
                "findings": [
                    {
                        "id": "RC10",
                        "status": "FIXED_LOCAL_API_TEST",
                        "evidence": "tests/test_cad_compiler.py::test_api_cad_compile_endpoint",
                    }
                ],
                "gates": [
                    {
                        "id": "CI",
                        "status": "OPEN",
                        "evidence": "No checks for the dirty candidate.",
                    }
                ],
            }
        ]
    }

    summary = "\n".join(render_followup_status(registry))

    assert "mesh2cad-studio-followup-2026-11-30" in summary
    assert "RC10" in summary and "FIXED_LOCAL_API_TEST" in summary
    assert "CI" in summary and "OPEN" in summary
    assert "f" * 40 in summary and "dirty" in summary


def test_registry_rebuild_preserves_followup_audits():
    parsed = {"findings": [], "requirements_a": []}
    existing = {"followup_audits": [{"audit_id": "followup"}]}

    assert preserve_followup_audits(parsed, existing) == {
        "findings": [],
        "requirements_a": [],
        "followup_audits": [{"audit_id": "followup"}],
    }


def test_followup_registry_covers_audit_ids_and_external_acceptance_gates():
    root = Path(__file__).resolve().parents[1]
    registry = json.loads(
        (root / "docs/AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.json").read_text(
            encoding="utf-8"
        )
    )
    audit = registry["followup_audits"][0]
    prior_ids = {item["id"] for item in audit["prior_findings"]}
    current_ids = {item["id"] for item in audit["findings"]}
    gate_ids = {item["id"] for item in audit["gates"]}

    assert prior_ids == {f"C{i:02d}" for i in range(1, 17)} | {
        f"Q-{i:02d}" for i in range(1, 13)
    }
    assert current_ids == (
        {f"RC{i:02d}" for i in range(1, 11)}
        | {f"R-{i:02d}" for i in range(1, 7)}
        | {f"UI-R{i:02d}" for i in range(1, 5)}
        | {f"VR-R{i:02d}" for i in range(1, 7)}
        | {f"R-Q{i:02d}" for i in range(1, 9)}
    )
    assert gate_ids == {"G-LOCAL-VERIFICATION", "G-CI", "G-QUEST", "G-PHYSICAL-METROLOGY", "G-GPU-RELEASE"}
    assert audit["overall_status"] == "OPEN_ACCEPTANCE_GATES"


def test_followup_section_replace_is_idempotent():
    registry = {
        "followup_audits": [
            {
                "audit_id": "followup",
                "overall_status": "OPEN",
                "source_sha256": "a" * 64,
                "reviewed_head": "f" * 40,
                "worktree_status": "dirty",
                "prior_findings": [],
                "findings": [],
                "gates": [],
            }
        ]
    }
    original = "# Registry\n\n## Follow-up audit `stale` — `CLOSED`\n\nold"

    first = update_followup_section(original, registry)
    second = update_followup_section(first, registry)

    assert first == second
    assert "## Follow-up audit `followup` — `OPEN`" in second
    assert "## Follow-up audit `stale`" not in second
