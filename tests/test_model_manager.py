"""Unit tests for Local AI Model Manager and CAD IR generation (§32)."""
from __future__ import annotations
import pytest
import base64
import json
from contextlib import nullcontext
from scan2cad_recovery.model_manager import (
    ModelRegistry,
    ModelEntry,
    LlamaServerLifecycle,
    IntentInterpreter,
    HypothesisGenerator,
    CadIrGenerator,
    RepairLoop,
)
from scan2cad_recovery import model_manager
from scan2cad_recovery.gpu_scheduler import GPUScheduler
pytestmark = pytest.mark.gpu


def test_vision_query_sends_image_to_registered_ollama_model(monkeypatch):
    reg = ModelRegistry()
    requests = []
    monkeypatch.setattr(reg, "probe_ollama", lambda: {"online": True})
    monkeypatch.setattr(reg, "list_installed_ollama_models", lambda: ["qwen3.5:9b"])
    monkeypatch.setattr(reg, "get_ollama_model_digest", lambda _: "actual-model-digest")
    monkeypatch.setattr(GPUScheduler, "lease_vram", lambda *args, **kwargs: nullcontext("cpu"))

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, *_):
            return json.dumps({"response": '{"threads":["M10"]}'}).encode()

    def fake_urlopen(request, **_):
        requests.append(request)
        return Response()

    monkeypatch.setattr(model_manager, "safe_local_urlopen", fake_urlopen)
    image = b"real-image-bytes"

    result = reg.query_vision_with_metadata(
        image, "Read mechanical markings", model_id="qwen3.5-9b-smart-local"
    )

    assert result["response"] == '{"threads":["M10"]}'
    assert result["model_digest"] == "actual-model-digest"
    payload = json.loads(requests[0].data)
    assert payload["model"] == "qwen3.5:9b"
    assert payload["images"] == [base64.b64encode(image).decode("ascii")]


def test_vision_query_rejects_text_only_models_without_fallback(monkeypatch):
    reg = ModelRegistry()
    monkeypatch.setattr(reg, "probe_ollama", lambda: pytest.fail("runtime must not be called"))

    result = reg.query_vision_with_metadata(
        b"image", "Read markings", model_id="qwen2.5-coder-7b-local"
    )

    assert result["response"] == ""
    assert result["error"] == "MODEL_LACKS_VISION"
    assert result["fallback_used"] is False


def test_vision_query_rejects_registered_model_digest_mismatch(monkeypatch):
    reg = ModelRegistry()
    reg.models["qwen3.5-9b-smart-local"].sha256 = "e" * 64
    monkeypatch.setattr(reg, "probe_ollama", lambda: {"online": True})
    monkeypatch.setattr(reg, "list_installed_ollama_models", lambda: ["qwen3.5:9b"])
    monkeypatch.setattr(reg, "get_ollama_model_digest", lambda _: "a" * 64)
    monkeypatch.setattr(
        model_manager.urllib.request, "urlopen",
        lambda *args, **kwargs: pytest.fail("mismatched model must not run"),
    )

    result = reg.query_vision_with_metadata(
        b"image", "Read markings", model_id="qwen3.5-9b-smart-local"
    )

    assert result["error"] == "MODEL_DIGEST_MISMATCH"
    assert result["identity_verified"] is False
    assert result["fallback_used"] is False


def test_ollama_digest_comes_from_installed_model_tags(monkeypatch):
    reg = ModelRegistry()
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({"models": [{"name": "minicpm-v:8b", "digest": "sha256:abc123"}]}).encode()

    def fake_urlopen(request, **_):
        calls.append(request.full_url)
        return Response()

    monkeypatch.setattr(model_manager, "safe_local_urlopen", fake_urlopen)

    assert reg.get_ollama_model_digest("minicpm-v:8b") == "abc123"
    assert calls == ["http://127.0.0.1:11434/api/tags"]


def test_model_registry_defaults():
    reg = ModelRegistry()
    assert "qwen2.5-coder-7b-local" in reg.models
    assert "deterministic-rule-engine" in reg.models
    vision = reg.models["minicpm-v-8b-vision-local"]
    assert vision.model_path == "minicpm-v:8b"
    assert "VISION" in vision.capabilities
    model = reg.get_verified_model()
    assert model.verified is True
    assert model.context_size >= 8192


def test_llama_runtime_discovery_uses_portable_user_roots(tmp_path, monkeypatch):
    home = tmp_path / "arbitrary-user" / ".local-ai-hub"
    server = home / "state" / "runtime" / "llama.cpp-portable" / "bin" / "llama-server.exe"
    model = home / "state" / "models" / "llama.cpp" / "nvfp4.gguf"
    server.parent.mkdir(parents=True)
    model.parent.mkdir(parents=True)
    server.write_bytes(b"binary")
    model.write_bytes(b"model")

    monkeypatch.setenv("LOCAL_AI_HUB_HOME", str(home))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr("scan2cad_recovery.model_manager.shutil.which", lambda _: None)

    lifecycle = LlamaServerLifecycle(root=tmp_path / "portable-install")

    assert lifecycle.server_bin == server.resolve()
    assert lifecycle.model_path == model.resolve()


def test_intent_interpreter_plate():
    res = IntentInterpreter.interpret("Create an 80 by 40 mounting plate with 5mm thickness and four 5mm holes")
    assert res["family"] == "PLATE_FOUR_HOLES"
    assert res["parameters"]["length"] == 80.0
    assert res["parameters"]["width"] == 40.0
    assert res["parameters"]["thickness"] == 5.0
    assert res["confidence"] > 0.8


def test_intent_interpreter_sleeve():
    res = IntentInterpreter.interpret("Reconstruct an annular sleeve bushing with outer radius 15mm, bore 6mm, height 16mm")
    assert res["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert res["parameters"]["outer_radius"] == 15.0
    assert res["parameters"]["bore_radius"] == 6.0
    assert res["parameters"]["height"] == 16.0


def test_intent_interpreter_guard():
    res = IntentInterpreter.interpret("Design a non-contact clearance guard frame around the scanned obstacle")
    assert res["family"] == "DESIGN_AROUND_GUARD"
    assert "clearance_mm" in res["parameters"]


def test_hypothesis_generator():
    obs = [
        {"type": "DETECTED_FAMILY", "family": "PLATE_FOUR_HOLES", "confidence": 0.95, "details": {"length": 80}},
        {"type": "DETECTED_FAMILY", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "confidence": 0.7, "details": {"outer_radius": 15}},
    ]
    hyps = HypothesisGenerator.generate_hypotheses(obs)
    assert len(hyps) == 2
    assert hyps[0]["family"] == "PLATE_FOUR_HOLES"
    assert hyps[0]["confidence"] == 0.95


def test_hypothesis_generator_does_not_invent_family_without_observations():
    assert HypothesisGenerator.generate_hypotheses([]) == []
    assert HypothesisGenerator.generate_hypotheses([{"type": "UNRELATED"}]) == []


def test_hypothesis_generator_keeps_missing_confidence_unknown():
    hypotheses = HypothesisGenerator.generate_hypotheses([
        {"type": "DETECTED_FAMILY", "family": "PLATE_FOUR_HOLES", "details": {"length": 80}},
    ])

    assert len(hypotheses) == 1
    assert hypotheses[0]["confidence"] is None


def test_cad_ir_generator():
    ir_plate = CadIrGenerator.generate_ir("PLATE_FOUR_HOLES", {"length": 80, "width": 40, "thickness": 5, "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24})
    assert ir_plate["family"] == "PLATE_FOUR_HOLES"
    assert len(ir_plate["features"]) == 2
    assert ir_plate["result_feature_id"] == "holes"

    ir_sleeve = CadIrGenerator.generate_ir("COAXIAL_THROUGH_BORE_SLEEVE", {"outer_radius": 15, "bore_radius": 6, "height": 16})
    assert ir_sleeve["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert ir_sleeve["features"][0]["operation"] == "REVOLVE"


def test_repair_loop():
    # Hole pitch exceeding body size
    bad_params = {"length": 80.0, "width": 40.0, "thickness": 5.0, "hole_diameter": 5.0, "pitch_x": 85.0, "pitch_y": 24.0}
    repaired = RepairLoop.repair_parameters("PLATE_FOUR_HOLES", bad_params)
    assert repaired["valid"] is False
    assert len(repaired["corrections_made"]) > 0
    assert repaired["repaired_parameters"]["pitch_x"] < 80.0

    # Sleeve bore exceeding outer radius
    bad_sleeve = {"outer_radius": 10.0, "bore_radius": 12.0, "height": 15.0}
    repaired_s = RepairLoop.repair_parameters("COAXIAL_THROUGH_BORE_SLEEVE", bad_sleeve)
    assert repaired_s["repaired_parameters"]["bore_radius"] < repaired_s["repaired_parameters"]["outer_radius"]


def test_repair_loop_never_fills_missing_dimensions_from_defaults():
    incomplete = {"length": 80.0}

    repaired = RepairLoop.repair_parameters("PLATE_FOUR_HOLES", incomplete)

    assert repaired["status"] == "NEEDS_USER_INPUT"
    assert repaired["missing_parameters"] == [
        "width", "thickness", "hole_diameter", "pitch_x", "pitch_y",
    ]
    assert repaired["repaired_parameters"] == incomplete
    assert repaired["corrections_made"] == []


def test_repair_loop_rejects_unsupported_family_without_plate_fallback():
    repaired = RepairLoop.repair_parameters("UNKNOWN_FAMILY", {"length": 80.0})

    assert repaired["status"] == "UNSUPPORTED_FAMILY"
    assert repaired["repaired_parameters"] == {"length": 80.0}
    assert repaired["corrections_made"] == []


def test_model_registry_probe_and_query():
    reg = ModelRegistry()
    probe = reg.probe_ollama()
    assert isinstance(probe, dict)
    assert "online" in probe
    # Test query_llm with fast timeout; returns string (either response or empty fallback)
    resp = reg.query_llm("test", timeout=0.1)
    assert isinstance(resp, str)


def test_model_registry_import_verify_switch_benchmark(tmp_path):
    reg = ModelRegistry(root=tmp_path)
    # 1. Switch model
    switched = reg.switch_active_model("qwen2.5-coder-7b-local")
    assert reg.active_model_id == "qwen2.5-coder-7b-local"
    assert switched.model_id == "qwen2.5-coder-7b-local"

    with pytest.raises(KeyError):
        reg.switch_active_model("nonexistent-model")

    # 2. Benchmark model
    bench = reg.benchmark_model("deterministic-rule-engine")
    assert bench["success"] is False
    assert bench["measured"] is False
    assert bench["error_kind"] == "NON_LLM_RUNTIME"

    # 3. Import GGUF with SHA-256
    dummy_gguf = tmp_path / "test_model.gguf"
    dummy_gguf.write_bytes(b"GGUF_MAGIC_HEADER_TEST_1234567890")
    import hashlib
    expected_hash = hashlib.sha256(b"GGUF_MAGIC_HEADER_TEST_1234567890").hexdigest()

    # Mismatch should raise ValueError
    with pytest.raises(ValueError):
        reg.import_gguf(dummy_gguf, model_id="test-gguf", expected_sha256="deadbeef" * 8)

    # Valid import
    entry = reg.import_gguf(dummy_gguf, model_id="test-gguf", expected_sha256=expected_hash)
    assert entry.verified is True
    assert entry.sha256 == expected_hash
    assert "test-gguf" in reg.models

    # Hash verification
    assert reg.verify_model_hash("test-gguf", expected_hash) is True
    assert reg.verify_model_hash("test-gguf", "00" * 32) is False


def test_llama_server_health_probe_fails_closed_without_runtime(tmp_path):
    from scan2cad_recovery.model_manager import LlamaServerLifecycle
    server = LlamaServerLifecycle(root=tmp_path, port=0)
    health = server.probe_health(timeout=0.5)
    assert health["online"] is False


def test_intent_interpreter_parameter_edit():
    res = IntentInterpreter.interpret("zvětši průměr všech děr o 1 mm")
    assert res["family"] == "PLATE_FOUR_HOLES"
    assert res["parameters"]["hole_diameter"] == 6.0
    assert res["parameters"]["delta_applied_mm"] == 1.0
    assert res["confidence"] > 0.9

    res2 = IntentInterpreter.interpret("zmenši průměr děr o 0.5 mm")
    assert res2["family"] == "PLATE_FOUR_HOLES"
    assert res2["parameters"]["hole_diameter"] == 4.5
    assert res2["parameters"]["delta_applied_mm"] == -0.5


def test_vram_budget_uses_occupied_and_reserved_memory():
    from scan2cad_recovery.model_manager import VramBudget
    available = VramBudget(
        total_vram_mb=16384,
        gui_reserve_mb=2560,
        usable_budget_mb=13824,
        current_used_mb=1024,
        reserved_worker_mb=1024,
        device_name="test GPU",
    )
    assert available.can_fit_model(9500) is True
    assert available.can_fit_model(25000) is False

    occupied = VramBudget(
        total_vram_mb=16384,
        gui_reserve_mb=2560,
        usable_budget_mb=13824,
        current_used_mb=9000,
        reserved_worker_mb=1024,
        device_name="test GPU",
    )
    assert occupied.can_fit_model(9500) is False


def test_vram_hardware_probe_respects_current_usage(monkeypatch):
    from types import SimpleNamespace
    import torch
    import scan2cad_recovery.model_manager as model_manager

    monkeypatch.setattr(model_manager, "_query_nvml_memory_mb", lambda: None)
    monkeypatch.setattr(
        model_manager.subprocess, "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr="nvidia-smi unavailable"),
    )
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(model_manager, "cuda_is_usable", lambda _torch: True)
    monkeypatch.setattr(torch.cuda, "current_device", lambda: 0)
    monkeypatch.setattr(torch.cuda, "get_device_properties", lambda _index: SimpleNamespace(name="test GPU"))
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda _index: (15 * 1024**3, 16 * 1024**3))

    budget = model_manager.VramBudget.query_hardware()

    assert budget.total_vram_mb == 16384
    assert budget.current_used_mb == 1024
    assert budget.usable_budget_mb == 13824
    assert budget.can_fit_model(9500) is True


def test_16gb_model_registry_profiles():
    reg = ModelRegistry()
    assert "qwen2.5-coder-14b-local" in reg.models
    assert "qwen3.5-9b-smart-local" in reg.models
    assert "qwen3.5-9b-nvfp4-local" in reg.models
    m14b = reg.models["qwen2.5-coder-14b-local"]
    assert m14b.vram_mb == 9500
    assert m14b.context_size == 16384


def test_sequential_model_switching():
    reg = ModelRegistry()
    # Switching models triggers unload_active_model without error
    entry1 = reg.switch_active_model("qwen3.5-9b-nvfp4-local")
    assert entry1.model_id == "qwen3.5-9b-nvfp4-local"
    assert reg.active_model_id == "qwen3.5-9b-nvfp4-local"

    entry2 = reg.switch_active_model("qwen2.5-coder-7b-local")
    assert entry2.model_id == "qwen2.5-coder-7b-local"
    assert reg.active_model_id == "qwen2.5-coder-7b-local"


def test_dynamic_optimal_model_routing():
    from scan2cad_recovery.model_manager import VramBudget
    reg = ModelRegistry()

    # Mock installed models
    reg.list_installed_ollama_models = lambda: ["qwen3.5:9b-nvfp4:latest", "qwen2.5-coder:7b:latest"]

    # Reasoning task -> chooses qwen3.5-9b-nvfp4-local
    m_reason = reg.get_optimal_model(task_type="REASONING", vram_budget=VramBudget(usable_budget_mb=13743))
    assert m_reason.model_id == "qwen3.5-9b-nvfp4-local"

    # Coding task -> chooses qwen2.5-coder-7b-local
    m_code = reg.get_optimal_model(task_type="CAD_GENERATION", vram_budget=VramBudget(usable_budget_mb=13743))
    assert m_code.model_id == "qwen2.5-coder-7b-local"

    # When 14B model is also installed
    reg.list_installed_ollama_models = lambda: ["qwen3.5:9b-nvfp4:latest", "qwen2.5-coder:14b:latest"]
    m_14b = reg.get_optimal_model(task_type="CAD_GENERATION", vram_budget=VramBudget(usable_budget_mb=13743))
    assert m_14b.model_id == "qwen2.5-coder-14b-local"


def test_q4_kv_cache_and_nvfp4_support():
    from scan2cad_recovery.model_manager import VramBudget

    reg = ModelRegistry()
    assert "qwen3.5-4b-nvfp4-local" in reg.models
    assert "qwen3.5-9b-nvfp4-local" in reg.models
    assert "NVFP4_ACCELERATED" in reg.models["qwen3.5-4b-nvfp4-local"].capabilities
    assert "NVFP4_ACCELERATED" in reg.models["qwen3.5-9b-nvfp4-local"].capabilities

    # Fast intent chooses 4B NVFP4 if installed
    reg.list_installed_ollama_models = lambda: ["qwen3.5:4b-nvfp4:latest", "qwen3.5:9b-nvfp4:latest"]
    m_fast = reg.get_optimal_model(
        task_type="FAST_INTENT", vram_budget=VramBudget(usable_budget_mb=13743)
    )
    assert m_fast.model_id == "qwen3.5-4b-nvfp4-local"


def test_token_and_context_budget():
    from scan2cad_recovery.model_manager import LlamaServerLifecycle
    server = LlamaServerLifecycle()
    # Check default start parameters include Q4 KV cache
    import inspect
    sig = inspect.signature(server.start)
    assert sig.parameters["cache_type_k"].default == "q4_0"
    assert sig.parameters["cache_type_v"].default == "q4_0"
    assert sig.parameters["flash_attn"].default is True
    assert sig.parameters["ctx_size"].default >= 8192

    # Check query_llm default output budget (unbounded -1 or 16k+)
    reg = ModelRegistry()
    sig_q = inspect.signature(reg.query_llm)
    assert sig_q.parameters["num_predict"].default in (-1, 16384) or sig_q.parameters["num_predict"].default >= 16384
    sig_c = inspect.signature(server.query_completion)
    assert sig_c.parameters["max_tokens"].default in (-1, 16384) or sig_c.parameters["max_tokens"].default >= 16384


def test_t3_07_strict_routing_no_stealth_switch(monkeypatch):
    """S2C-307 / T3-07: Querying specific model_id must not route to different online runtime."""
    import json
    import urllib.request
    from scan2cad_recovery.model_manager import ModelRegistry

    reg = ModelRegistry()
    llama_called = []
    ollama_called = []

    # Mock llama-server online
    monkeypatch.setattr(reg, "probe_llama_server", lambda *args, **kwargs: {"online": True, "status": "ok"})
    srv = reg.models.get("qwen2.5-coder-7b-gguf-cuda")
    class MockLlamaServer:
        def query_completion(self, prompt, **kwargs):
            llama_called.append(prompt)
            return "llama-response"
        def probe_model_identity(self, **kwargs):
            return {"online": True, "verified": True, "model_id": "qwen2.5-coder-7b-gguf-cuda"}
    monkeypatch.setattr("scan2cad_recovery.model_manager.get_llama_server", lambda root=None: MockLlamaServer())

    # Mock Ollama online
    monkeypatch.setattr(reg, "probe_ollama", lambda *args, **kwargs: {"online": True, "version": "0.5.0"})

    class MockOllamaResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"response": "ollama-response"}).encode("utf-8")

    def mock_urlopen(req, *args, **kwargs):
        ollama_called.append(req.full_url)
        return MockOllamaResponse()

    monkeypatch.setattr(model_manager, "safe_local_urlopen", mock_urlopen)

    # 1. Query Ollama model specifically -> must go to Ollama, NOT llama-server
    meta = reg.query_llm_with_metadata("test prompt", model_id="qwen2.5-coder:7b", allow_fallback=False)
    assert meta["provider"] == "ollama"
    assert meta["response"] == "ollama-response"
    assert meta["fallback_used"] is False
    assert len(llama_called) == 0, "Llama-server must NOT be called when Ollama model was requested"
    assert len(ollama_called) > 0

    # 2. Query GGUF model -> must go to llama-server, NOT Ollama
    llama_called.clear()
    ollama_called.clear()
    meta_gguf = reg.query_llm_with_metadata("test prompt", model_id="qwen2.5-coder-7b-gguf-cuda", allow_fallback=False)
    assert meta_gguf["provider"] == "llama.cpp"
    assert meta_gguf["response"] == "llama-response"
    assert meta_gguf["fallback_used"] is False
    assert len(llama_called) == 1
    assert len(ollama_called) == 0

    # 3. When target runtime is offline and allow_fallback=False -> fail-closed
    monkeypatch.setattr(reg, "probe_ollama", lambda *args, **kwargs: {"online": False})
    meta_offline = reg.query_llm_with_metadata("test prompt", model_id="qwen2.5-coder:7b", allow_fallback=False)
    assert meta_offline["response"] == ""
    assert meta_offline["error"] is not None
    assert meta_offline["fallback_used"] is False

    # 4. When allow_fallback=True -> fallback allowed and explicit in metadata
    meta_fallback = reg.query_llm_with_metadata("test prompt", model_id="qwen2.5-coder:7b", allow_fallback=True)
    assert meta_fallback["response"] == "llama-response"
    assert meta_fallback["provider"] == "llama.cpp"
    assert meta_fallback["fallback_used"] is True


def test_t3_08_runtime_identity_handshake(monkeypatch):
    """S2C-308 / T3-08: Health alone does not verify model identity."""
    from scan2cad_recovery.model_manager import ModelRegistry

    reg = ModelRegistry()
    # Mock llama-server online, but hosting mistral-7b
    monkeypatch.setattr(reg, "probe_llama_server", lambda *args, **kwargs: {"online": True, "status": "ok"})
    class MockUnverifiedLlamaServer:
        host = "127.0.0.1"
        port = 8080
        def probe_health(self, **kwargs):
            return {"online": True, "status": "ok"}
        def probe_model_identity(self, **kwargs):
            return {"online": True, "verified": True, "model_id": "mistral-7b-instruct.gguf"}

    monkeypatch.setattr("scan2cad_recovery.model_manager.get_llama_server", lambda root=None: MockUnverifiedLlamaServer())
    monkeypatch.setattr(reg, "probe_ollama", lambda *args, **kwargs: {"online": False})

    # Should NOT claim qwen2.5-coder-7b-gguf-cuda!
    verified = reg.get_verified_model()
    assert verified.model_id != "qwen2.5-coder-7b-gguf-cuda"
    assert verified.model_id == "deterministic-rule-engine"

    # Endpoint ref reports actual model identity
    ref = reg.get_endpoint_ref("qwen2.5-coder-7b-gguf-cuda")
    assert ref.model_id == "mistral-7b-instruct.gguf"
    assert ref.health_status == "HEALTHY"


def test_t3_09_llamacpp_actual_benchmark(monkeypatch):
    """S2C-309 / T3-09: Llama.cpp benchmark performs actual execution or reports error correctly."""
    from scan2cad_recovery.model_manager import ModelRegistry

    reg = ModelRegistry()
    monkeypatch.setattr(reg, "probe_llama_server", lambda *args, **kwargs: {"online": True, "status": "ok"})
    class MockBenchmarkServer:
        def query_completion(self, prompt, **kwargs):
            return "Reconstructed sleeve cylinder inner 6 outer 15 height 16"

    monkeypatch.setattr("scan2cad_recovery.model_manager.get_llama_server", lambda root=None: MockBenchmarkServer())

    # Online benchmark -> measured == True with real latency and token stats
    bench = reg.benchmark_model("qwen2.5-coder-7b-gguf-cuda")
    assert bench["measured"] is True
    assert bench["success"] is True
    assert bench["latency_ms"] is not None
    assert bench["tokens_out"] > 0
    assert bench["tokens_per_second"] is not None
    assert bench["error_kind"] is None

    # Offline benchmark
    monkeypatch.setattr(reg, "probe_llama_server", lambda *args, **kwargs: {"online": False})
    bench_offline = reg.benchmark_model("qwen2.5-coder-7b-gguf-cuda")
    assert bench_offline["measured"] is False
    assert bench_offline["success"] is False
    assert bench_offline["error_kind"] == "RUNTIME_UNAVAILABLE"

    # Rule fallback benchmark
    bench_rule = reg.benchmark_model("deterministic-rule-engine")
    assert bench_rule["measured"] is False
    assert bench_rule["error_kind"] == "NON_LLM_RUNTIME"


@pytest.mark.parametrize(("backend", "expected_num_gpu"), [("cpu", 0), ("cuda", -1)])
def test_ollama_respects_gpu_admission(monkeypatch, backend, expected_num_gpu):
    import json
    import urllib.request
    from contextlib import contextmanager
    from scan2cad_recovery.gpu_scheduler import GPUScheduler
    from scan2cad_recovery.model_manager import ModelRegistry

    @contextmanager
    def admission_lease(required_vram_mb=1024):
        yield backend

    monkeypatch.setattr(GPUScheduler, "lease_vram", classmethod(lambda cls, required_vram_mb=1024: admission_lease()))
    monkeypatch.setattr(ModelRegistry, "probe_ollama", lambda self, *args, **kwargs: {"online": True})

    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return b'{"response":"ok"}'

    captured = {}
    def mock_urlopen(req, *args, **kwargs):
        captured.update(json.loads(req.data))
        return Response()

    monkeypatch.setattr(model_manager, "safe_local_urlopen", mock_urlopen)
    result = ModelRegistry().query_llm_with_metadata("prompt", model_id="qwen2.5-coder:7b")

    assert result["response"] == "ok"
    assert captured["options"]["num_gpu"] == expected_num_gpu


def test_llama_server_skips_request_when_gpu_admission_denied(monkeypatch):
    import urllib.request
    from contextlib import contextmanager
    from scan2cad_recovery.gpu_scheduler import GPUScheduler
    from scan2cad_recovery.model_manager import LlamaServerLifecycle

    @contextmanager
    def cpu_lease(required_vram_mb=1024):
        yield "cpu"

    monkeypatch.setattr(GPUScheduler, "lease_vram", classmethod(lambda cls, required_vram_mb=1024: cpu_lease()))
    monkeypatch.setattr("scan2cad_recovery.model_manager.cuda_is_usable", lambda: True)
    monkeypatch.setattr(model_manager, "safe_local_urlopen", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("request must be skipped")))

    server = object.__new__(LlamaServerLifecycle)
    server.host = "127.0.0.1"
    server.port = 8080
    assert server.query_completion("prompt") == ""


def test_llama_query_completion_rejects_non_string_content(monkeypatch):
    import json
    from contextlib import nullcontext
    from scan2cad_recovery.gpu_scheduler import GPUScheduler
    from scan2cad_recovery.model_manager import LlamaServerLifecycle

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"content": 42}}]}
            ).encode()

    monkeypatch.setattr(
        GPUScheduler,
        "lease_vram",
        classmethod(lambda cls, required_vram_mb=1024: nullcontext("cuda")),
    )
    monkeypatch.setattr(model_manager, "cuda_is_usable", lambda: False)
    monkeypatch.setattr(
        model_manager, "safe_local_urlopen", lambda *_args, **_kwargs: Response()
    )
    server = object.__new__(LlamaServerLifecycle)
    server.host = "127.0.0.1"
    server.port = 8080

    assert server.query_completion("prompt") == ""


def test_model_manifest_rejects_missing_digest(tmp_path):
    manifest = tmp_path / "models.json"
    manifest.write_text('{"models":{"broken":{}}}', encoding="utf-8")

    with pytest.raises(ValueError, match="MODEL_MANIFEST_INVALID_DIGEST"):
        ModelRegistry(root=tmp_path).load_manifest(manifest)




