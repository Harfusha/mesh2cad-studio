"""Standalone entrypoint script for Scan2CAD Studio Server (§37)."""
import sys
from scan2cad_recovery.server import main

if __name__ == "__main__":
    sys.exit(main())
