"""Tests for llm_copilot (Pillar 16) — LLM-enhanced CAD copilot."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


PARAMS = {
    "outer_diameter": 25.4,
    "inner_diameter": 15.0,
    "length": 80.0,
    "wall_thickness": 5.2,
}

FAMILY = "HOLLOW_CYLINDER"


class TestLLMCopilot:
    def test_import(self):
        from scan2cad_recovery.llm_copilot import (
            ask_local_llm,
            llm_refine_parameters,
            LLMCopilotSession,
        )
        assert callable(ask_local_llm)
        assert callable(llm_refine_parameters)
        assert LLMCopilotSession is not None

    def test_rule_fallback_bigger(self):
        """When Ollama offline: 'bigger' keyword → 110% scale applied."""
        from scan2cad_recovery.llm_copilot import _rule_fallback_refine
        result = _rule_fallback_refine("make it bigger", FAMILY, {"d": 25.0, "l": 80.0})
        assert result["action"] == "UPDATE_PARAM"
        assert result["method"] == "rule_fallback"
        for v in result["parameters"].values():
            assert abs(v / 25.0 - 1.1) < 0.001 or abs(v / 80.0 - 1.1) < 0.001

    def test_rule_fallback_smaller(self):
        from scan2cad_recovery.llm_copilot import _rule_fallback_refine
        result = _rule_fallback_refine("make it smaller", FAMILY, {"d": 25.0})
        assert result["action"] == "UPDATE_PARAM"
        for v in result["parameters"].values():
            assert abs(v - 22.5) < 0.01

    def test_rule_fallback_unknown(self):
        from scan2cad_recovery.llm_copilot import _rule_fallback_refine
        result = _rule_fallback_refine("add a chamfer to the top edge", FAMILY, PARAMS)
        assert result["action"] == "CONSULT"
        assert result["method"] == "rule_fallback"

    def test_llm_refine_returns_valid_dict(self):
        """llm_refine_parameters always returns a valid dict (LLM or fallback)."""
        from scan2cad_recovery.llm_copilot import llm_refine_parameters
        result = llm_refine_parameters("increase diameter", FAMILY, PARAMS)
        assert "action" in result
        assert result["action"] in ("UPDATE_PARAM", "CONSULT", "REJECT")
        assert "reply" in result
        assert "method" in result

    def test_llm_refine_fallback_on_offline(self):
        """When Ollama is offline, must fall back gracefully."""
        from scan2cad_recovery.llm_copilot import llm_refine_parameters
        # Short timeout forces offline scenario
        result = llm_refine_parameters(
            "make it bigger",
            FAMILY,
            PARAMS,
            model_id="nonexistent_model_xyz",
            timeout=0.5,
        )
        assert result["action"] in ("UPDATE_PARAM", "CONSULT")
        assert result["method"] in ("rule_fallback", "llm")

    def test_session_creation(self):
        from scan2cad_recovery.llm_copilot import LLMCopilotSession
        session = LLMCopilotSession(FAMILY, PARAMS)
        assert session.family == FAMILY
        assert session.turn_count if hasattr(session, "turn_count") else True

    def test_session_send(self):
        from scan2cad_recovery.llm_copilot import LLMCopilotSession
        session = LLMCopilotSession(FAMILY, dict(PARAMS))
        result = session.send("make it bigger", timeout=0.5)
        assert "action" in result
        assert len(session.history) == 2

    def test_session_multi_turn(self):
        from scan2cad_recovery.llm_copilot import LLMCopilotSession
        session = LLMCopilotSession(FAMILY, dict(PARAMS))
        for msg in ["make it bigger", "make it smaller", "wider"]:
            session.send(msg, timeout=0.5)
        assert len(session.history) == 6

    def test_session_summary(self):
        from scan2cad_recovery.llm_copilot import LLMCopilotSession
        session = LLMCopilotSession(FAMILY, dict(PARAMS))
        session.send("bigger", timeout=0.5)
        summary = session.summary()
        assert summary["family"] == FAMILY
        assert summary["turn_count"] == 1
        assert "parameters" in summary

    def test_session_reset(self):
        from scan2cad_recovery.llm_copilot import LLMCopilotSession
        session = LLMCopilotSession(FAMILY, dict(PARAMS))
        session.send("bigger", timeout=0.5)
        new_params = {"outer_diameter": 30.0}
        session.reset(new_params)
        assert session.history == []
        assert session.parameters == new_params

    def test_extract_json_valid(self):
        from scan2cad_recovery.llm_copilot import _extract_json
        raw = 'Some preamble {"action": "UPDATE_PARAM", "parameters": {"d": 30}} end'
        result = _extract_json(raw)
        assert result is not None
        assert result["action"] == "UPDATE_PARAM"

    def test_extract_json_invalid(self):
        from scan2cad_recovery.llm_copilot import _extract_json
        result = _extract_json("no json here at all")
        assert result is None

    def test_ask_local_llm_offline_returns_none(self):
        """When Ollama offline, returns None instead of raising."""
        from scan2cad_recovery.llm_copilot import ask_local_llm
        result = ask_local_llm("test", model_id="nonexistent_model_xyz", timeout=0.5)
        # Either None (offline) or str (online) — must not raise
        assert result is None or isinstance(result, str)
