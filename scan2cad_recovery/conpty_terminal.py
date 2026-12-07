"""Windows ConPTY and interactive terminal session manager (§33).

Provides interactive pseudo-console sessions for OpenCode CLI and shell tooling,
streamed via WebSocket to the offline WebGL2 Studio interface.
"""

from __future__ import annotations
import asyncio, os, subprocess, sys, threading, time
from pathlib import Path
from typing import Callable, Any

_ALLOWED_ENV_KEYS = frozenset(
    {
        "appdata",
        "home",
        "homedrive",
        "homepath",
        "localappdata",
        "path",
        "pathext",
        "psmodulepath",
        "systemroot",
        "temp",
        "tmp",
        "userprofile",
        "windir",
    }
)


class ConPTYSession:
    """Manages an interactive Windows shell / ConPTY session for OpenCode integration."""

    def __init__(
        self,
        cols: int = 120,
        rows: int = 30,
        cwd: Path | str | None = None,
        env: dict[str, str] | None = None,
    ):
        self._validate_size(cols, rows)
        self.cols = cols
        self.rows = rows
        self.cwd = str(cwd or Path.cwd())
        self.custom_env = env or {}
        self.process: Any | None = None
        self._reader_thread: threading.Thread | None = None
        self._running = False
        self._output_callback: Callable[[bytes], Any] | None = None
        self.queue: asyncio.Queue[bytes] | None = None

    @staticmethod
    def _validate_size(cols: int, rows: int) -> None:
        if (
            isinstance(cols, bool)
            or not isinstance(cols, int)
            or not 1 <= cols <= 500
            or isinstance(rows, bool)
            or not isinstance(rows, int)
            or not 1 <= rows <= 200
        ):
            raise ValueError("INVALID_TERMINAL_SIZE")

    def start(
        self,
        output_callback: Callable[[bytes], Any] | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> bool:
        if self._running:
            return True

        self._output_callback = output_callback
        if loop is not None:
            self.queue = asyncio.Queue()

        # Interactive shells must not inherit API, cloud, or service credentials.
        env_by_name = {
            key.lower(): (key, value)
            for key, value in os.environ.items()
            if key.lower() in _ALLOWED_ENV_KEYS
        }
        env_by_name.update(
            {
                key.lower(): (key, value)
                for key, value in self.custom_env.items()
                if key.lower() in _ALLOWED_ENV_KEYS
            }
        )
        env = {key: value for key, value in env_by_name.values()}
        env["TERM"] = "xterm-256color"
        env["PYTHONIOENCODING"] = "utf-8"

        # Determine shell binary (PowerShell on Windows, bash/sh on POSIX)
        if sys.platform == "win32":
            shell_cmd = ["powershell.exe", "-NoLogo", "-NoProfile"]
        else:
            shell_cmd = ["bash", "-i"]

        try:
            self.process = self._spawn_process(shell_cmd, env)
            self._running = True

            # Send welcome and OpenCode helper setup
            init_commands = (
                "$Host.UI.RawUI.WindowTitle = 'Scan2CAD Studio — OpenCode Terminal'; "
                "function opencode { python -m scan2cad_recovery.opencode_bridge $args }; "
                "Write-Host 'Scan2CAD Studio ConPTY Shell Initialized [OpenCode CLI ready]' -ForegroundColor Cyan\n"
            )
            self.write(init_commands)

            self._reader_thread = threading.Thread(
                target=self._read_loop, args=(loop,), daemon=True
            )
            self._reader_thread.start()
            return True
        except Exception:
            self._running = False
            self._cleanup_process()
            return False

    def _spawn_process(self, shell_cmd: list[str], env: dict[str, str]) -> Any:
        if sys.platform == "win32":
            from winpty import Backend, PtyProcess  # type: ignore[import-untyped]

            return PtyProcess.spawn(
                shell_cmd,
                cwd=self.cwd,
                env=env,
                dimensions=(self.rows, self.cols),
                backend=Backend.ConPTY,
            )
        return subprocess.Popen(
            shell_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=self.cwd,
            env=env,
            bufsize=0,
        )

    def _cleanup_process(self) -> None:
        process = self.process
        if process is None:
            return
        if hasattr(process, "isalive"):
            try:
                process.close(force=True)
            finally:
                self.process = None
            return
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2.0)
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            close = getattr(process, "close", None)
            if callable(close):
                close()
            else:
                for stream in (process.stdin, process.stdout):
                    if stream is not None:
                        stream.close()
            self.process = None

    def _read_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        while self._running and self.process:
            try:
                if hasattr(self.process, "isalive"):
                    chunk = self.process.read(2048)
                    if isinstance(chunk, str):
                        chunk = chunk.encode("utf-8")
                else:
                    stdout = self.process.stdout
                    chunk = (
                        stdout.read1(2048)
                        if hasattr(stdout, "read1")
                        else stdout.read(2048)
                    )
                if not chunk:
                    break
                if self._output_callback:
                    try:
                        self._output_callback(chunk)
                    except Exception:
                        pass
                if self.queue is not None and loop is not None and loop.is_running():
                    loop.call_soon_threadsafe(self.queue.put_nowait, chunk)
            except Exception:
                break
        self._running = False

    def write(self, data: bytes | str) -> None:
        if (
            not self._running
            or self.process is None
            or (not hasattr(self.process, "isalive") and not self.process.stdin)
        ):
            return
        try:
            raw = data.encode("utf-8") if isinstance(data, str) else data
            if hasattr(self.process, "isalive"):
                raw = raw.replace(b"\r\n", b"\r").replace(b"\n", b"\r")
                self.process.write(raw.decode("utf-8"))
            else:
                self.process.stdin.write(raw)
                self.process.stdin.flush()
        except (BrokenPipeError, EOFError, OSError, UnicodeDecodeError):
            self._running = False

    def resize(self, cols: int, rows: int) -> None:
        self._validate_size(cols, rows)
        if self.process is not None and hasattr(self.process, "setwinsize"):
            self.process.setwinsize(rows, cols)
        self.cols = cols
        self.rows = rows

    def is_alive(self) -> bool:
        if not self._running or self.process is None:
            return False
        return (
            self.process.isalive()
            if hasattr(self.process, "isalive")
            else self.process.poll() is None
        )

    def close(self) -> None:
        self._running = False
        self._cleanup_process()
        if self._reader_thread and self._reader_thread.is_alive():
            self._reader_thread.join(timeout=2.0)
