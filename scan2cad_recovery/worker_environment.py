"""Environment shared by isolated geometry workers.

On Windows, Python resolves its per-user site-packages through APPDATA. Keep
that location so workers can import the same installed dependencies as the
parent process, while continuing to exclude arbitrary caller secrets and
overriding PYTHONPATH with the project root.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping


_ALLOWED_KEYS = frozenset(
    {
        "path",
        "home",
        "userprofile",
        "appdata",
        "systemroot",
        "windir",
        "tmp",
        "temp",
        "ld_library_path",
        "virtual_env",
    }
)


# Reuse the parent onefile extraction for the same bundled executable.
_PYINSTALLER_KEYS = frozenset(
    {"_pyi_archive_file", "_pyi_application_home_dir", "_pyi_parent_process_level"}
)


def sanitized_worker_environment(
    source: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return the bounded worker environment, including Windows user packages."""
    parent = os.environ if source is None else source
    keys = _ALLOWED_KEYS
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        keys |= _PYINSTALLER_KEYS
    env = {key: value for key, value in parent.items() if key.lower() in keys}
    env["PYTHONPATH"] = "."
    return env
