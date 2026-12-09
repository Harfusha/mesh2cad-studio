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
    if frozen:
        match args[:2]:
            case ["-m", "scan2cad_recovery.preview_worker"]:
                from scan2cad_recovery import preview_worker

                return preview_worker.main(args[2:])
            case ["-m", "scan2cad_recovery.analysis_worker"]:
                from scan2cad_recovery import analysis_worker

                return analysis_worker.main(args[2:])
            case ["-m", "scan2cad_recovery.cad_worker"]:
                from scan2cad_recovery import cad_worker

                return cad_worker.main(args[2:])
            case ["-m", "scan2cad_recovery.design_geometry_worker"]:
                from scan2cad_recovery import design_geometry_worker

                return design_geometry_worker.main(args[2:])
            case ["-m", "scan2cad_recovery.design_worker"]:
                from scan2cad_recovery import design_worker

                return design_worker.main(args[2:])
    return main(args)


if __name__ == "__main__":
    sys.exit(run(frozen=getattr(sys, "frozen", False)))
