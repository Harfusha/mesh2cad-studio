"""Frozen Studio entrypoint; explicit arguments still reach the unified CLI launcher."""
from collections.abc import Sequence
import sys
from scan2cad_recovery.launcher import main


def entrypoint_args(argv: Sequence[str] | None = None, *, frozen: bool = False) -> list[str]:
    args = list(sys.argv[1:] if argv is None else argv)
    if frozen and not args:
        return ["server", "--browser"]
    return args


def run(argv: Sequence[str] | None = None, *, frozen: bool = False) -> int:
    args = entrypoint_args(argv, frozen=frozen)
    if args and args[0] == "--internal-smart-solid-worker":
        from scan2cad_recovery.smart_solid_worker import main as worker_main

        return worker_main(args[1:])
    return main(args)


if __name__ == "__main__":
    sys.exit(run(frozen=getattr(sys, "frozen", False)))
