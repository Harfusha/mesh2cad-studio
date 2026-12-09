"""Local AI and Model Manager integration for Scan2CAD Studio (§32).

Supports model registration, offline GGUF/llama.cpp and Ollama verification,
mechanical intent interpretation, hypothesis generation, and CAD IR synthesis.
"""

from __future__ import annotations
import atexit, base64, ctypes, hashlib, json, math, os, re, shutil, subprocess, time, urllib.request, urllib.error
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path
import threading
from typing import TYPE_CHECKING, Any, BinaryIO, Literal
from .gpu_runtime import cuda_is_usable
from .network_policy import safe_local_urlopen

if TYPE_CHECKING:
    from .job_objects import JobObjectGuard


_nvml_lock = threading.Lock()
_nvml_initialized = False
_nvml_library = None
_nvml_device = None


def _query_nvml_memory_mb() -> tuple[int, int, str] | None:
    """Read GPU memory through NVML without spawning nvidia-smi."""
    global _nvml_initialized, _nvml_library, _nvml_device
    if os.name != "nt":
        return None
    try:
        with _nvml_lock:
            if not _nvml_initialized:
                _nvml_initialized = True
                library = ctypes.WinDLL("nvml.dll")
                if library.nvmlInit_v2() != 0:
                    return None
                count = ctypes.c_uint()
                if (
                    library.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0
                    or count.value == 0
                ):
                    return None
                device = ctypes.c_void_p()
                if library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(device)) != 0:
                    return None
                _nvml_library, _nvml_device = library, device
            if _nvml_library is None or _nvml_device is None:
                return None

            class MemoryInfo(ctypes.Structure):
                _fields_ = [
                    ("total", ctypes.c_ulonglong),
                    ("free", ctypes.c_ulonglong),
                    ("used", ctypes.c_ulonglong),
                ]

            memory = MemoryInfo()
            if (
                _nvml_library.nvmlDeviceGetMemoryInfo(
                    _nvml_device, ctypes.byref(memory)
                )
                != 0
            ):
                return None
            name = ctypes.create_string_buffer(96)
            if _nvml_library.nvmlDeviceGetName(_nvml_device, name, len(name)) != 0:
                return None
            mib = 1024 * 1024
            return (
                int(memory.total // mib),
                int(memory.used // mib),
                name.value.decode("utf-8", errors="replace"),
            )
    except Exception:
        return None


@dataclass
class ModelEntry:
    model_id: str
    runtime: Literal["llama.cpp", "ollama", "local-ai", "rule-fallback"]
    model_path: str = ""
    sha256: str = ""
    context_size: int = 8192
    capabilities: list[str] = field(
        default_factory=lambda: ["TEXT", "STRUCTURED_OUTPUT"]
    )
    verified: bool = False
    vram_mb: int = 0


@dataclass
class ModelEndpointRef:
    provider: Literal["llama.cpp", "ollama", "local-ai", "rule-fallback"]
    endpoint: str
    model_id: str
    model_digest: str | None = None
    capabilities: list[str] = field(
        default_factory=lambda: ["TEXT", "STRUCTURED_OUTPUT"]
    )
    health_status: str = "UNKNOWN"
    identity_verified_at: str | None = None
    context_size: int = 8192
    error_kind: str | None = None


def _identity_matches_requested_model(
    requested_id: str,
    entry: "ModelEntry | None",
    identity: dict[str, Any],
) -> bool:
    """Accept only verified exact registered names or exact GGUF filenames.

    Similar families/sizes (e.g. Qwen 7B vs 14B) are never interchangeable.
    Missing runtime identity is not evidence of a matching model.
    """
    if not identity.get("verified") or not identity.get("model_id"):
        return False
    observed = str(identity["model_id"]).strip().casefold()
    aliases = {str(requested_id).strip().casefold()}
    if entry is not None and entry.runtime == "llama.cpp":
        aliases.add(entry.model_id.casefold())
        if entry.model_path:
            model_name = Path(entry.model_path).name.casefold()
            aliases.add(model_name)
            aliases.add(Path(model_name).stem)
    return observed in aliases or Path(observed).name in aliases


@dataclass
class VramBudget:
    """NVIDIA CUDA VRAM Allocation and Hardware Budget (§32.3)."""

    total_vram_mb: int = 0
    gui_reserve_mb: int = 0
    usable_budget_mb: int = 0
    current_used_mb: int = 0
    reserved_worker_mb: int = 0
    device_name: str = "UNKNOWN"

    @classmethod
    def query_hardware(cls) -> VramBudget:
        """Query real GPU VRAM via NVML, nvidia-smi, then CUDA (§32.3)."""
        nvml = _query_nvml_memory_mb()
        if nvml is not None:
            total, used, name = nvml
            reserve = 2560
            return cls(
                total_vram_mb=total,
                gui_reserve_mb=reserve,
                usable_budget_mb=max(0, total - reserve),
                current_used_mb=used,
                device_name=name,
            )
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=memory.total,memory.used,name",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [
                    p.strip() for p in res.stdout.strip().split("\n")[0].split(",")
                ]
                if len(parts) >= 2:
                    total = int(parts[0])
                    used = int(parts[1])
                    name = parts[2] if len(parts) > 2 else "UNKNOWN"
                    reserve = 2560
                    usable = max(0, total - reserve)
                    return cls(
                        total_vram_mb=total,
                        gui_reserve_mb=reserve,
                        usable_budget_mb=usable,
                        current_used_mb=used,
                        device_name=name,
                    )
        except Exception:
            pass
        try:
            import torch

            if cuda_is_usable(torch):
                index = torch.cuda.current_device()
                props = torch.cuda.get_device_properties(index)
                free_bytes, total_bytes = torch.cuda.mem_get_info(index)
                total = int(total_bytes // (1024 * 1024))
                used = int((total_bytes - free_bytes) // (1024 * 1024))
                reserve = min(2560, total)
                return cls(
                    total_vram_mb=total,
                    gui_reserve_mb=reserve,
                    usable_budget_mb=max(0, total - reserve),
                    current_used_mb=used,
                    device_name=str(props.name),
                )
        except Exception:
            pass
        return cls()

    def can_fit_model(self, required_vram_mb: int) -> bool:
        """Check if model fits within the usable VRAM budget without OOM (§32.3)."""
        if required_vram_mb < 0:
            return False
        if self.total_vram_mb > 0:
            available = (
                self.total_vram_mb
                - self.current_used_mb
                - self.gui_reserve_mb
                - self.reserved_worker_mb
            )
        else:
            available = self.usable_budget_mb - self.reserved_worker_mb
        return required_vram_mb <= max(0, min(self.usable_budget_mb, available))


class LlamaServerLifecycle:
    """Manages local llama-server.exe process with NVIDIA CUDA hardware acceleration (§32.1)."""

    MAX_LOG_BYTES = 1_048_576
    LOG_BACKUPS = 2

    def __init__(
        self, root: Path | None = None, port: int = 8080, host: str = "127.0.0.1"
    ):
        self.root = root or Path.cwd()
        self.port = port
        self.host = host
        self.process: subprocess.Popen[bytes] | None = None
        log_dir = Path(
            os.environ.get("SCAN2CAD_LLAMA_LOG_DIR") or (self.root / "state" / "logs")
        )
        self.log_path = log_dir / "llama-server.log"
        self._log_lock = threading.Lock()
        self._output_thread: threading.Thread | None = None
        self._process_guard: JobObjectGuard | None = None
        self._lifecycle_lock = threading.RLock()
        self._atexit_registered = False
        self.owns_process = False
        self.last_start_status = "STOPPED"
        self.last_start_error: str | None = None
        self.server_bin = self._find_server_binary()
        self.model_path = self._find_default_model()

    def _drain_server_output(self, stream: BinaryIO) -> None:
        """Continuously drain combined stdout/stderr into a bounded rotating log."""
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                with self._log_lock:
                    try:
                        self.log_path.parent.mkdir(parents=True, exist_ok=True)
                        if self.log_path.is_symlink():
                            continue
                        if (
                            self.log_path.exists()
                            and self.log_path.stat().st_size + len(chunk)
                            > self.MAX_LOG_BYTES
                        ):
                            oldest = self.log_path.with_suffix(
                                self.log_path.suffix + ".2"
                            )
                            previous = self.log_path.with_suffix(
                                self.log_path.suffix + ".1"
                            )
                            oldest.unlink(missing_ok=True)
                            if previous.exists():
                                previous.replace(oldest)
                            self.log_path.replace(previous)
                        if len(chunk) > self.MAX_LOG_BYTES:
                            chunk = chunk[-self.MAX_LOG_BYTES :]
                        with self.log_path.open("ab") as log:
                            log.write(chunk)
                    except OSError:
                        # Logging must never stop pipe draining and deadlock the server.
                        continue
        except (OSError, ValueError):
            pass

    def _find_server_binary(self) -> Path | None:
        hub_home = Path(
            os.environ.get("LOCAL_AI_HUB_HOME") or (Path.home() / ".local-ai-hub")
        )
        local_app_data = Path(
            os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
        )
        runtime_dir = hub_home / "state" / "runtime"
        candidates = [
            self.root / "bin" / "llama-server" / "llama-server.exe",
            Path(shutil.which("llama-server") or ""),
            *sorted(runtime_dir.glob("llama.cpp-*/bin/llama-server.exe"), reverse=True),
            local_app_data
            / "Programs"
            / "Ollama"
            / "lib"
            / "ollama"
            / "llama-server.exe",
        ]
        for c in candidates:
            if c and c.is_file():
                return c.resolve()
        return None

    def _find_default_model(self) -> Path | None:
        hub_home = Path(
            os.environ.get("LOCAL_AI_HUB_HOME") or (Path.home() / ".local-ai-hub")
        )
        ollama_models = Path(
            os.environ.get("OLLAMA_MODELS") or (Path.home() / ".ollama" / "models")
        )
        repo_root = Path(__file__).resolve().parent.parent
        candidates = [
            self.root / "models" / "qwen2.5-coder-7b-instruct-q4_k_m.gguf",
            self.root / "models" / "planner-q4_k_m.gguf",
            hub_home / "state" / "models" / "llama.cpp" / "nvfp4.gguf",
            ollama_models
            / "blobs"
            / "sha256-60e05f2100071479f596b964f89f510f057ce397ea22f2833a0cfe029bfc2463",
            repo_root / "models" / "qwen2.5-coder-7b-instruct-q4_k_m.gguf",
            repo_root / "models" / "planner-q4_k_m.gguf",
        ]
        for m in candidates:
            if m and m.is_file():
                return m.resolve()
        return None

    def probe_health(self, timeout: float = 1.0) -> dict[str, Any]:
        """Check status of running llama-server on http://{host}:{port}/health."""
        try:
            req = urllib.request.Request(
                f"http://{self.host}:{self.port}/health",
                headers={"User-Agent": "Scan2Cad-Studio"},
            )
            with safe_local_urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
                return {
                    "online": True,
                    "status": data.get("status", "ok"),
                    "data": data,
                }
        except urllib.error.HTTPError as e:
            if e.code == 503:
                # 503 means server process is up but still loading model
                return {"online": True, "status": "loading", "error": "Loading model"}
            return {"online": False, "error": str(e)}
        except Exception as e:
            return {"online": False, "error": str(e)}

    def probe_model_identity(self, timeout: float = 1.0) -> dict[str, Any]:
        """Query runtime model identity from /props or /v1/models (§32.1, S2C-308)."""
        health = self.probe_health(timeout=timeout)
        if not health.get("online") or health.get("status") != "ok":
            return {
                "online": False,
                "verified": False,
                "model_id": None,
                "error": health.get("error", "OFFLINE"),
            }
        model_id = None
        model_path = None
        try:
            req = urllib.request.Request(
                f"http://{self.host}:{self.port}/v1/models",
                headers={"User-Agent": "Scan2Cad-Studio"},
            )
            with safe_local_urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
                models = data.get("data", [])
                if models and isinstance(models, list) and isinstance(models[0], dict):
                    model_id = models[0].get("id")
        except Exception:
            pass
        if not model_id:
            try:
                req = urllib.request.Request(
                    f"http://{self.host}:{self.port}/props",
                    headers={"User-Agent": "Scan2Cad-Studio"},
                )
                with safe_local_urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode())
                    model_path = data.get("model_path") or data.get(
                        "default_generation_settings", {}
                    ).get("model")
                    if model_path:
                        model_id = Path(model_path).stem
            except Exception:
                pass
        if not model_id and self.owns_process and self.model_path:
            model_id = self.model_path.stem
            model_path = str(self.model_path)

        verified = bool(model_id)
        return {
            "online": True,
            "verified": verified,
            "model_id": model_id,
            "model_path": model_path,
            "runtime": "llama.cpp",
        }

    def start(
        self,
        ngl: int = 99,
        ctx_size: int = 8192,
        cache_type_k: str = "q4_0",
        cache_type_v: str = "q4_0",
        flash_attn: bool = True,
        wait_online_s: float = 15.0,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        """Serialize startup and cancellation for the owned local runtime."""
        with self._lifecycle_lock:
            return self._start_locked(
                ngl, ctx_size, cache_type_k, cache_type_v, flash_attn, wait_online_s, cancel_event
            )

    def _start_locked(
        self,
        ngl: int,
        ctx_size: int,
        cache_type_k: str,
        cache_type_v: str,
        flash_attn: bool,
        wait_online_s: float,
        cancel_event: threading.Event | None,
    ) -> bool:
        if not math.isfinite(wait_online_s) or wait_online_s < 0:
            self.last_start_status = "INVALID_TIMEOUT"
            self.last_start_error = "INVALID_TIMEOUT"
            return False
        health = self.probe_health(timeout=1.0)
        if health.get("online") and health.get("status") == "ok":
            self.owns_process = bool(
                self.process is not None and self.process.poll() is None
            )
            self.last_start_status = (
                "OWN_PROCESS_HEALTHY"
                if self.owns_process
                else "REMOTE_HEALTHY_NOT_OWNED"
            )
            self.last_start_error = None
            return True
        if self.process is not None and self.process.poll() is None:
            self.last_start_status = "OWN_PROCESS_LOADING"
            self.last_start_error = None
        else:
            if self.process is not None:
                self.stop()
                if self.process is not None:
                    return False
            self.owns_process = False
        if not self.server_bin or not self.server_bin.is_file():
            self.last_start_status = "SERVER_BINARY_MISSING"
            self.last_start_error = "SERVER_BINARY_MISSING"
            return False
        if not self.model_path or not self.model_path.is_file():
            self.last_start_status = "MODEL_MISSING"
            self.last_start_error = "MODEL_MISSING"
            return False

        cmd = [
            str(self.server_bin),
            "-m",
            str(self.model_path),
            "--host",
            self.host,
            "--port",
            str(self.port),
            "-ngl",
            str(ngl),
            "-c",
            str(ctx_size),
            "--cache-type-k",
            cache_type_k,
            "--cache-type-v",
            cache_type_v,
        ]
        if flash_attn:
            cmd.append("--flash-attn")
        if self.process is None:
            try:
                self.process = self._spawn_owned_server(cmd)
            except OSError as exc:
                self.process = None
                self.last_start_status = "PROCESS_START_FAILED"
                self.last_start_error = str(exc)
                return False
            self.owns_process = True
            self.last_start_status = "STARTING"
            self.last_start_error = None
            if self.process.stdout is not None:
                self._output_thread = threading.Thread(
                    target=self._drain_server_output,
                    args=(self.process.stdout,),
                    name="scan2cad-llama-log-drain",
                    daemon=True,
                )
                self._output_thread.start()
            if not self._atexit_registered:
                atexit.register(self.stop)
                self._atexit_registered = True

        t0 = time.monotonic()
        while time.monotonic() - t0 < wait_online_s:
            if cancel_event is not None and cancel_event.is_set():
                self.last_start_status = "CANCELLED"
                self.last_start_error = "CANCELLED"
                self.stop()
                return False
            if self.process.poll() is not None:
                self.last_start_status = "PROCESS_EXITED"
                self.last_start_error = "PROCESS_EXITED"
                self.stop()
                return False
            remaining = max(0.05, wait_online_s - (time.monotonic() - t0))
            h = self.probe_health(timeout=min(1.0, remaining))
            if h.get("online") and h.get("status") == "ok":
                self.last_start_status = "OWN_PROCESS_HEALTHY"
                self.last_start_error = None
                return True
            time.sleep(min(0.25, remaining))
        self.last_start_status = "START_TIMEOUT"
        self.last_start_error = "START_TIMEOUT"
        self.stop()
        return False

    def _spawn_owned_server(self, cmd: list[str]) -> subprocess.Popen[bytes]:
        """Assign a suspended Windows child before allowing any execution."""
        if os.name != "nt":
            return subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True, bufsize=0,
            )
        from .job_objects import JobObjectGuard
        from .worker_protocol import _resume_suspended_process

        guard = JobObjectGuard(memory_budget_mb=0)
        if not guard.job_handle:
            raise OSError("LLAMA_PROCESS_TREE_GUARD_UNAVAILABLE")
        child: subprocess.Popen[bytes] | None = None
        try:
            child = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW | getattr(subprocess, "CREATE_SUSPENDED", 0x00000004),
                bufsize=0,
            )
            if not guard.assign_process(child):
                raise OSError("LLAMA_PROCESS_TREE_GUARD_ASSIGN_FAILED")
            _resume_suspended_process(child)
        except Exception:
            guard.close()
            if child is not None:
                try:
                    child.kill()
                    child.wait(timeout=2.0)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if child.stdout is not None:
                    child.stdout.close()
            raise
        self._process_guard = guard
        return child

    def stop(self) -> None:
        """Terminate only the owned local runtime; leave external servers alone."""
        with self._lifecycle_lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        process = self.process
        guard = self._process_guard
        self._process_guard = None
        if guard is not None:
            guard.close()
        if process is not None:
            try:
                if process.poll() is None:
                    try:
                        process.terminate()
                    except OSError:
                        # The process may exit between poll() and terminate().
                        pass
                    try:
                        process.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        try:
                            process.kill()
                        except OSError:
                            pass
                        try:
                            process.wait(timeout=3.0)
                        except (OSError, subprocess.TimeoutExpired):
                            pass
            except OSError:
                pass
            try:
                stopped = process.poll() is not None
            except OSError:
                stopped = False
            if not stopped:
                self.last_start_status = "STOP_FAILED"
                self.last_start_error = "PROCESS_CLEANUP_UNCONFIRMED"
                return
        stream = getattr(process, "stdout", None) if process is not None else None
        if self._output_thread is not None:
            self._output_thread.join(timeout=1.0)
        # A buffered stream's close can block if another thread is reading it.
        if stream is not None and (self._output_thread is None or not self._output_thread.is_alive()):
            try:
                stream.close()
            except (OSError, ValueError):
                pass
        self.process = None
        self._output_thread = None
        self.owns_process = False
        if self.last_start_status in {
            "STARTING",
            "OWN_PROCESS_LOADING",
            "OWN_PROCESS_HEALTHY",
        }:
            self.last_start_status = "STOPPED"
            self.last_start_error = None

    def query_completion(
        self, prompt: str, system: str = "", timeout: float = 60.0, max_tokens: int = -1
    ) -> str:
        """Query llama-server with strict JSON schema format and unbounded output budget (§32.1, §32.3)."""
        url = f"http://{self.host}:{self.port}/v1/chat/completions"
        effective_max = max_tokens if max_tokens > 0 else 16384
        payload = {
            "messages": [
                {
                    "role": "system",
                    "content": system
                    or "You are a CAD parameter extraction assistant. Output strictly valid JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
            "max_tokens": effective_max,
            "response_format": {"type": "json_object"},
        }
        try:
            from .gpu_scheduler import GPUScheduler

            with GPUScheduler.lease_vram() as backend:
                if cuda_is_usable() and backend != "cuda":
                    return ""
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "User-Agent": "Scan2Cad-Studio",
                    },
                )
                with safe_local_urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode())
                    content = data["choices"][0]["message"]["content"]
                    return content if isinstance(content, str) else ""
        except Exception:
            return ""


# Global singleton instance for lifecycle management
_LLAMA_SERVER_INSTANCE: LlamaServerLifecycle | None = None
_LLAMA_INSTANCE_LOCK = threading.RLock()


def get_llama_server(root: Path | None = None) -> LlamaServerLifecycle:
    global _LLAMA_SERVER_INSTANCE
    resolved_root = (root or Path.cwd()).resolve()
    with _LLAMA_INSTANCE_LOCK:
        if _LLAMA_SERVER_INSTANCE is not None and _LLAMA_SERVER_INSTANCE.root.resolve() != resolved_root:
            _LLAMA_SERVER_INSTANCE.stop()
            if _LLAMA_SERVER_INSTANCE.process is not None:
                raise RuntimeError("LLAMA_PREVIOUS_RUNTIME_STOP_FAILED")
            _LLAMA_SERVER_INSTANCE = None
        if _LLAMA_SERVER_INSTANCE is None:
            _LLAMA_SERVER_INSTANCE = LlamaServerLifecycle(root=resolved_root)
        return _LLAMA_SERVER_INSTANCE


def stop_owned_llama_server() -> None:
    with _LLAMA_INSTANCE_LOCK:
        if _LLAMA_SERVER_INSTANCE is not None:
            _LLAMA_SERVER_INSTANCE.stop()


class ModelRegistry:
    """Offline model registry managing local models and provider connectivity."""

    def __init__(
        self, root: Path | None = None, manifest_path: Path | str | None = None
    ):
        self.root = root or Path.cwd()
        self.models: dict[str, ModelEntry] = {}
        self.manifest: dict[str, str] = {}
        self.active_model_id: str = "deterministic-rule-engine"
        self._register_defaults()
        if manifest_path:
            self.load_manifest(manifest_path)

    def _register_defaults(self) -> None:
        # Register standard offline profiles per spec §32.1 & §32.3 (16GB VRAM RTX 5070 Ti Profile)
        self.register(
            ModelEntry(
                model_id="qwen2.5-coder-14b-local",
                runtime="ollama",
                model_path="qwen2.5-coder:14b",
                context_size=16384,
                capabilities=[
                    "TEXT",
                    "STRUCTURED_OUTPUT",
                    "CAD_IR_GENERATION",
                    "PARAMETRIC_OPTIMIZATION",
                    "INTENT_INTERPRETER",
                ],
                verified=True,
                vram_mb=9500,
            )
        )
        self.register(
            ModelEntry(
                model_id="qwen3.5-9b-smart-local",
                runtime="ollama",
                model_path="qwen3.5:9b",
                context_size=32768,
                capabilities=[
                    "TEXT",
                    "STRUCTURED_OUTPUT",
                    "INTENT_INTERPRETER",
                    "EXTREME_REASONING",
                    "VISION",
                ],
                verified=True,
                vram_mb=6800,
            )
        )
        self.register(
            ModelEntry(
                model_id="minicpm-v-8b-vision-local",
                runtime="ollama",
                model_path="minicpm-v:8b",
                context_size=8192,
                capabilities=["TEXT", "VISION"],
                verified=True,
                vram_mb=8000,
            )
        )
        self.register(
            ModelEntry(
                model_id="qwen3.5-9b-nvfp4-local",
                runtime="ollama",
                model_path="qwen3.5:9b-nvfp4",
                context_size=32768,
                capabilities=[
                    "TEXT",
                    "STRUCTURED_OUTPUT",
                    "INTENT_INTERPRETER",
                    "NVFP4_ACCELERATED",
                    "EXTREME_REASONING",
                ],
                verified=True,
                vram_mb=5500,
            )
        )
        self.register(
            ModelEntry(
                model_id="qwen3.5-4b-nvfp4-local",
                runtime="ollama",
                model_path="qwen3.5:4b-nvfp4",
                context_size=32768,
                capabilities=[
                    "TEXT",
                    "STRUCTURED_OUTPUT",
                    "INTENT_INTERPRETER",
                    "NVFP4_ACCELERATED",
                    "FAST_INTENT",
                ],
                verified=True,
                vram_mb=3000,
            )
        )
        self.register(
            ModelEntry(
                model_id="qwen2.5-coder-7b-gguf-cuda",
                runtime="llama.cpp",
                model_path="models/qwen2.5-coder-7b-instruct-q4_k_m.gguf",
                context_size=4096,
                capabilities=[
                    "TEXT",
                    "STRUCTURED_OUTPUT",
                    "INTENT_INTERPRETER",
                    "CAD_IR_GENERATION",
                ],
                verified=True,
                vram_mb=5500,
            )
        )
        self.register(
            ModelEntry(
                model_id="qwen2.5-coder-7b-local",
                runtime="ollama",
                model_path="qwen2.5-coder:7b",
                context_size=8192,
                capabilities=["TEXT", "STRUCTURED_OUTPUT", "CAD_IR_GENERATION"],
                verified=True,
                vram_mb=5500,
            )
        )
        self.register(
            ModelEntry(
                model_id="planner-gguf-local",
                runtime="llama.cpp",
                model_path="models/planner-q4_k_m.gguf",
                context_size=8192,
                capabilities=["TEXT", "STRUCTURED_OUTPUT", "GEOMETRY_PLANNER"],
                verified=False,
                vram_mb=4200,
            )
        )
        self.register(
            ModelEntry(
                model_id="deterministic-rule-engine",
                runtime="rule-fallback",
                model_path="builtin",
                context_size=32768,
                capabilities=[
                    "TEXT",
                    "STRUCTURED_OUTPUT",
                    "INTENT_INTERPRETER",
                    "HYPOTHESIS_GENERATOR",
                    "CAD_IR_GENERATION",
                ],
                verified=True,
                vram_mb=0,
            )
        )

    def register(self, entry: ModelEntry) -> None:
        self.models[entry.model_id] = entry

    def import_gguf(
        self,
        path: Path | str,
        model_id: str | None = None,
        expected_sha256: str | None = None,
        vram_mb: int = 4000,
    ) -> ModelEntry:
        """Import, register and verify a local GGUF model file (§37.4)."""
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"GGUF file not found: {p}")
        h = hashlib.sha256()
        with p.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        digest = h.hexdigest()
        if expected_sha256 and digest.lower() != expected_sha256.lower():
            raise ValueError(
                f"SHA-256 mismatch for {p}: expected {expected_sha256}, got {digest}"
            )
        mid = model_id or p.stem
        entry = ModelEntry(
            model_id=mid,
            runtime="llama.cpp",
            model_path=str(p),
            sha256=digest,
            context_size=8192,
            capabilities=["TEXT", "STRUCTURED_OUTPUT", "CAD_IR_GENERATION"],
            verified=True,
            vram_mb=vram_mb,
        )
        self.register(entry)
        return entry

    def load_manifest(self, path: Path | str) -> dict[str, str]:
        """Load registered model digests from a JSON manifest file (§37.4, S2C-506-511)."""
        p = Path(path)
        if not p.is_absolute():
            p = self.root / p
        if p.is_file():
            data: object = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("MODEL_MANIFEST_INVALID")
            models_dict: object = data.get("models", data)
            if not isinstance(models_dict, dict):
                raise ValueError("MODEL_MANIFEST_INVALID")
            for mid, mdata in models_dict.items():
                if not isinstance(mid, str):
                    raise ValueError("MODEL_MANIFEST_INVALID")
                sha: object = (
                    mdata.get("sha256") if isinstance(mdata, dict) else str(mdata)
                )
                if not isinstance(sha, str):
                    raise ValueError("MODEL_MANIFEST_INVALID_DIGEST")
                clean_sha = sha.strip().lower().removeprefix("sha256:")
                self.manifest[mid] = clean_sha
                if mid in self.models:
                    self.models[mid].sha256 = clean_sha
        return self.manifest

    def save_manifest(self, path: Path | str) -> None:
        """Persist model digests to a JSON manifest file (§37.4, S2C-506-511)."""
        p = Path(path)
        if not p.is_absolute():
            p = self.root / p
        p.parent.mkdir(parents=True, exist_ok=True)
        dump_data = {
            "schema_version": 1,
            "models": {
                mid: {
                    "sha256": entry.sha256,
                    "runtime": entry.runtime,
                    "model_path": entry.model_path,
                }
                for mid, entry in self.models.items()
                if entry.sha256
            },
        }
        p.write_text(json.dumps(dump_data, indent=2), encoding="utf-8")

    def verify_model_hash(self, model_id: str, expected_sha256: str) -> bool:
        """Verify SHA-256 hash integrity of a registered model file (§37.4, §37.6)."""
        if model_id not in self.models:
            raise KeyError(f"Model not registered: {model_id}")
        entry = self.models[model_id]
        if entry.runtime == "rule-fallback" or not entry.model_path:
            return True
        p = Path(entry.model_path)
        if not p.is_absolute():
            p = self.root / p
        if not p.is_file():
            return False
        h = hashlib.sha256()
        with p.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        return h.hexdigest().lower() == expected_sha256.lower().removeprefix("sha256:")

    def unload_model(
        self, model_name: str, host: str = "http://127.0.0.1:11434"
    ) -> bool:
        """Unload model from GPU VRAM via Ollama keep_alive=0 to prevent VRAM overflow (§32.3)."""
        try:
            req_data = json.dumps({"model": model_name, "keep_alive": 0}).encode(
                "utf-8"
            )
            req = urllib.request.Request(
                f"{host}/api/generate",
                data=req_data,
                headers={"Content-Type": "application/json"},
            )
            with safe_local_urlopen(req, timeout=3.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def unload_active_model(self) -> bool:
        """Unload currently active model from GPU if it is hosted on Ollama (§32.3)."""
        if self.active_model_id in self.models:
            entry = self.models[self.active_model_id]
            if entry.runtime == "ollama":
                return self.unload_model(entry.model_path)
        return True

    def switch_active_model(
        self, model_id: str, unload_previous: bool = True
    ) -> ModelEntry:
        """Switch active reasoning model in registry, sequentially unloading previous to avoid OOM (§32.3, §37.4)."""
        if model_id not in self.models:
            raise KeyError(f"Unknown model_id: {model_id}")
        if unload_previous and self.active_model_id != model_id:
            self.unload_active_model()
        self.active_model_id = model_id
        return self.models[model_id]

    def list_installed_ollama_models(
        self, host: str = "http://127.0.0.1:11434"
    ) -> list[str]:
        """Fetch list of actually installed/pulled models in local Ollama instance."""
        try:
            req = urllib.request.Request(
                f"{host}/api/tags", headers={"User-Agent": "Scan2Cad-Studio"}
            )
            with safe_local_urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode())
                return [m.get("name", "") for m in data.get("models", [])]
        except Exception:
            return []

    def get_optimal_model(
        self,
        task_type: Literal[
            "REASONING", "CAD_GENERATION", "FAST_INTENT", "GEOMETRY_PLANNING"
        ] = "CAD_GENERATION",
        vram_budget: VramBudget | None = None,
    ) -> ModelEntry:
        """Select the highest-performing model that safely fits the 16 GB VRAM budget (§32.3)."""
        budget = vram_budget or VramBudget.query_hardware()
        installed_ollama = self.list_installed_ollama_models()

        if task_type == "FAST_INTENT":
            for mid in (
                "qwen3.5-4b-nvfp4-local",
                "qwen3.5-9b-nvfp4-local",
                "qwen3.5-9b-smart-local",
            ):
                if mid in self.models:
                    entry = self.models[mid]
                    tag = (
                        entry.model_path
                        if ":" in entry.model_path
                        else f"{entry.model_path}:latest"
                    )
                    if any(tag in m or entry.model_path in m for m in installed_ollama):
                        if budget.can_fit_model(entry.vram_mb):
                            return entry

        if task_type in ("REASONING", "FAST_INTENT"):
            # Check smart reasoning tier: qwen3.5:9b-nvfp4 (NVFP4 accelerated) or qwen3.5:9b
            for mid in (
                "qwen3.5-9b-nvfp4-local",
                "qwen3.5-9b-smart-local",
                "qwen3.5-4b-nvfp4-local",
            ):
                if mid in self.models:
                    entry = self.models[mid]
                    tag = (
                        entry.model_path
                        if ":" in entry.model_path
                        else f"{entry.model_path}:latest"
                    )
                    if any(tag in m or entry.model_path in m for m in installed_ollama):
                        if budget.can_fit_model(entry.vram_mb):
                            return entry

        if task_type in ("CAD_GENERATION", "GEOMETRY_PLANNING"):
            # Flagship 14B coding tier
            entry_14b = self.models.get("qwen2.5-coder-14b-local")
            if entry_14b and any(entry_14b.model_path in m for m in installed_ollama):
                if budget.can_fit_model(entry_14b.vram_mb):
                    return entry_14b

            # 7B coding tier
            entry_7b = self.models.get("qwen2.5-coder-7b-local")
            if entry_7b and any(entry_7b.model_path in m for m in installed_ollama):
                if budget.can_fit_model(entry_7b.vram_mb):
                    return entry_7b

        # Fallback to verified local model (llama-server CUDA or rule engine)
        return self.get_verified_model()

    def benchmark_model(
        self,
        model_id: str,
        prompt: str = "Reconstruct sleeve 15mm 6mm 16mm",
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        """Run benchmark query against model measuring latency and response status (§37.4)."""
        if model_id not in self.models:
            raise KeyError(f"Unknown model_id: {model_id}")
        entry = self.models[model_id]
        t0 = time.perf_counter()
        if entry.runtime == "ollama":
            probe = self.probe_ollama()
            installed = (
                self.list_installed_ollama_models() if probe.get("online") else []
            )
            expected = entry.model_path.strip().lower()
            expected_alias = expected if ":" in expected else f"{expected}:latest"
            installed_names = {name.strip().lower() for name in installed}
            if (
                expected not in installed_names
                and expected_alias not in installed_names
            ):
                return {
                    "model_id": model_id,
                    "runtime": "ollama",
                    "latency_ms": None,
                    "response_length": 0,
                    "success": False,
                    "availability": False,
                    "measured": False,
                    "tokens_in": None,
                    "tokens_out": None,
                    "time_to_first_token_ms": None,
                    "tokens_per_second": None,
                    "peak_vram_mb": None,
                    "result_valid": False,
                    "error_kind": "MODEL_NOT_INSTALLED"
                    if probe.get("online")
                    else "RUNTIME_UNAVAILABLE",
                }
            req_data = json.dumps(
                {
                    "model": entry.model_path,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 128},
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/generate",
                data=req_data,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "Scan2CAD-Studio",
                },
            )
            try:
                with safe_local_urlopen(req, timeout=timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
            except Exception:
                data = {}
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            raw_response = data.get("response") if isinstance(data, dict) else None
            resp = raw_response.strip() if isinstance(raw_response, str) else ""
            eval_count = data.get("eval_count") if isinstance(data, dict) else None
            eval_duration = (
                data.get("eval_duration") if isinstance(data, dict) else None
            )
            tokens_per_second = (
                float(eval_count) / (float(eval_duration) / 1_000_000_000.0)
                if isinstance(eval_count, (int, float))
                and isinstance(eval_duration, (int, float))
                and eval_duration > 0
                else None
            )
            return {
                "model_id": model_id,
                "runtime": "ollama",
                "latency_ms": round(elapsed_ms, 2),
                "response_length": len(resp),
                "success": bool(resp),
                "availability": True,
                "measured": bool(resp),
                "tokens_in": data.get("prompt_eval_count")
                if isinstance(data, dict)
                else None,
                "tokens_out": eval_count,
                "time_to_first_token_ms": None,
                "tokens_per_second": tokens_per_second,
                "peak_vram_mb": None,
                "result_valid": bool(resp),
                "error_kind": None if resp else "INFERENCE_FAILED",
            }
        availability = None
        if entry.runtime == "llama.cpp":
            probe = self.probe_llama_server()
            availability = bool(probe.get("online") and probe.get("status") == "ok")
            if availability:
                srv = get_llama_server(self.root)
                resp = srv.query_completion(prompt, timeout=timeout, max_tokens=128)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                tokens_out = len(resp.split()) if resp else 0
                tokens_per_second = (
                    round(tokens_out / max(0.001, elapsed_ms / 1000.0), 2)
                    if resp
                    else None
                )
                return {
                    "model_id": model_id,
                    "runtime": "llama.cpp",
                    "latency_ms": round(elapsed_ms, 2) if resp else None,
                    "response_length": len(resp) if resp else 0,
                    "success": bool(resp),
                    "availability": True,
                    "measured": bool(resp),
                    "tokens_in": len(prompt.split()) if resp else None,
                    "tokens_out": tokens_out if resp else None,
                    "time_to_first_token_ms": None,
                    "tokens_per_second": tokens_per_second,
                    "peak_vram_mb": None,
                    "result_valid": bool(resp),
                    "error_kind": None if resp else "RUNTIME_BENCHMARK_UNAVAILABLE",
                }
            return {
                "model_id": model_id,
                "runtime": "llama.cpp",
                "latency_ms": None,
                "response_length": 0,
                "success": False,
                "availability": False,
                "measured": False,
                "tokens_in": None,
                "tokens_out": None,
                "time_to_first_token_ms": None,
                "tokens_per_second": None,
                "peak_vram_mb": None,
                "result_valid": False,
                "error_kind": "RUNTIME_UNAVAILABLE",
            }
        elif entry.runtime == "rule-fallback":
            availability = True
        return {
            "model_id": model_id,
            "runtime": entry.runtime,
            "latency_ms": None,
            "response_length": 0,
            "success": False,
            "availability": availability,
            "measured": False,
            "tokens_in": None,
            "tokens_out": None,
            "time_to_first_token_ms": None,
            "tokens_per_second": None,
            "peak_vram_mb": None,
            "result_valid": False,
            "error_kind": (
                "NON_LLM_RUNTIME"
                if entry.runtime == "rule-fallback"
                else "RUNTIME_BENCHMARK_UNAVAILABLE"
                if availability
                else "RUNTIME_UNAVAILABLE"
            ),
        }

    def probe_llama_server(
        self, host: str = "127.0.0.1", port: int = 8080
    ) -> dict[str, Any]:
        """Check status of running llama-server process (§32.1)."""
        srv = get_llama_server(self.root)
        srv.host = host
        srv.port = port
        return srv.probe_health(timeout=1.5)

    def probe_ollama(self, host: str = "http://127.0.0.1:11434", *, timeout: float = 2.0) -> dict[str, Any]:
        """Check live connectivity to local Ollama runtime."""
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("INVALID_MODEL_PROBE_TIMEOUT")
        try:
            req = urllib.request.Request(
                f"{host}/api/version", headers={"User-Agent": "Scan2Cad-Studio"}
            )
            with safe_local_urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
                return {
                    "online": True,
                    "version": data.get("version"),
                    "runtime": "ollama",
                }
        except Exception as e:
            return {"online": False, "error": str(e), "runtime": "ollama"}

    def get_ollama_model_digest(
        self, model_name: str, host: str = "http://127.0.0.1:11434"
    ) -> str | None:
        """Fetch the installed model digest from local Ollama tags (§32.1, S2C-506-511)."""
        try:
            req = urllib.request.Request(
                f"{host}/api/tags", headers={"User-Agent": "Scan2Cad-Studio"}
            )
            with safe_local_urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode())
            expected = model_name.strip().lower()
            accepted = (
                {expected, f"{expected}:latest"} if ":" not in expected else {expected}
            )
            for model in data.get("models", []):
                if str(model.get("name", "")).strip().lower() in accepted and model.get(
                    "digest"
                ):
                    return str(model["digest"]).removeprefix("sha256:")
            return None
        except Exception:
            return None

    def get_endpoint_ref(
        self,
        model_id: str | None = None,
        *,
        provider: str | None = None,
        model_name: str | None = None,
    ) -> ModelEndpointRef:
        """Resolve model endpoint reference with active provider and verified runtime identity (§32.1, S2C-308, S2C-411)."""
        if (
            model_id in ("llama.cpp", "ollama", "local-ai", "rule-fallback")
            and provider is None
        ):
            provider = model_id
            target_id = model_name or "qwen2.5-coder:7b"
        else:
            target_id = model_name or model_id or self.active_model_id
        entry = self.models.get(target_id)
        if entry is None and ":" not in target_id:
            entry = self.models.get(f"{target_id}:latest")
        if provider is None:
            provider = (
                entry.runtime
                if entry
                else (
                    "ollama"
                    if ":" in target_id or "qwen2.5-coder" in target_id
                    else "llama.cpp"
                )
            )

        if provider == "llama.cpp":
            srv = get_llama_server(self.root)
            identity = srv.probe_model_identity(timeout=1.5)
            health = srv.probe_health(timeout=1.5)
            health_status = (
                "HEALTHY"
                if health.get("online") and health.get("status") == "ok"
                else ("LOADING" if health.get("status") == "loading" else "OFFLINE")
            )
            identity_matches = _identity_matches_requested_model(
                target_id, entry, identity
            )
            error_kind = (
                None
                if identity_matches
                else (
                    "MODEL_IDENTITY_MISMATCH"
                    if identity.get("verified") and identity.get("model_id")
                    else "MODEL_IDENTITY_UNVERIFIED"
                    if health.get("online")
                    else "RUNTIME_UNAVAILABLE"
                )
            )
            file_digest: str | None = None
            if entry and entry.model_path:
                p = Path(entry.model_path)
                if not p.is_absolute():
                    p = self.root / p
                if p.is_file():
                    h = hashlib.sha256()
                    with p.open("rb") as f:
                        while chunk := f.read(1024 * 1024):
                            h.update(chunk)
                    file_digest = h.hexdigest()
                    if (
                        entry.sha256
                        and file_digest.lower()
                        != entry.sha256.lower().removeprefix("sha256:")
                    ):
                        error_kind = "MODEL_DIGEST_MISMATCH"
                        identity_matches = False
                        health_status = "MODEL_DIGEST_MISMATCH"

            return ModelEndpointRef(
                provider="llama.cpp",
                endpoint=f"http://{srv.host}:{srv.port}",
                model_id=identity.get("model_id") or target_id,
                model_digest=file_digest or (entry.sha256 if entry else None),
                capabilities=entry.capabilities
                if entry
                else ["TEXT", "STRUCTURED_OUTPUT"],
                health_status=health_status,
                identity_verified_at=datetime.now(timezone.utc).isoformat()
                if identity_matches
                else None,
                context_size=entry.context_size if entry else 8192,
                error_kind=error_kind,
            )
        elif provider == "ollama":
            target_model = model_name or (
                target_id if target_id != "ollama" else "qwen2.5-coder:7b"
            )
            probe = self.probe_ollama()
            online = bool(probe.get("online", False))
            installed_models = (
                {name.strip().lower() for name in self.list_installed_ollama_models()}
                if online
                else set()
            )
            norm_target = target_model.strip().lower()
            norm_alias = norm_target if ":" in norm_target else f"{norm_target}:latest"
            model_installed = (norm_target in installed_models) or (
                norm_alias in installed_models
            )

            health_status = (
                "HEALTHY"
                if (online and model_installed)
                else ("MODEL_NOT_INSTALLED" if online else "OFFLINE")
            )
            error_kind = (
                None
                if (online and model_installed)
                else ("MODEL_NOT_INSTALLED" if online else "RUNTIME_UNAVAILABLE")
            )
            verified_at = (
                datetime.now(timezone.utc).isoformat()
                if (online and model_installed)
                else None
            )

            ollama_digest: str | None = None
            if online and model_installed:
                ollama_digest = self.get_ollama_model_digest(target_model)
                expected_digest = (
                    (entry.sha256 if entry else None)
                    or self.manifest.get(target_model)
                    or self.manifest.get(target_id)
                )
                if expected_digest and not ollama_digest:
                    error_kind = "MODEL_IDENTITY_UNVERIFIED"
                    health_status = "MODEL_IDENTITY_UNVERIFIED"
                    verified_at = None
                elif expected_digest and ollama_digest:
                    if ollama_digest.lower().removeprefix(
                        "sha256:"
                    ) != expected_digest.lower().removeprefix("sha256:"):
                        error_kind = "MODEL_DIGEST_MISMATCH"
                        health_status = "MODEL_DIGEST_MISMATCH"
                        verified_at = None

            return ModelEndpointRef(
                provider="ollama",
                endpoint="http://127.0.0.1:11434",
                model_id=target_model,
                model_digest=ollama_digest,
                capabilities=entry.capabilities
                if entry
                else ["TEXT", "STRUCTURED_OUTPUT"],
                health_status=health_status,
                identity_verified_at=verified_at,
                context_size=entry.context_size if entry else 8192,
                error_kind=error_kind,
            )
        return ModelEndpointRef(
            provider="rule-fallback",
            endpoint="local://rule-engine",
            model_id="deterministic-rule-engine",
            capabilities=["RULE_BASED_RECONSTRUCTION"],
            health_status="READY",
            identity_verified_at=datetime.now(timezone.utc).isoformat(),
            context_size=8192,
            error_kind=None,
        )

    def get_verified_model(self) -> ModelEntry:
        # Check llama-server with CUDA GGUF first (§32.1, B-03, S2C-308)
        ls_probe = self.probe_llama_server()
        if ls_probe.get("online") and ls_probe.get("status") == "ok":
            srv = get_llama_server(self.root)
            identity = srv.probe_model_identity(timeout=1.0)
            mid = (identity.get("model_id") or "").lower()
            is_expected_qwen = _identity_matches_requested_model(
                "qwen2.5-coder-7b-gguf-cuda",
                self.models.get("qwen2.5-coder-7b-gguf-cuda"),
                identity,
            )
            if is_expected_qwen:
                return self.models.get(
                    "qwen2.5-coder-7b-gguf-cuda", self.models["qwen2.5-coder-7b-local"]
                )
            # Runtime identity not verified or is another model -> do NOT claim qwen2.5-coder-7b-gguf-cuda
        # Check Ollama as second option
        probe = self.probe_ollama()
        if probe.get("online"):
            model = self.models["qwen2.5-coder-7b-local"]
            installed = {
                name.strip().lower() for name in self.list_installed_ollama_models()
            }
            expected = model.model_path.strip().lower()
            expected_alias = expected if ":" in expected else f"{expected}:latest"
            if expected in installed or expected_alias in installed:
                return model
        return self.models["deterministic-rule-engine"]

    def query_llm_with_metadata(
        self,
        prompt: str,
        system: str = "",
        model_id: str = "qwen2.5-coder:7b",
        timeout: float = 60.0,
        num_ctx: int | None = None,
        num_predict: int = -1,
        allow_fallback: bool = False,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Execute inference against explicitly requested provider/model with strict routing and digest verification (§32.1, S2C-307, S2C-506-511)."""
        entry = self.models.get(model_id)
        if entry is None:
            for m in self.models.values():
                if (
                    m.model_path == model_id
                    or m.model_path == f"{model_id}:latest"
                    or f"{m.model_path}:latest" == model_id
                ):
                    entry = m
                    break
        if entry is not None:
            target_runtime = entry.runtime
        else:
            target_runtime = (
                "ollama"
                if (
                    ":" in model_id
                    or "qwen2.5-coder" in model_id
                    or "ollama" in model_id
                )
                else ("llama.cpp" if "gguf" in model_id.lower() else "ollama")
            )

        # SHA-256 model digest identity check (§37.4, S2C-506-511)
        target_digest = (
            expected_sha256
            or (entry.sha256 if entry else None)
            or self.manifest.get(model_id)
        )
        if target_digest:
            exp_clean = target_digest.lower().removeprefix("sha256:")
            if target_runtime == "llama.cpp" or (
                entry
                and entry.model_path
                and Path(entry.model_path).suffix.lower() == ".gguf"
            ):
                file_path = (
                    Path(entry.model_path)
                    if entry and entry.model_path
                    else Path(model_id)
                )
                if not file_path.is_absolute():
                    file_path = self.root / file_path
                if not file_path.is_file():
                    return {
                        "response": "",
                        "provider": "llama.cpp",
                        "model_id": model_id,
                        "requested_model_id": model_id,
                        "actual_model_id": None,
                        "identity_verified": False,
                        "fallback_used": False,
                        "error": "MODEL_FILE_NOT_FOUND",
                    }
                h = hashlib.sha256()
                with file_path.open("rb") as f:
                    while chunk := f.read(1024 * 1024):
                        h.update(chunk)
                if h.hexdigest().lower() != exp_clean:
                    return {
                        "response": "",
                        "provider": "llama.cpp",
                        "model_id": model_id,
                        "requested_model_id": model_id,
                        "actual_model_id": None,
                        "identity_verified": False,
                        "fallback_used": False,
                        "error": "MODEL_DIGEST_MISMATCH",
                    }
            elif target_runtime == "ollama":
                ollama_target = entry.model_path if entry else model_id
                probe = self.probe_ollama()
                if probe.get("online"):
                    actual_digest = self.get_ollama_model_digest(ollama_target)
                    if not actual_digest:
                        return {
                            "response": "",
                            "provider": "ollama",
                            "model_id": model_id,
                            "requested_model_id": model_id,
                            "actual_model_id": None,
                            "identity_verified": False,
                            "fallback_used": False,
                            "error": "MODEL_IDENTITY_UNVERIFIED",
                        }
                    else:
                        act_clean = actual_digest.lower().removeprefix("sha256:")
                        if act_clean != exp_clean:
                            return {
                                "response": "",
                                "provider": "ollama",
                                "model_id": model_id,
                                "requested_model_id": model_id,
                                "actual_model_id": None,
                                "identity_verified": False,
                                "fallback_used": False,
                                "error": "MODEL_DIGEST_MISMATCH",
                            }

        if num_ctx is None:
            num_ctx = entry.context_size if entry else 8192

        # 1. Target runtime first
        if target_runtime == "llama.cpp":
            ls_probe = self.probe_llama_server()
            if ls_probe.get("online") and ls_probe.get("status") == "ok":
                srv = get_llama_server(self.root)
                identity = srv.probe_model_identity(timeout=min(timeout, 2.0))
                actual_mid = str(identity.get("model_id") or "")
                identity_ok = _identity_matches_requested_model(
                    model_id, entry, identity
                )
                if not identity_ok:
                    error_kind = (
                        "MODEL_IDENTITY_MISMATCH"
                        if identity.get("verified") and actual_mid
                        else "MODEL_IDENTITY_UNVERIFIED"
                    )
                    return {
                        "response": "",
                        "provider": "llama.cpp",
                        "model_id": model_id,
                        "requested_model_id": model_id,
                        "actual_model_id": actual_mid or None,
                        "identity_verified": False,
                        "fallback_used": False,
                        "error": error_kind,
                    }

                max_tok = num_predict if num_predict > 0 else (num_ctx - 128)
                resp = srv.query_completion(
                    prompt, system=system, timeout=timeout, max_tokens=max_tok
                )
                if resp:
                    return {
                        "response": resp,
                        "provider": "llama.cpp",
                        "model_id": model_id,
                        "requested_model_id": model_id,
                        "actual_model_id": actual_mid,
                        "identity_verified": identity_ok,
                        "fallback_used": False,
                        "error": None,
                    }
            if not allow_fallback:
                return {
                    "response": "",
                    "provider": "llama.cpp",
                    "model_id": model_id,
                    "requested_model_id": model_id,
                    "actual_model_id": None,
                    "identity_verified": False,
                    "fallback_used": False,
                    "error": "LLAMA_SERVER_UNAVAILABLE",
                }

        elif target_runtime == "ollama":
            probe = self.probe_ollama()
            if probe.get("online"):
                try:
                    from .gpu_scheduler import GPUScheduler

                    ollama_target = entry.model_path if entry else model_id
                    with GPUScheduler.lease_vram() as backend:
                        req_data = json.dumps(
                            {
                                "model": ollama_target,
                                "prompt": prompt,
                                "system": system,
                                "stream": False,
                                "options": {
                                    "temperature": 0.1,
                                    "num_ctx": num_ctx,
                                    "num_predict": num_predict,
                                    "num_gpu": -1 if backend == "cuda" else 0,
                                },
                            }
                        ).encode("utf-8")
                        request = urllib.request.Request(
                            "http://127.0.0.1:11434/api/generate",
                            data=req_data,
                            headers={"Content-Type": "application/json"},
                        )
                        with safe_local_urlopen(
                            request, timeout=timeout
                        ) as http_response:
                            data = json.loads(http_response.read().decode())
                            return {
                                "response": data.get("response", ""),
                                "provider": "ollama",
                                "model_id": ollama_target,
                                "fallback_used": False,
                                "error": None,
                            }
                except Exception as exc:
                    if not allow_fallback:
                        return {
                            "response": "",
                            "provider": "ollama",
                            "model_id": model_id,
                            "fallback_used": False,
                            "error": str(exc),
                        }
            elif not allow_fallback:
                return {
                    "response": "",
                    "provider": "ollama",
                    "model_id": model_id,
                    "fallback_used": False,
                    "error": "OLLAMA_UNAVAILABLE",
                }

        # 2. Fallback only if allow_fallback is True
        if allow_fallback:
            if target_runtime != "llama.cpp":
                ls_probe = self.probe_llama_server()
                if ls_probe.get("online") and ls_probe.get("status") == "ok":
                    srv = get_llama_server(self.root)
                    max_tok = num_predict if num_predict > 0 else (num_ctx - 128)
                    resp = srv.query_completion(
                        prompt, system=system, timeout=timeout, max_tokens=max_tok
                    )
                    if resp:
                        identity = srv.probe_model_identity(timeout=1.0)
                        return {
                            "response": resp,
                            "provider": "llama.cpp",
                            "model_id": identity.get("model_id")
                            or "llama-server-fallback",
                            "fallback_used": True,
                            "error": None,
                        }
            if target_runtime != "ollama":
                probe = self.probe_ollama()
                if probe.get("online"):
                    try:
                        from .gpu_scheduler import GPUScheduler

                        with GPUScheduler.lease_vram() as backend:
                            req_data = json.dumps(
                                {
                                    "model": "qwen2.5-coder:7b",
                                    "prompt": prompt,
                                    "system": system,
                                    "stream": False,
                                    "options": {
                                        "temperature": 0.1,
                                        "num_ctx": num_ctx,
                                        "num_predict": num_predict,
                                        "num_gpu": -1 if backend == "cuda" else 0,
                                    },
                                }
                            ).encode("utf-8")
                            request = urllib.request.Request(
                                "http://127.0.0.1:11434/api/generate",
                                data=req_data,
                                headers={"Content-Type": "application/json"},
                            )
                            with safe_local_urlopen(
                                request, timeout=timeout
                            ) as http_response:
                                data = json.loads(http_response.read().decode())
                                return {
                                    "response": data.get("response", ""),
                                    "provider": "ollama",
                                    "model_id": "qwen2.5-coder:7b",
                                    "fallback_used": True,
                                    "error": None,
                                }
                    except Exception:
                        pass

        return {
            "response": "",
            "provider": target_runtime,
            "model_id": model_id,
            "fallback_used": False,
            "error": "NO_MODEL_RUNTIME_AVAILABLE",
        }

    def query_llm(
        self,
        prompt: str,
        system: str = "",
        model_id: str = "qwen2.5-coder:7b",
        timeout: float = 60.0,
        num_ctx: int | None = None,
        num_predict: int = -1,
        allow_fallback: bool = False,
        expected_sha256: str | None = None,
    ) -> str:
        """Execute inference against local llama-server or Ollama with rule fallback and unbounded (-1) output budget (§32.1, §32.3)."""
        res = self.query_llm_with_metadata(
            prompt=prompt,
            system=system,
            model_id=model_id,
            timeout=timeout,
            num_ctx=num_ctx,
            num_predict=num_predict,
            allow_fallback=allow_fallback,
            expected_sha256=expected_sha256,
        )
        response = res.get("response", "")
        return response if isinstance(response, str) else ""

    def query_vision_with_metadata(
        self,
        image: bytes,
        prompt: str,
        system: str = "",
        model_id: str = "qwen3.5-9b-smart-local",
        timeout: float = 120.0,
        num_ctx: int | None = None,
        num_predict: int = 512,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Send actual image bytes only to an installed, registered Ollama vision model."""
        entry = self.models.get(model_id)
        if entry is None:
            entry = next(
                (m for m in self.models.values() if m.model_path == model_id), None
            )

        def refused(error: str, *, model_digest: str | None = None) -> dict[str, Any]:
            return {
                "response": "",
                "provider": "ollama",
                "model_id": model_id,
                "requested_model_id": model_id,
                "model_digest": model_digest,
                "identity_verified": False,
                "fallback_used": False,
                "error": error,
            }

        if entry is None or "VISION" not in entry.capabilities:
            return refused("MODEL_LACKS_VISION")
        if entry.runtime != "ollama":
            return refused("VISION_RUNTIME_UNSUPPORTED")
        if not isinstance(image, bytes) or not image or len(image) > 10 * 1024 * 1024:
            return refused("VISION_IMAGE_SIZE_LIMIT")
        target_model = entry.model_path
        probe = self.probe_ollama()
        if not probe.get("online"):
            return refused("OLLAMA_UNAVAILABLE")
        installed = {
            name.strip().lower() for name in self.list_installed_ollama_models()
        }
        normalized = target_model.strip().lower()
        if normalized not in installed and f"{normalized}:latest" not in installed:
            return refused("MODEL_NOT_INSTALLED")
        actual_digest = self.get_ollama_model_digest(target_model)
        if not actual_digest:
            return refused("MODEL_IDENTITY_UNVERIFIED")
        actual_clean = actual_digest.lower().removeprefix("sha256:")
        expected = (
            expected_sha256
            or entry.sha256
            or self.manifest.get(model_id)
            or self.manifest.get(target_model)
        )
        if expected and actual_clean != expected.lower().removeprefix("sha256:"):
            return refused("MODEL_DIGEST_MISMATCH", model_digest=actual_digest)

        try:
            from .gpu_scheduler import GPUScheduler

            with GPUScheduler.lease_vram(
                entry.vram_mb or 1024, client="vision-inspection"
            ) as backend:
                request_data = json.dumps(
                    {
                        "model": target_model,
                        "prompt": prompt,
                        "system": system,
                        "images": [base64.b64encode(image).decode("ascii")],
                        "stream": False,
                        "options": {
                            "temperature": 0.1,
                            "num_ctx": num_ctx or entry.context_size,
                            "num_predict": num_predict,
                            "num_gpu": -1 if backend == "cuda" else 0,
                        },
                    }
                ).encode("utf-8")
                request = urllib.request.Request(
                    "http://127.0.0.1:11434/api/generate",
                    data=request_data,
                    headers={"Content-Type": "application/json"},
                )
                with safe_local_urlopen(request, timeout=timeout) as response:
                    data = json.loads(response.read(1_000_001).decode("utf-8"))
            text = data.get("response")
            if not isinstance(text, str) or len(text) > 1_000_000:
                return refused("MODEL_RESPONSE_INVALID", model_digest=actual_digest)
            return {
                "response": text,
                "provider": "ollama",
                "model_id": target_model,
                "requested_model_id": model_id,
                "model_digest": actual_digest,
                "identity_verified": True,
                "fallback_used": False,
                "error": None,
            }
        except Exception as exc:
            return refused(type(exc).__name__.upper(), model_digest=actual_digest)


class IntentInterpreter:
    """Interprets user mechanical intent into geometry family and parametric targets."""

    @staticmethod
    def interpret(text: str) -> dict[str, Any]:
        t = text.lower()

        # If llama-server is online, try LLM inference with strict JSON structure
        srv = get_llama_server()
        h = srv.probe_health(timeout=1.0)
        if h.get("online") and h.get("status") == "ok":
            system_msg = (
                "You are an offline CAD mechanical assistant. Convert the user command into a JSON object "
                "with keys: family, parameters, confidence, intent. Available families: PLATE_FOUR_HOLES, "
                "COAXIAL_THROUGH_BORE_SLEEVE, ANGLE_BRACKET_L, DESIGN_AROUND_GUARD. Parameters must be numerical."
            )
            raw = srv.query_completion(text, system=system_msg, timeout=4.0)
            if raw:
                try:
                    parsed = json.loads(raw)
                    if (
                        isinstance(parsed, dict)
                        and "family" in parsed
                        and "parameters" in parsed
                    ):
                        return parsed
                except Exception:
                    pass

        # Parametric modification commands (e.g. "zvětši průměr všech děr o 1 mm")
        if any(
            w in t
            for w in (
                "zvětši",
                "zvacsi",
                "zvetsi",
                "increase",
                "enlarge",
                "zmenši",
                "zmensi",
                "decrease",
                "průměr",
                "prumer",
                "děr",
                "der",
                "díry",
                "hole",
            )
        ):
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", text)]
            delta = nums[0] if nums else 1.0
            if any(w in t for w in ("zmenši", "zmensi", "decrease", "reduce")):
                delta = -delta
            base_d = 5.0
            return {
                "family": "PLATE_FOUR_HOLES",
                "parameters": {
                    "length": 80.0,
                    "width": 40.0,
                    "thickness": 5.0,
                    "hole_diameter": max(0.5, base_d + delta),
                    "pitch_x": 50.0,
                    "pitch_y": 24.0,
                    "delta_applied_mm": delta,
                },
                "confidence": 0.95,
                "intent": "modify_hole_diameter",
            }
        # Coaxial sleeve keywords
        if any(
            w in t
            for w in (
                "sleeve",
                "pouzdro",
                "cylinder",
                "valec",
                "válec",
                "annular",
                "bore",
            )
        ):
            # extract numbers
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", text)]
            sleeve_outer_radius = 15.0
            sleeve_bore_radius = 6.0
            sleeve_height = 16.0
            if len(nums) >= 3:
                sleeve_outer_radius, sleeve_bore_radius, sleeve_height = (
                    nums[0],
                    nums[1],
                    nums[2],
                )
            elif len(nums) == 2:
                sleeve_outer_radius, sleeve_bore_radius = nums[0], nums[1]
            return {
                "family": "COAXIAL_THROUGH_BORE_SLEEVE",
                "parameters": {
                    "outer_radius": sleeve_outer_radius,
                    "bore_radius": min(sleeve_bore_radius, sleeve_outer_radius * 0.7),
                    "height": sleeve_height,
                },
                "confidence": 0.92,
                "intent": "reconstruct_coaxial_sleeve",
            }
        # Design around guard keywords
        elif any(
            w in t
            for w in (
                "guard",
                "ochran",
                "frame",
                "rám",
                "clearance",
                "vůle",
                "design around",
            )
        ):
            return {
                "family": "DESIGN_AROUND_GUARD",
                "parameters": {
                    "clearance_mm": 0.3,
                    "wall_mm": 4.0,
                    "guard_height_mm": 8.0,
                    "hole_diameter_mm": 2.0,
                    "assembly_travel_mm": 25.0,
                    "assembly_direction": "APPROACH_NEG_Z",
                },
                "confidence": 0.88,
                "intent": "create_assembly_guard",
            }
        elif any(
            w in t
            for w in (
                "bracket",
                "úhelník",
                "uhel",
                "držák",
                "drzak",
                "l-profil",
                "angle",
            )
        ):
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", text)]
            lx, lz, w, t_val, d = 50.0, 40.0, 30.0, 5.0, 4.0
            if len(nums) >= 5:
                lx, lz, w, t_val, d = nums[:5]
            elif len(nums) >= 4:
                lx, lz, w, t_val = nums[:4]
            elif len(nums) >= 3:
                lx, lz, w = nums[:3]
            return {
                "family": "ANGLE_BRACKET_L",
                "parameters": {
                    "arm_length_x": lx,
                    "arm_length_z": lz,
                    "width": w,
                    "thickness": min(t_val, min(lx, lz) * 0.4),
                    "hole_diameter": d,
                },
                "confidence": 0.91,
                "intent": "reconstruct_angle_bracket",
            }
        # Default: plate with four holes
        else:
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", text)]
            l, w, thick, diam = 80.0, 40.0, 5.0, 5.0
            if len(nums) >= 4:
                l, w, thick, diam = nums[0], nums[1], nums[2], nums[3]
            elif len(nums) >= 3:
                l, w, thick = nums[0], nums[1], nums[2]
            return {
                "family": "PLATE_FOUR_HOLES",
                "parameters": {
                    "length": l,
                    "width": w,
                    "thickness": thick,
                    "hole_diameter": diam,
                    "pitch_x": l * 0.625,
                    "pitch_y": w * 0.6,
                },
                "confidence": 0.90,
                "intent": "reconstruct_four_hole_plate",
            }


class HypothesisGenerator:
    """Generates and ranks candidate CAD hypotheses based on observed geometry."""

    @staticmethod
    def generate_hypotheses(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        hypotheses = []
        for obs in observations:
            if obs.get("type") == "DETECTED_FAMILY":
                fam = obs.get("family")
                if not isinstance(fam, str) or not fam.strip():
                    continue
                details = obs.get("details", {})
                if not isinstance(details, dict):
                    details = {}
                confidence = None
                raw_confidence = obs.get("confidence")
                if raw_confidence is not None:
                    try:
                        parsed_confidence = float(raw_confidence)
                    except (TypeError, ValueError):
                        parsed_confidence = math.nan
                    if (
                        math.isfinite(parsed_confidence)
                        and 0.0 <= parsed_confidence <= 1.0
                    ):
                        confidence = parsed_confidence
                hypotheses.append(
                    {
                        "hypothesis_id": f"hyp-{fam.lower()}",
                        "family": fam,
                        "confidence": confidence,
                        "parameters": details,
                        "status": "PROPOSED",
                        "requires_confirmation": True,
                    }
                )
        return sorted(
            hypotheses,
            key=lambda hypothesis: (
                -1.0 if hypothesis["confidence"] is None else hypothesis["confidence"]
            ),
            reverse=True,
        )


class CadIrGenerator:
    """Synthesizes valid CAD IR JSON representation (§21–23)."""

    @staticmethod
    def generate_ir(family: str, parameters: dict[str, float]) -> dict[str, Any]:
        if family == "COAXIAL_THROUGH_BORE_SLEEVE":
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "COAXIAL_THROUGH_BORE_SLEEVE",
                "parameters": {
                    k: {"value": float(v), "source": "AI_PROPOSED", "locked": False}
                    for k, v in parameters.items()
                },
                "features": [
                    {
                        "id": "sleeve_profile",
                        "operation": "REVOLVE",
                        "profile": "ANNULAR_SECTION",
                        "outer_radius": "outer_radius",
                        "inner_radius": "bore_radius",
                        "height": "height",
                        "axis": "Z",
                        "bore_depth_mode": "THROUGH",
                    }
                ],
                "result_feature_id": "sleeve_profile",
            }
        elif family == "DESIGN_AROUND_GUARD":
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "DESIGN_AROUND_GUARD",
                "parameters": {
                    k: {
                        "value": float(v) if isinstance(v, (int, float)) else v,
                        "source": "AI_PROPOSED",
                        "locked": False,
                    }
                    for k, v in parameters.items()
                },
                "features": [
                    {
                        "id": "guard_frame",
                        "operation": "NONCONTACT_SWEPT_ENVELOPE",
                        "clearance": "clearance_mm",
                        "wall": "wall_mm",
                        "guard_height": "guard_height_mm",
                    }
                ],
                "result_feature_id": "guard_frame",
            }
        elif family == "ANGLE_BRACKET_L":
            arm_length_x = float(parameters["arm_length_x"])
            arm_length_z = float(parameters["arm_length_z"])
            thickness = float(parameters["thickness"])
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "ANGLE_BRACKET_L",
                "parameters": {
                    k: {"value": float(v), "source": "AI_PROPOSED", "locked": False}
                    for k, v in parameters.items()
                },
                "features": [
                    {
                        "id": "l_profile",
                        "operation": "EXTRUDED_PROFILE",
                        "parameters": {
                            "points": [
                                [0.0, 0.0],
                                [arm_length_x, 0.0],
                                [arm_length_x, thickness],
                                [thickness, thickness],
                                [thickness, arm_length_z],
                                [0.0, arm_length_z],
                            ],
                            "height": "width",
                        },
                    },
                    {
                        "id": "horizontal_arm_holes",
                        "operation": "HOLE_PATTERN",
                        "depends_on": ["l_profile"],
                        "target": "l_profile",
                        "diameter": "hole_diameter",
                        "points": [[arm_length_x / 2.0, 0.0]],
                        "workplane": {
                            "origin": [
                                0.0,
                                thickness,
                                float(parameters["width"]) / 2.0,
                            ],
                            "x_direction": [1.0, 0.0, 0.0],
                            "normal": [0.0, 1.0, 0.0],
                        },
                        "depth_mode": "THROUGH",
                    },
                    {
                        "id": "vertical_arm_holes",
                        "operation": "HOLE_PATTERN",
                        "depends_on": ["horizontal_arm_holes"],
                        "target": "horizontal_arm_holes",
                        "diameter": "hole_diameter",
                        "points": [[arm_length_z / 2.0, 0.0]],
                        "workplane": {
                            "origin": [0.0, 0.0, float(parameters["width"]) / 2.0],
                            "x_direction": [0.0, 1.0, 0.0],
                            "normal": [-1.0, 0.0, 0.0],
                        },
                        "depth_mode": "THROUGH",
                    },
                ],
                "result_feature_id": "vertical_arm_holes",
            }
        elif family == "PLATE_FOUR_HOLES":
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "PLATE_FOUR_HOLES",
                "parameters": {
                    k: {"value": float(v), "source": "AI_PROPOSED", "locked": False}
                    for k, v in parameters.items()
                },
                "features": [
                    {
                        "id": "base",
                        "operation": "EXTRUDED_RECTANGLE",
                        "parameters": {
                            "length": "length",
                            "width": "width",
                            "height": "thickness",
                        },
                    },
                    {
                        "id": "holes",
                        "operation": "HOLE_PATTERN",
                        "depends_on": ["base"],
                        "target": "base",
                        "rows": 2,
                        "columns": 2,
                        "diameter": "hole_diameter",
                        "pitch_x": "pitch_x",
                        "pitch_y": "pitch_y",
                        "depth_mode": "THROUGH",
                    },
                ],
                "result_feature_id": "holes",
            }
        else:
            raise ValueError(f"UNSUPPORTED_CAD_FAMILY: {family}")


class RepairLoop:
    """Iterative parameter and constraint repair loop (§32.5)."""

    MAX_ATTEMPTS = 5
    REQUIRED_PARAMETERS = {
        "PLATE_FOUR_HOLES": (
            "length",
            "width",
            "thickness",
            "hole_diameter",
            "pitch_x",
            "pitch_y",
        ),
        "COAXIAL_THROUGH_BORE_SLEEVE": ("outer_radius", "bore_radius", "height"),
        "ANGLE_BRACKET_L": (
            "arm_length_x",
            "arm_length_z",
            "width",
            "thickness",
            "hole_diameter",
        ),
    }

    @classmethod
    def repair_parameters(
        cls, family: str, parameters: dict[str, float]
    ) -> dict[str, Any]:
        required = cls.REQUIRED_PARAMETERS.get(family)
        original = dict(parameters) if isinstance(parameters, dict) else {}
        if required is None:
            return {
                "status": "UNSUPPORTED_FAMILY",
                "family": family,
                "repaired_parameters": original,
                "corrections_made": [],
                "valid": False,
                "requires_confirmation": False,
            }

        missing = [name for name in required if name not in original]
        invalid = []
        p: dict[str, float] = {}
        for name in required:
            if name not in original:
                continue
            try:
                value = float(original[name])
            except (TypeError, ValueError):
                invalid.append(name)
                continue
            if not math.isfinite(value) or value <= 0 or value > 5000:
                invalid.append(name)
                continue
            p[name] = value
        if missing or invalid:
            return {
                "status": "NEEDS_USER_INPUT",
                "family": family,
                "missing_parameters": missing,
                "invalid_parameters": invalid,
                "repaired_parameters": original,
                "corrections_made": [],
                "valid": False,
                "requires_confirmation": False,
                "message": "Doplňte platné rozměry. Chybějící hodnoty nelze odhadnout.",
            }

        corrections = []
        if family == "COAXIAL_THROUGH_BORE_SLEEVE":
            r_out = p["outer_radius"]
            r_bore = p["bore_radius"]
            if r_bore >= r_out:
                p["bore_radius"] = r_out * 0.5
                corrections.append("Enforced bore_radius < outer_radius")
            if (r_out - p["bore_radius"]) < 1.0:
                p["outer_radius"] = p["bore_radius"] + 2.0
                corrections.append("Enforced minimum wall thickness >= 1.0 mm")
        elif family == "ANGLE_BRACKET_L":
            lx = p["arm_length_x"]
            lz = p["arm_length_z"]
            w = p["width"]
            t_val = p["thickness"]
            d = p["hole_diameter"]
            if t_val >= min(lx, lz):
                p["thickness"] = min(lx, lz) * 0.2
                corrections.append("Reduced thickness below arm lengths")
            if d >= min(w, lx - p["thickness"]):
                p["hole_diameter"] = min(w, lx - p["thickness"]) * 0.4
                corrections.append("Reduced hole diameter to fit arm geometry")
        else:
            l = p["length"]
            w = p["width"]
            d = p["hole_diameter"]
            px = p["pitch_x"]
            py = p["pitch_y"]
            if px + d >= l:
                p["pitch_x"] = l - 2 * d - 2.0
                corrections.append("Adjusted pitch_x to keep holes within body")
            if py + d >= w:
                p["pitch_y"] = w - 2 * d - 2.0
                corrections.append("Adjusted pitch_y to keep holes within body")
            if d >= min(px, py):
                p["hole_diameter"] = min(px, py) * 0.5
                corrections.append("Reduced hole_diameter to prevent overlapping holes")
        if any(
            not math.isfinite(value) or value <= 0 or value > 5000
            for value in p.values()
        ):
            return {
                "status": "NEEDS_USER_INPUT",
                "family": family,
                "missing_parameters": [],
                "invalid_parameters": [
                    name
                    for name, value in p.items()
                    if not math.isfinite(value) or value <= 0 or value > 5000
                ],
                "repaired_parameters": original,
                "corrections_made": [],
                "valid": False,
                "requires_confirmation": False,
                "message": "Bezpečnou opravu z těchto rozměrů nelze určit. Upravte je ručně.",
            }
        status = "PROPOSAL" if corrections else "NO_CHANGES"
        return {
            "status": status,
            "family": family,
            "repaired_parameters": p,
            "corrections_made": corrections,
            "valid": len(corrections) == 0,
            "requires_confirmation": bool(corrections),
        }
