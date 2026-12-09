"""Build the Rust library offline and compare its exports with a candidate wheel."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from scripts.wheel_package_members import wheel_package_member
else:
    from wheel_package_members import wheel_package_member


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    crate = root / "crates/scan2cad-geometry-core"
    source = crate / "src/lib.rs"
    names = sorted(set(re.findall(rb'pub\s+(?:unsafe\s+)?extern\s+"C"\s+fn\s+(s2c_rust_\w+)', source.read_bytes())))
    names = [name.decode() for name in names]
    assert names
    with tempfile.TemporaryDirectory(prefix="scan2cad-rust-rebuild-") as temp:
        target = Path(temp) / "target"
        candidate = Path(temp) / "candidate.dll"
        with zipfile.ZipFile(args.wheel.resolve(strict=True)) as archive:
            candidate.write_bytes(archive.read(wheel_package_member(archive, "scan2cad_recovery/scan2cad_geometry_core.dll")))
        subprocess.run(
            ["cargo", "build", "--manifest-path", str(crate / "Cargo.toml"), "--release", "--offline", "--locked", "--target-dir", str(target)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        built = target / "release/scan2cad_geometry_core.dll"
        code = "import ctypes,json,sys; lib=ctypes.CDLL(sys.argv[1]); print(json.dumps([n for n in json.loads(sys.argv[2]) if not hasattr(lib,n)]))"
        missing = [json.loads(subprocess.check_output([sys.executable, "-c", code, str(dll), json.dumps(names)], text=True))
                   for dll in (built, candidate)]
        result = {"source_sha256": sha(source), "fresh_dll_sha256": sha(built), "candidate_dll_sha256": sha(candidate),
                  "cargo": subprocess.check_output(["cargo", "--version"], text=True).strip(), "source_exports": len(names),
                  "fresh_missing_exports": missing[0], "candidate_missing_exports": missing[1],
                  "method": "offline locked clean release build; ctypes symbol presence only"}
        assert not missing[0]
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
