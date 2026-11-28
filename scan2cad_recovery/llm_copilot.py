"""LLM-powered CAD copilot extension (Pillar 16).

Augments cad_copilot.CadCopilot with:
- Local Ollama LLM-backed parameter refinement (ask_local_llm).
- JSON-schema-driven structured output parsing.
- Graceful rule-based fallback when Ollama is unavailable.
- MRO-aware multi-turn conversation state.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .model_manager import ModelRegistry


# ---------------------------------------------------------------------------
# System prompt for structured CAD parameter extraction
# ---------------------------------------------------------------------------
_SYSTEM_PROMPT = (
    "You are an expert offline CAD engineering assistant. "
    "Given a geometry family and current parameters in JSON, analyse the user request "
    "and return ONLY a valid JSON object with keys:\n"
    "  'action': one of 'UPDATE_PARAM' | 'CONSULT' | 'REJECT',\n"
    "  'parameters': dict of updated parameter names→float values (empty if no change),\n"
    "  'reply': concise engineering explanation in the same language as the user request,\n"
    "  'confidence': float 0–1.\n"
    "Never output anything except the JSON object. No markdown fences."
)

_EXTRACT_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(raw: str) -> dict[str, Any] | None:
    m = _EXTRACT_JSON_RE.search(raw)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# ask_local_llm helper
# ---------------------------------------------------------------------------
def ask_local_llm(
    prompt: str,
    system: str = "",
    model_id: str = "qwen2.5-coder:7b",
    timeout: float = 30.0,
) -> str | None:
    """Query Ollama local LLM. Returns response text or None on failure.

    Uses ModelRegistry.query_llm() with allow_fallback=False so we get
    None instead of a heuristic string when Ollama is offline.
    """
    try:
        reg = ModelRegistry()
        return reg.query_llm(
            prompt=prompt,
            system=system,
            model_id=model_id,
            timeout=timeout,
            allow_fallback=False,
        )
    except Exception:
        return None


# ---------------------------------------------------------------------------
# LLM-powered parameter refinement
# ---------------------------------------------------------------------------
def llm_refine_parameters(
    user_message: str,
    family: str,
    current_parameters: dict[str, Any],
    model_id: str = "qwen2.5-coder:7b",
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Refine CAD parameters using local LLM inference.

    Sends geometry family + parameters + user message to Ollama.
    Parses structured JSON response. Falls back to rule-based logic.

    Args:
        user_message: natural language instruction from user.
        family: mechanical family name (e.g. 'CYLINDRICAL_SHAFT').
        current_parameters: current parameter dict (name → value or {'value':…}).
        model_id: Ollama model to use.
        timeout: seconds before timeout and rule fallback.

    Returns:
        dict with 'action', 'parameters', 'reply', 'confidence', 'method'.
    """
    # Flatten parameter values for prompt
    flat_params: dict[str, float] = {}
    for k, v in current_parameters.items():
        if isinstance(v, dict) and "value" in v:
            flat_params[k] = float(v["value"])
        elif isinstance(v, (int, float)):
            flat_params[k] = float(v)

    prompt = (
        f"Family: {family}\n"
        f"Current parameters: {json.dumps(flat_params, ensure_ascii=False)}\n"
        f"User request: {user_message}\n\n"
        "Respond with the JSON object as instructed."
    )

    raw = ask_local_llm(
        prompt, system=_SYSTEM_PROMPT, model_id=model_id, timeout=timeout
    )

    if raw:
        parsed = _extract_json(raw)
        if parsed and "action" in parsed:
            parsed.setdefault("method", "llm")
            parsed.setdefault("confidence", 0.8)
            return parsed

    # Rule-based fallback
    return _rule_fallback_refine(user_message, family, flat_params)


def _rule_fallback_refine(
    user_message: str,
    family: str,
    flat_params: dict[str, float],
) -> dict[str, Any]:
    """Simple keyword-driven fallback when LLM unavailable."""
    low = user_message.lower()
    updated: dict[str, float] = {}

    # Scale keywords
    for kw, factor in [
        ("bigger", 1.1),
        ("larger", 1.1),
        ("smaller", 0.9),
        ("wider", 1.1),
        ("tighter", 0.9),
    ]:
        if kw in low:
            updated = {k: round(v * factor, 4) for k, v in flat_params.items()}
            return {
                "action": "UPDATE_PARAM",
                "parameters": updated,
                "reply": f"Applied {factor:.0%} scaling to all parameters (rule-based, Ollama unavailable).",
                "confidence": 0.4,
                "method": "rule_fallback",
            }

    return {
        "action": "CONSULT",
        "parameters": {},
        "reply": "Ollama unavailable; cannot parse request. Please rephrase or check model status.",
        "confidence": 0.0,
        "method": "rule_fallback",
    }


# ---------------------------------------------------------------------------
# Multi-turn conversation state
# ---------------------------------------------------------------------------
class LLMCopilotSession:
    """Stateful multi-turn LLM-backed CAD parameter refinement session.

    Maintains conversation history and applies incremental parameter updates
    across multiple user messages.

    Args:
        family: mechanical part family.
        initial_parameters: starting parameter dict.
        model_id: Ollama model to use.
    """

    def __init__(
        self,
        family: str,
        initial_parameters: dict[str, Any],
        model_id: str = "qwen2.5-coder:7b",
    ) -> None:
        self.family = family
        self.parameters: dict[str, Any] = dict(initial_parameters)
        self.model_id = model_id
        self.history: list[dict[str, str]] = []

    def send(self, user_message: str, timeout: float = 25.0) -> dict[str, Any]:
        """Process one user turn. Returns refinement result and updates state.

        Args:
            user_message: user's natural language instruction.
            timeout: LLM timeout.

        Returns:
            dict with 'action', 'parameters', 'reply', 'confidence', 'method'.
        """
        result = llm_refine_parameters(
            user_message=user_message,
            family=self.family,
            current_parameters=self.parameters,
            model_id=self.model_id,
            timeout=timeout,
        )

        # Apply parameter updates
        if result.get("action") == "UPDATE_PARAM":
            for k, v in result.get("parameters", {}).items():
                if k in self.parameters:
                    if isinstance(self.parameters[k], dict):
                        self.parameters[k]["value"] = v
                    else:
                        self.parameters[k] = v

        self.history.append({"role": "user", "content": user_message})
        self.history.append({"role": "assistant", "content": result.get("reply", "")})
        return result

    def reset(self, new_parameters: dict[str, Any] | None = None) -> None:
        """Reset session state."""
        self.history.clear()
        if new_parameters is not None:
            self.parameters = dict(new_parameters)

    def summary(self) -> dict[str, Any]:
        """Return current session summary."""
        return {
            "family": self.family,
            "parameters": self.parameters,
            "turn_count": len(self.history) // 2,
            "model_id": self.model_id,
        }
