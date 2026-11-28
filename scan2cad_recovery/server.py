"""Loopback-only offline server with OS-selected port and startup handshake."""

from __future__ import annotations
import argparse, json, os, secrets, signal, socket, threading, webbrowser
from pathlib import Path
import uvicorn
from .api import create_app
from .data_paths import resolve_data_dir


def _install_ctrl_break_handler(server: uvicorn.Server) -> None:
    if os.name == "nt" and hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, lambda *_: setattr(server, "should_exit", True))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument(
        "--port", type=int, default=0, help="0 selects an available loopback port"
    )
    ap.add_argument(
        "--browser",
        action="store_true",
        help="Open studio in default web browser automatically",
    )
    ap.add_argument("--desktop", action="store_true", help="Alias for --browser")
    ap.add_argument(
        "--token",
        type=str,
        default=None,
        help="Bearer security token for local studio API",
    )
    ap.add_argument(
        "--enable-terminal",
        action="store_true",
        help="Enable the authenticated local ConPTY terminal",
    )
    args = ap.parse_args(argv)
    if not 0 <= args.port <= 65535:
        ap.error("Invalid port")
    token = (
        args.token
        or os.environ.get("SCAN2CAD_SESSION_TOKEN")
        or secrets.token_urlsafe(42)
    )
    app = create_app(
        resolve_data_dir(args.data_dir), token, enable_terminal=args.enable_terminal
    )
    # Keep the socket open from binding through Uvicorn startup; avoids a
    # TOCTOU race with other processes claiming the selected ephemeral port.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", args.port))
        sock.listen(128)
        port = sock.getsockname()[1]
        print(
            json.dumps(
                {
                    "status": "LISTEN_SOCKET_BOUND",
                    "listening_host": "127.0.0.1",
                    "port": port,
                }
            ),
            flush=True,
        )
        print(f"Open http://127.0.0.1:{port}/studio/", flush=True)
        if args.browser or args.desktop:

            def _open():
                import time

                time.sleep(0.4)
                webbrowser.open(f"http://127.0.0.1:{port}/studio/")

            threading.Thread(target=_open, daemon=True).start()
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False)
        )
        _install_ctrl_break_handler(server)
        server.run(sockets=[sock])
    finally:
        sock.close()


if __name__ == "__main__":
    main()
