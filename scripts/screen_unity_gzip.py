"""Verify UnityWebRequest gzip handling against a local compressed JSON response."""

from __future__ import annotations

import gzip
import json
import re
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DEFAULT_UNITY = Path(
    r"C:\Program Files\Unity\Hub\Editor\6000.5.4f1\Editor\Unity.exe"
)
POINT_COUNT = 120_000
PAYLOAD = {
    "schema": "scan2cad.vr.model.v1",
    "xyz_vertices": [float(index % 997) / 10.0 for index in range(POINT_COUNT)],
}
BODY = json.dumps(PAYLOAD, separators=(",", ":")).encode("utf-8")
COMPRESSED = gzip.compress(BODY, compresslevel=1, mtime=0)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    accept_encoding = ""

    def do_GET(self) -> None:
        type(self).accept_encoding = self.headers.get("Accept-Encoding", "")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(COMPRESSED)))
        self.end_headers()
        self.wfile.write(COMPRESSED)

    def log_message(self, *_args) -> None:
        pass


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--unity", type=Path, default=DEFAULT_UNITY)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/superpowers/evidence/quest-unity-gzip-2026-12-01.json"),
    )
    args = parser.parse_args()
    unity = args.unity.resolve(strict=True)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    program = f'''using System;
using UnityEditor;
using UnityEngine;
using UnityEngine.Networking;
[Serializable] public class Payload {{ public string schema; public float[] xyz_vertices; }}
public static class GzipProbe {{
 static UnityWebRequest request;
 public static void Run() {{
  request = UnityWebRequest.Get("http://127.0.0.1:{port}/preview");
  request.timeout = 45;
  request.SendWebRequest();
  EditorApplication.update += Poll;
 }}
 static void Poll() {{
  if (!request.isDone) return;
  EditorApplication.update -= Poll;
  try {{
   var text = request.downloadHandler.text;
   var payload = JsonUtility.FromJson<Payload>(text);
   bool ok = request.result == UnityWebRequest.Result.Success &&
    payload != null && payload.schema == "scan2cad.vr.model.v1" &&
    payload.xyz_vertices != null && payload.xyz_vertices.Length == {POINT_COUNT};
   Debug.Log("S2C_GZIP_RESULT:" + (ok ? "PASS" : "FAIL") + "|" +
    request.result + "|" + request.GetResponseHeader("Content-Encoding") + "|" +
    text.Length + "|" + (payload == null || payload.xyz_vertices == null ? -1 : payload.xyz_vertices.Length));
   request.Dispose();
   EditorApplication.Exit(ok ? 0 : 1);
  }} catch (Exception e) {{
   Debug.LogException(e);
   EditorApplication.Exit(2);
  }}
 }}
}}'''
    try:
        with tempfile.TemporaryDirectory(
            prefix="scan2cad-unity-gzip-", ignore_cleanup_errors=True
        ) as temp:
            project = Path(temp)
            target = project / "Assets/Editor"
            target.mkdir(parents=True)
            (target / "GzipProbe.cs").write_text(program, encoding="utf-8")
            log = project / "unity.log"
            run = subprocess.run(
                [
                    str(unity),
                    "-batchmode",
                    "-nographics",
                    "-projectPath",
                    str(project),
                    "-executeMethod",
                    "GzipProbe.Run",
                    "-logFile",
                    str(log),
                ],
                capture_output=True,
                text=True,
                timeout=240,
            )
            contents = (
                log.read_text(encoding="utf-8", errors="replace")
                if log.exists()
                else run.stderr
            )
            match = re.search(r"S2C_GZIP_RESULT:([^\r\n]+)", contents)
            if match is None:
                raise RuntimeError(f"Unity exit {run.returncode}: {contents[-5000:]}")
            fields = match.group(1).split("|")
            result = {
                "unity_exit_code": run.returncode,
                "unity_result": fields[0],
                "request_result": fields[1],
                "content_encoding": fields[2],
                "decoded_json_characters": int(fields[3]),
                "decoded_vertex_values": int(fields[4]),
                "payload_bytes": len(BODY),
                "gzip_bytes": len(COMPRESSED),
                "request_accept_encoding": Handler.accept_encoding,
                "passed": fields[0] == "PASS" and run.returncode == 0,
            }
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, separators=(",", ":")))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
