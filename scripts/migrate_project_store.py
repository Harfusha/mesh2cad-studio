from __future__ import annotations

import argparse
from pathlib import Path

from scan2cad_recovery.store_schema import migrate_project_store


def main() -> None:
    parser = argparse.ArgumentParser(description="Explicitly migrate a Scan2CAD project store.")
    parser.add_argument("project_root", type=Path)
    args = parser.parse_args()
    if not (args.project_root / "project.sqlite").is_file():
        parser.error("project_root must contain an existing project.sqlite")
    migrate_project_store(args.project_root)
    print(f"Project store is up to date: {args.project_root / 'project.sqlite'}")


if __name__ == "__main__":
    main()
