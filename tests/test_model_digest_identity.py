"""Unit tests for GGUF and local model SHA-256 digest identity verification (§32.1, §37.4, S2C-506-511)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import pytest

from scan2cad_recovery.model_manager import ModelRegistry, ModelEntry
from scan2cad_recovery import model_manager

pytestmark = pytest.mark.unit


def test_gguf_file_digest_verification_matching_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A registered GGUF file with matching SHA-256 is accepted and verified."""
    model_file = tmp_path / "test_model.gguf"
    content = b"GGUF_DUMMY_BINARY_DATA_FOR_SHA256_TEST"
    model_file.write_bytes(content)
    expected_sha = hashlib.sha256(content).hexdigest()

    reg = ModelRegistry(root=tmp_path)
    entry = ModelEntry(
        model_id="test-gguf-matching",
        runtime="llama.cpp",
        model_path=str(model_file),
        sha256=expected_sha,
        context_size=4096,
        capabilities=["TEXT"],
        verified=True,
    )
    reg.register(entry)

    assert reg.verify_model_hash("test-gguf-matching", expected_sha) is True

    # Mock server probe and completion
    monkeypatch.setattr(reg, "probe_llama_server", lambda *args, **kwargs: {"online": True, "status": "ok"})
    srv_mock = type("MockSrv", (), {
        "probe_model_identity": lambda self, timeout=2.0: {"online": True, "verified": True, "model_id": "test_model.gguf"},
        "query_completion": lambda self, prompt, **kwargs: "mocked response",
    })()
    monkeypatch.setattr("scan2cad_recovery.model_manager.get_llama_server", lambda root: srv_mock)

    result = reg.query_llm_with_metadata("test prompt", model_id="test-gguf-matching")
    assert result["error"] is None
    assert result["identity_verified"] is True
    assert result["response"] == "mocked response"


def test_gguf_file_digest_mismatch_rejected(tmp_path: Path):
    """A registered GGUF file with mismatched SHA-256 is rejected before inference."""
    model_file = tmp_path / "corrupted_model.gguf"
    content = b"TAMPERED_OR_CORRUPTED_MODEL_PAYLOAD"
    model_file.write_bytes(content)
    actual_sha = hashlib.sha256(content).hexdigest()
    bogus_sha = "0000000000000000000000000000000000000000000000000000000000000000"

    reg = ModelRegistry(root=tmp_path)
    entry = ModelEntry(
        model_id="test-gguf-corrupted",
        runtime="llama.cpp",
        model_path=str(model_file),
        sha256=bogus_sha,
        context_size=4096,
        capabilities=["TEXT"],
        verified=True,
    )
    reg.register(entry)

    assert reg.verify_model_hash("test-gguf-corrupted", bogus_sha) is False
    assert reg.verify_model_hash("test-gguf-corrupted", actual_sha) is True

    result = reg.query_llm_with_metadata("test prompt", model_id="test-gguf-corrupted")
    assert result["error"] == "MODEL_DIGEST_MISMATCH"
    assert result["identity_verified"] is False
    assert result["response"] == ""


def test_gguf_file_missing_rejected(tmp_path: Path):
    """A registered GGUF file that is missing on disk returns MODEL_FILE_NOT_FOUND."""
    missing_file = tmp_path / "nonexistent.gguf"
    reg = ModelRegistry(root=tmp_path)
    entry = ModelEntry(
        model_id="test-gguf-missing",
        runtime="llama.cpp",
        model_path=str(missing_file),
        sha256="abc1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
        context_size=4096,
        capabilities=["TEXT"],
    )
    reg.register(entry)

    result = reg.query_llm_with_metadata("test prompt", model_id="test-gguf-missing")
    assert result["error"] == "MODEL_FILE_NOT_FOUND"
    assert result["identity_verified"] is False


def test_manifest_load_and_enforcement(tmp_path: Path):
    """Manifest JSON binds expected model digests and catches mismatches."""
    manifest_path = tmp_path / "model_manifest.json"
    dummy_gguf = tmp_path / "model.gguf"
    dummy_gguf.write_bytes(b"MODEL_WEIGHTS")
    real_hash = hashlib.sha256(b"MODEL_WEIGHTS").hexdigest()

    manifest_data = {
        "models": {
            "custom-planner": {"sha256": "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"},
            "valid-planner": {"sha256": real_hash},
        }
    }
    manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")

    reg = ModelRegistry(root=tmp_path, manifest_path=manifest_path)
    assert reg.manifest.get("custom-planner") == "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    assert reg.manifest.get("valid-planner") == real_hash

    # Register custom-planner pointing to dummy_gguf (hash mismatch with manifest)
    reg.register(ModelEntry(
        model_id="custom-planner",
        runtime="llama.cpp",
        model_path=str(dummy_gguf),
        context_size=4096,
    ))
    res = reg.query_llm_with_metadata("prompt", model_id="custom-planner")
    assert res["error"] == "MODEL_DIGEST_MISMATCH"


def test_ollama_digest_mismatch_rejected(monkeypatch: pytest.MonkeyPatch):
    """When Ollama returns a model digest different from registered manifest, request is rejected."""
    reg = ModelRegistry()
    entry = ModelEntry(
        model_id="secure-ollama-model",
        runtime="ollama",
        model_path="secure-ollama-model:latest",
        sha256="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        context_size=8192,
        verified=True,
    )
    reg.register(entry)

    monkeypatch.setattr(reg, "probe_ollama", lambda *args, **kwargs: {"online": True})
    monkeypatch.setattr(reg, "get_ollama_model_digest", lambda model_name: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")

    result = reg.query_llm_with_metadata("test prompt", model_id="secure-ollama-model")
    assert result["error"] == "MODEL_DIGEST_MISMATCH"
    assert result["identity_verified"] is False


def test_ollama_missing_digest_fails_closed_even_when_fallback_allowed(monkeypatch: pytest.MonkeyPatch):
    reg = ModelRegistry()
    reg.register(ModelEntry(
        model_id="pinned-ollama-model",
        runtime="ollama",
        model_path="pinned-ollama-model:latest",
        sha256="a" * 64,
        context_size=8192,
        verified=True,
    ))
    monkeypatch.setattr(reg, "probe_ollama", lambda **kwargs: {"online": True})
    monkeypatch.setattr(reg, "get_ollama_model_digest", lambda _: None)
    monkeypatch.setattr(reg, "probe_llama_server", lambda **kwargs: pytest.fail("pinned identity must not fall back"))
    monkeypatch.setattr(
        model_manager.urllib.request, "urlopen",
        lambda *args, **kwargs: pytest.fail("unverified model must not run"),
    )

    result = reg.query_llm_with_metadata(
        "test prompt", model_id="pinned-ollama-model", allow_fallback=True
    )

    assert result["error"] == "MODEL_IDENTITY_UNVERIFIED"
    assert result["identity_verified"] is False
    assert result["fallback_used"] is False


def test_endpoint_ref_marks_missing_pinned_ollama_digest_unverified(monkeypatch: pytest.MonkeyPatch):
    reg = ModelRegistry()
    reg.register(ModelEntry(
        model_id="pinned-ollama-model",
        runtime="ollama",
        model_path="pinned-ollama-model:latest",
        sha256="a" * 64,
        context_size=8192,
        verified=True,
    ))
    monkeypatch.setattr(reg, "probe_ollama", lambda **kwargs: {"online": True})
    monkeypatch.setattr(reg, "list_installed_ollama_models", lambda **kwargs: ["pinned-ollama-model:latest"])
    monkeypatch.setattr(reg, "get_ollama_model_digest", lambda _: None)

    ref = reg.get_endpoint_ref("pinned-ollama-model")

    assert ref.health_status == "MODEL_IDENTITY_UNVERIFIED"
    assert ref.error_kind == "MODEL_IDENTITY_UNVERIFIED"
    assert ref.identity_verified_at is None
    assert ref.model_digest is None


def test_endpoint_ref_reports_actual_matching_ollama_digest(monkeypatch: pytest.MonkeyPatch):
    expected = "a" * 64
    reg = ModelRegistry()
    reg.register(ModelEntry(
        model_id="pinned-ollama-model",
        runtime="ollama",
        model_path="pinned-ollama-model:latest",
        sha256=expected,
        context_size=8192,
        verified=True,
    ))
    monkeypatch.setattr(reg, "probe_ollama", lambda **kwargs: {"online": True})
    monkeypatch.setattr(reg, "list_installed_ollama_models", lambda **kwargs: ["pinned-ollama-model:latest"])
    monkeypatch.setattr(reg, "get_ollama_model_digest", lambda _: expected)

    ref = reg.get_endpoint_ref("pinned-ollama-model")

    assert ref.health_status == "HEALTHY"
    assert ref.error_kind is None
    assert ref.identity_verified_at is not None
    assert ref.model_digest == expected


def test_get_endpoint_ref_reports_digest_mismatch(tmp_path: Path):
    """get_endpoint_ref marks MODEL_DIGEST_MISMATCH when file hash does not match."""
    model_file = tmp_path / "broken.gguf"
    model_file.write_bytes(b"SOME_DATA")
    reg = ModelRegistry(root=tmp_path)
    entry = ModelEntry(
        model_id="test-broken-ref",
        runtime="llama.cpp",
        model_path=str(model_file),
        sha256="badhash123",
        context_size=4096,
    )
    reg.register(entry)

    ref = reg.get_endpoint_ref("test-broken-ref")
    assert ref.error_kind == "MODEL_DIGEST_MISMATCH"
    assert ref.health_status == "MODEL_DIGEST_MISMATCH"
    assert ref.identity_verified_at is None
