"""Frozen Studio entrypoint; explicit arguments still reach the unified CLI launcher."""
import sys
from scan2cad_recovery.launcher import main


def entrypoint_args(argv=None, *, frozen: bool = False):
    args = list(sys.argv[1:] if argv is None else argv)
    if frozen and not args:
        return ["studio", "--desktop"]
    return args


def run(argv=None, *, frozen: bool = False):
    return main(entrypoint_args(argv, frozen=frozen))


if __name__ == "__main__":
    sys.exit(run(frozen=getattr(sys, "frozen", False)))
