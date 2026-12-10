"""Exercise the actual PCVR capture bridge against a local fault fixture."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        sys.platform != "win32"
        or not os.environ.get("SCAN2CAD_TEST_UNITY_PROJECT")
        or not os.environ.get("SCAN2CAD_UNITY_EDITOR"),
        reason="set SCAN2CAD_TEST_UNITY_PROJECT and SCAN2CAD_UNITY_EDITOR for isolated Windows Unity",
    ),
]

_ROOT = Path(__file__).resolve().parents[1]
_PREFIX = "/api/v1/projects/project-000000000000000000000001/cad/candidates/cad-"
_REPLACEMENT = b"ISO-10303-21; Synthetic STEP fixture"


def test_capture_bridge_retains_export_and_recovers_from_malformed_response(tmp_path: Path) -> None:
    editor = Path(os.environ["SCAN2CAD_UNITY_EDITOR"]).resolve(strict=True)
    project = Path(os.environ["SCAN2CAD_TEST_UNITY_PROJECT"]).resolve(strict=True)
    for name in ("QuestCaptureBridge.cs", "Editor/QuestCaptureBridgeChecks.cs"):
        relative = Path("Assets/Scan2CAD") / name
        assert (project / relative).read_text(encoding="utf-8") == (_ROOT / "pcvr" / relative).read_text(
            encoding="utf-8"
        ), f"The isolated Unity project must contain the current {relative}"

    token = secrets.token_urlsafe(42)
    events: list[str] = []
    checksum = hashlib.sha256(_REPLACEMENT).hexdigest()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *args: object) -> None:
            pass

        def reply(self, status: int, content: bytes, digest: str = "") -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            if digest:
                self.send_header("X-Content-SHA256", digest)
            self.end_headers()
            self.wfile.write(content)

        def authorized(self) -> bool:
            if self.headers.get("Authorization") == "Bearer " + token and self.path.startswith(_PREFIX):
                return True
            self.reply(403, b"{}")
            return False

        def do_GET(self) -> None:
            if not self.authorized():
                return
            if self.path.endswith("/artifacts/model.step"):
                attempt = events.count("export")
                events.append("export")
                if attempt == 0:
                    self.reply(503, b'{"detail":"retry"}')
                elif attempt == 1:
                    self.reply(200, b"truncated body", checksum)
                else:
                    self.reply(200, _REPLACEMENT, checksum)
            elif re.fullmatch(re.escape(_PREFIX) + r"[0-9a-f]{24}", self.path):
                first = "parameter-read" not in events
                events.append("parameter-read")
                self.reply(200, b"{unclosed" if first else b'{"parameter_values":{"hole_diameter":5.0}}')
            else:
                self.reply(404, b"{}")

        def do_POST(self) -> None:
            if not self.authorized():
                return
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if self.path.endswith("/parameter-changes/propose"):
                events.append("parameter-propose")
                self.reply(409, b'{"detail":"stale revision fixture"}')
            else:
                self.reply(404, b"{}")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        logfile = tmp_path / "pcvr-capture-bridge.log"
        try:
            result = subprocess.run(
                [str(editor), "-batchmode", "-nographics", "-projectPath", str(project),
                 "-executeMethod", "Scan2CAD.EditorTools.QuestCaptureBridgeChecks.Run", "-logFile", str(logfile)],
                env={
                    **os.environ,
                    "SCAN2CAD_PCVR_SERVER": f"http://127.0.0.1:{server.server_port}",
                    "SCAN2CAD_SESSION_TOKEN": token,
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=180,
                check=False,
            )
        finally:
            server.shutdown()
            server_thread.join(10)
        assert not server_thread.is_alive()

    assert result.returncode == 0, f"Unity capture check exited {result.returncode}. See {logfile}"
    log = logfile.read_text(encoding="utf-8", errors="replace")
    assert "PCVR capture bridge checks passed" in log
    assert not re.search(r"QuestCaptureBridgeChecks\.cs.*warning CS", log)
    assert events == ["export", "export", "export", "parameter-read", "parameter-read", "parameter-propose"]