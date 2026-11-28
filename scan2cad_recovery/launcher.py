"""Unified entrypoint for Scan2CAD Studio (§37).

Dispatches between:
1. Server / Studio mode (for desktop Tauri shell and browser GUI)
2. CLI Reconstruct mode (for headless CAD reconstruction pipeline)
"""

from __future__ import annotations
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    # Check for server / studio subcommand
    if argv and argv[0] in ("server", "serve", "studio"):
        from .server import main as server_main

        return server_main(argv[1:])

    # Check for server options
    server_flags = (
        "--port",
        "--token",
        "--browser",
        "--desktop",
        "--data-dir",
        "--enable-terminal",
    )
    if any(
        any(arg == flag or arg.startswith(flag + "=") for flag in server_flags)
        for arg in argv
    ):
        from .server import main as server_main

        return server_main(argv)

    # Check for reconstruct subcommand or direct reconstruct flags
    if argv and argv[0] in ("reconstruct", "cli"):
        from .cli import main as cli_main

        return cli_main(argv[1:])

    # Default to CLI
    from .cli import main as cli_main

    return cli_main(argv)


if __name__ == "__main__":
    sys.exit(main())
