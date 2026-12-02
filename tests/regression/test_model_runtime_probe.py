import json
import io
import threading
import pytest

from scan2cad_recovery.model_manager import ModelRegistry, VramBudget
from scan2cad_recovery.model_manager import LlamaServerLifecycle


def test_live_llama_server_is_not_reported_as_a_measured_benchmark(tmp_path, monkeypatch):
    registry = ModelRegistry(root=tmp_path)
    monkeypatch.setattr(
        registry,
        "probe_llama_server",
        lambda **_: {"online": True, "status": "ok"},
    )

    result = registry.benchmark_model("qwen2.5-coder-7b-gguf-cuda")

    assert result["availability"] is True
    assert result["measured"] is False
    assert result["success"] is False
    assert result["latency_ms"] is None
    assert result["error_kind"] == "RUNTIME_BENCHMARK_UNAVAILABLE"


def test_rule_fallback_is_available_but_never_an_llm_benchmark(tmp_path):
    result = ModelRegistry(root=tmp_path).benchmark_model("deterministic-rule-engine")

    assert result["availability"] is True
    assert result["measured"] is False
    assert result["success"] is False
    assert result["result_valid"] is False
    assert result["error_kind"] == "NON_LLM_RUNTIME"


def test_ollama_benchmark_requires_installed_model(tmp_path, monkeypatch):
    registry = ModelRegistry(root=tmp_path)
    monkeypatch.setattr(registry, "probe_ollama", lambda **_: {"online": True})
    monkeypatch.setattr(registry, "list_installed_ollama_models", lambda **_: [])

    result = registry.benchmark_model("qwen2.5-coder-7b-local")

    assert result["availability"] is False
    assert result["measured"] is False
    assert result["success"] is False
    assert result["error_kind"] == "MODEL_NOT_INSTALLED"


def test_ollama_benchmark_reports_runtime_measurements_only_after_response(
    tmp_path, monkeypatch
):
    registry = ModelRegistry(root=tmp_path)
    monkeypatch.setattr(registry, "probe_ollama", lambda **_: {"online": True})
    monkeypatch.setattr(
        registry,
        "list_installed_ollama_models",
        lambda **_: ["qwen2.5-coder:7b"],
    )

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps(
                {
                    "response": "{\"ok\":true}",
                    "prompt_eval_count": 21,
                    "eval_count": 8,
                    "eval_duration": 2_000_000_000,
                }
            ).encode()

    monkeypatch.setattr(
        "scan2cad_recovery.model_manager.safe_local_urlopen",
        lambda *_args, **_kwargs: Response(),
    )

    result = registry.benchmark_model("qwen2.5-coder-7b-local")

    assert result["availability"] is True
    assert result["measured"] is True
    assert result["success"] is True
    assert result["tokens_in"] == 21
    assert result["tokens_out"] == 8
    assert result["tokens_per_second"] == 4.0


@pytest.mark.parametrize("response_text", ["   ", 42])
def test_ollama_benchmark_rejects_empty_or_non_text_response(
    tmp_path, monkeypatch, response_text
):
    registry = ModelRegistry(root=tmp_path)
    monkeypatch.setattr(registry, "probe_ollama", lambda **_: {"online": True})
    monkeypatch.setattr(
        registry,
        "list_installed_ollama_models",
        lambda **_: ["qwen2.5-coder:7b"],
    )

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({"response": response_text}).encode()

    monkeypatch.setattr(
        "scan2cad_recovery.model_manager.safe_local_urlopen",
        lambda *_args, **_kwargs: Response(),
    )

    result = registry.benchmark_model("qwen2.5-coder-7b-local")

    assert result["availability"] is True
    assert result["measured"] is False
    assert result["success"] is False
    assert result["result_valid"] is False
    assert result["response_length"] == 0
    assert result["error_kind"] == "INFERENCE_FAILED"


def test_vram_budget_accounts_for_current_and_reserved_workers():
    budget = VramBudget(
        total_vram_mb=16_000,
        gui_reserve_mb=2_000,
        usable_budget_mb=14_000,
        current_used_mb=10_000,
        reserved_worker_mb=3_000,
    )

    assert budget.can_fit_model(1_000) is True
    assert budget.can_fit_model(1_001) is False


class FakeProcess:
    def __init__(self, output=b""):
        self.stdout = io.BytesIO(output)
        self._terminated = False
        self._killed = False

    def poll(self):
        return 0 if self._terminated or self._killed else None

    def terminate(self):
        self._terminated = True

    def kill(self):
        self._killed = True

    def wait(self, timeout=None):
        return 0


def _runnable_lifecycle(tmp_path):
    lifecycle = LlamaServerLifecycle(root=tmp_path)
    lifecycle.server_bin = tmp_path / "llama-server.exe"
    lifecycle.model_path = tmp_path / "model.gguf"
    lifecycle.server_bin.write_bytes(b"runtime")
    lifecycle.model_path.write_bytes(b"model")
    return lifecycle


def test_llama_server_drains_and_rotates_bounded_logs(tmp_path, monkeypatch):
    lifecycle = _runnable_lifecycle(tmp_path)
    process = FakeProcess(b"x" * (LlamaServerLifecycle.MAX_LOG_BYTES + 200_000))
    monkeypatch.setattr(lifecycle, "_spawn_owned_server", lambda *_a, **_k: process)
    health_calls = iter([
        {"online": False},
        {"online": True, "status": "ok"},
    ])
    monkeypatch.setattr(lifecycle, "probe_health", lambda **_: next(health_calls))

    assert lifecycle.start(wait_online_s=1.0) is True
    lifecycle._output_thread.join(timeout=2.0)

    assert lifecycle.last_start_status == "OWN_PROCESS_HEALTHY"
    assert lifecycle.log_path.stat().st_size <= lifecycle.MAX_LOG_BYTES
    assert lifecycle.log_path.with_suffix(".log.1").exists()
    lifecycle.stop()
    assert lifecycle.last_start_status == "STOPPED"


def test_llama_server_init_timeout_stops_child(tmp_path, monkeypatch):
    lifecycle = _runnable_lifecycle(tmp_path)
    process = FakeProcess()
    monkeypatch.setattr(lifecycle, "_spawn_owned_server", lambda *_a, **_k: process)
    monkeypatch.setattr(lifecycle, "probe_health", lambda **_: {"online": False})

    assert lifecycle.start(wait_online_s=0.0) is False

    assert process._terminated is True
    assert lifecycle.process is None
    assert lifecycle.last_start_status == "START_TIMEOUT"


def test_llama_server_distinguishes_healthy_external_runtime(tmp_path, monkeypatch):
    lifecycle = _runnable_lifecycle(tmp_path)
    monkeypatch.setattr(
        lifecycle,
        "probe_health",
        lambda **_: {"online": True, "status": "ok"},
    )

    assert lifecycle.start() is True

    assert lifecycle.process is None
    assert lifecycle.owns_process is False
    assert lifecycle.last_start_status == "REMOTE_HEALTHY_NOT_OWNED"


def test_llama_server_cancellation_stops_child(tmp_path, monkeypatch):
    lifecycle = _runnable_lifecycle(tmp_path)
    process = FakeProcess()
    monkeypatch.setattr(lifecycle, "_spawn_owned_server", lambda *_a, **_k: process)
    monkeypatch.setattr(lifecycle, "probe_health", lambda **_: {"online": False})
    cancel = threading.Event()
    cancel.set()

    assert lifecycle.start(wait_online_s=1.0, cancel_event=cancel) is False

    assert process._terminated is True
    assert lifecycle.process is None
    assert lifecycle.last_start_status == "CANCELLED"


def test_llama_server_stop_cleans_up_if_process_exits_before_terminate(tmp_path):
    lifecycle = _runnable_lifecycle(tmp_path)

    class ExitedBetweenPollAndTerminate(FakeProcess):
        def __init__(self):
            super().__init__()
            self.poll_count = 0

        def poll(self):
            self.poll_count += 1
            return None if self.poll_count == 1 else 0

        def terminate(self):
            raise ProcessLookupError("process exited before terminate")

    process = ExitedBetweenPollAndTerminate()
    lifecycle.process = process
    lifecycle.owns_process = True
    lifecycle.last_start_status = "OWN_PROCESS_HEALTHY"

    lifecycle.stop()

    assert process.stdout.closed
    assert lifecycle.process is None
    assert lifecycle.owns_process is False
    assert lifecycle.last_start_status == "STOPPED"


def test_switching_owned_runtime_root_stops_previous_instance(tmp_path, monkeypatch):
    from scan2cad_recovery import model_manager
    monkeypatch.setattr(model_manager, "_LLAMA_SERVER_INSTANCE", None)
    first = model_manager.get_llama_server(tmp_path / "first")
    process = FakeProcess()
    first.process = process
    first.owns_process = True
    second = model_manager.get_llama_server(tmp_path / "second")
    assert process._terminated
    assert first.process is None
    assert second is not first
    model_manager.stop_owned_llama_server()
