from __future__ import annotations

import subprocess
from pathlib import Path


def test_repository_has_no_tracked_javascript_sources() -> None:
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.js", "*.jsx", "*.mjs", "*.cjs"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    tracked = [path for path in result.stdout.split("\0") if path]

    assert not tracked, f"Tracked JavaScript sources remain: {tracked}"
