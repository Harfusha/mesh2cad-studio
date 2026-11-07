"""Standalone entrypoint script for Scan2CAD Studio CLI & Desktop Sidecar (§37)."""
import sys
from scan2cad_recovery.launcher import main

if __name__ == "__main__":
    sys.exit(main())
