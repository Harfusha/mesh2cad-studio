"""Dispatch explicit standalone commands to the Studio or reconstruction CLI."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from typing import cast


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(description="Scan2CAD standalone")
    parser.add_argument("command", choices=("server", "reconstruct", "workflow"))
    command = parser.parse_args(argv[:1]).command

    if command == "server":
        from .server import main as server_main

        server_entrypoint = cast(Callable[[list[str]], None], server_main)
        return server_entrypoint(argv[1:]) or 0

    if command == "workflow":
        from .workflow_cli import main as workflow_main

        return workflow_main(argv[1:])

    from .cli import main as reconstruct_main

    reconstruct_entrypoint = cast(Callable[[list[str]], int], reconstruct_main)
    return reconstruct_entrypoint(argv[1:])


if __name__ == "__main__":
    sys.exit(main())
