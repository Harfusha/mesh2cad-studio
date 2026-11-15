"""Reproduction and regression tests for AI model identity verification and routing (§S2C-410, §S2C-411, §S2C-412)."""
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
from scan2cad_recovery import model_manager
pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_r16_llama_server_model_mismatch_fails_closed(monkeypatch):
    """R-16 (§S2C-410, §S2C-412): When llama-server serves Mistral or another model,
    strict request for Qwen must return MODEL_IDENTITY_MISMATCH without pretending Qwen answered.
    """
    registry = model_manager.ModelRegistry()

    # Mock llama-server health online
    monkeypatch.setattr(registry, "probe_llama_server", lambda: {"online": True, "status": "ok"})

    srv = model_manager.get_llama_server()
    # Mock probe_model_identity returning Mistral 7B instead of Qwen 2.5 Coder
    monkeypatch.setattr(srv, "probe_model_identity", lambda timeout=1.0: {
        "online": True,
        "verified": True,
        "model_id": "mistral-7b-instruct-v0.3",
        "model_path": "/models/mistral-7b-instruct-v0.3.gguf",
        "runtime": "llama.cpp",
    })

    # Call query_llm_with_metadata requesting qwen2.5-coder-7b-gguf-cuda
    res = registry.query_llm_with_metadata(
        prompt="Write Python code",
        model_id="qwen2.5-coder-7b-gguf-cuda",
        allow_fallback=False,
    )

    # In buggy code, it called completion without checking identity and returned model_id="qwen2.5-coder-7b-gguf-cuda"
    assert res.get("error") == "MODEL_IDENTITY_MISMATCH" or res.get("identity_verified") is False, (
        f"Must report MODEL_IDENTITY_MISMATCH when runtime model is Mistral but Qwen requested; got {res}"
    )
    assert res.get("actual_model_id") == "mistral-7b-instruct-v0.3"
    assert res.get("requested_model_id") == "qwen2.5-coder-7b-gguf-cuda"


def test_r17_ollama_daemon_online_without_model_not_verified(monkeypatch):
    """R-17 (§S2C-411): Ollama daemon is online but requested model is NOT installed."""
    registry = model_manager.ModelRegistry()

    # Ollama is online (/api/version responds)
    monkeypatch.setattr(registry, "probe_ollama", lambda: {"online": True, "status": "ok"})
    # But list_installed_ollama_models returns empty or other models (not qwen2.5-coder:7b)
    monkeypatch.setattr(registry, "list_installed_ollama_models", lambda: ["llama3:latest", "phi3:latest"])

    endpoint_ref = registry.get_endpoint_ref("ollama", model_name="qwen2.5-coder:7b")
    assert endpoint_ref.identity_verified_at is None, (
        "identity_verified_at must be None when requested model is not installed in Ollama"
    )
    assert endpoint_ref.health_status == "MODEL_NOT_INSTALLED" or endpoint_ref.error_kind == "MODEL_NOT_INSTALLED"


def test_get_verified_model_rejects_arbitrary_coder_name(monkeypatch):
    """S2C-410: get_verified_model must not accept any model that happens to contain 'coder' or 'qwen'."""
    registry = model_manager.ModelRegistry()
    monkeypatch.setattr(registry, "probe_llama_server", lambda: {"online": True, "status": "ok"})

    srv = model_manager.get_llama_server()
    # A totally different model with substring 'coder', e.g. 'starcoder-1b'
    monkeypatch.setattr(srv, "probe_model_identity", lambda timeout=1.0: {
        "online": True,
        "verified": True,
        "model_id": "starcoder-1b-unsupported",
        "runtime": "llama.cpp",
    })
    # Ollama offline
    monkeypatch.setattr(registry, "probe_ollama", lambda: {"online": False})

    verified = registry.get_verified_model()
    # It must NOT return qwen2.5-coder-7b-gguf-cuda for starcoder-1b-unsupported!
    assert verified.model_id != "qwen2.5-coder-7b-gguf-cuda", (
        "get_verified_model must not map arbitrary 'starcoder' to qwen2.5-coder-7b-gguf-cuda"
    )


@pytest.mark.parametrize("served", [
    {"verified": False, "model_id": None},
    {"verified": True, "model_id": ""},
    {"verified": True, "model_id": "qwen2.5-coder-14b-instruct-q4_k_m.gguf"},
    {"verified": True, "model_id": "qwen3-coder-7b.gguf"},
])
def test_audit5_llama_identity_requires_exact_verified_match(monkeypatch, served):
    registry = model_manager.ModelRegistry()
    monkeypatch.setattr(registry, "probe_llama_server", lambda: {"online": True, "status": "ok"})

    class FakeLlama:
        def probe_model_identity(self, **kwargs):
            return served
        def query_completion(self, *args, **kwargs):
            raise AssertionError("No inference allowed for unverified/mismatched model")
    monkeypatch.setattr(model_manager, "get_llama_server", lambda root=None: FakeLlama())
    result = registry.query_llm_with_metadata(
        "CAD geometry query", model_id="qwen2.5-coder-7b-gguf-cuda",
        allow_fallback=False,
    )
    assert result["response"] == ""
    assert result["identity_verified"] is False
    assert result["error"] in ("MODEL_IDENTITY_UNVERIFIED", "MODEL_IDENTITY_MISMATCH")
