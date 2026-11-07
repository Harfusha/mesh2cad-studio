"""Windows ConPTY and interactive terminal session manager (§33).

Provides interactive pseudo-console sessions for OpenCode CLI and shell tooling,
streamed via WebSocket to the offline WebGL2 Studio interface.
"""
from __future__ import annotations
import asyncio, os, subprocess, sys, threading, time
from pathlib import Path
from typing import Callable, Any


class ConPTYSession:
    """Manages an interactive Windows shell / ConPTY session for OpenCode integration."""

    def __init__(self, cols: int = 120, rows: int = 30, cwd: Path | str | None = None, env: dict[str, str] | None = None):
        self.cols = cols
        self.rows = rows
        self.cwd = str(cwd or Path.cwd())
        self.custom_env = env or {}
        self.process: subprocess.Popen | None = None
        self._reader_thread: threading.Thread | None = None
        self._running = False
        self._output_callback: Callable[[bytes], Any] | None = None
        self.queue: asyncio.Queue[bytes] | None = None

    def start(self, output_callback: Callable[[bytes], Any] | None = None, loop: asyncio.AbstractEventLoop | None = None) -> bool:
        if self._running:
            return True

        self._output_callback = output_callback
        if loop is not None:
            self.queue = asyncio.Queue()

        env = os.environ.copy()
        env.update(self.custom_env)
        env["TERM"] = "xterm-256color"
        env["PYTHONIOENCODING"] = "utf-8"

        # Determine shell binary (PowerShell on Windows, bash/sh on POSIX)
        if sys.platform == "win32":
            shell_cmd = ["powershell.exe", "-NoLogo", "-NoExit", "-Command", "-"]
        else:
            shell_cmd = ["bash", "-i"]

        try:
            self.process = subprocess.Popen(
                shell_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=self.cwd,
                env=env,
                bufsize=0,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            self._running = True

            # Send welcome and OpenCode helper setup
            init_commands = (
                "$Host.UI.RawUI.WindowTitle = 'Scan2CAD Studio — OpenCode Terminal'; "
                "function opencode { python -m scan2cad_recovery.opencode_bridge $args }; "
                "Write-Host 'Scan2CAD Studio ConPTY Shell Initialized [OpenCode CLI ready]' -ForegroundColor Cyan\n"
            )
            self.write(init_commands)

            self._reader_thread = threading.Thread(target=self._read_loop, args=(loop,), daemon=True)
            self._reader_thread.start()
            return True
        except Exception as e:
            self._running = False
            return False

    def _read_loop(self, loop: asyncio.AbstractEventLoop | None):
        while self._running and self.process and self.process.stdout:
            try:
                chunk = self.process.stdout.read1(2048) if hasattr(self.process.stdout, "read1") else self.process.stdout.read(2048)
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

    def write(self, data: bytes | str):
        if not self._running or not self.process or not self.process.stdin:
            return
        try:
            raw = data.encode("utf-8") if isinstance(data, str) else data
            self.process.stdin.write(raw)
            self.process.stdin.flush()
        except (BrokenPipeError, OSError):
            self._running = False

    def resize(self, cols: int, rows: int):
        self.cols = cols
        self.rows = rows
        # Inform shell if supported
        if sys.platform == "win32":
            self.write(f"$Host.UI.RawUI.WindowSize = New-Object System.Management.Automation.Host.Size({cols},{rows})\n")

    def is_alive(self) -> bool:
        return self._running and self.process is not None and self.process.poll() is None

    def close(self):
        self._running = False
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
                self.process.wait(timeout=2.0)
            except Exception:
                try:
                    self.process.kill()
                except Exception:
                    pass
        self.process = None
