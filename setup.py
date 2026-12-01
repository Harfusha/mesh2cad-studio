import atexit
from pathlib import Path
import platform
import struct
import subprocess
import sys

from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_py import build_py


class BuildMetadata(build_py):
    def run(self):
        root = Path(__file__).resolve().parent
        metadata = root / "scan2cad-build-metadata.json"
        if not metadata.exists():
            subprocess.run(
                [
                    sys.executable,
                    str(root / "scripts" / "generate_build_metadata.py"),
                    "--root",
                    str(root),
                    "--output",
                    str(metadata),
                ],
                check=True,
            )
            atexit.register(metadata.unlink, missing_ok=True)
        super().run()


class WindowsNativeDistribution(Distribution):
    def has_ext_modules(self):
        return True


class WindowsWheel(bdist_wheel):
    def get_tag(self):
        _, _, platform_tag = super().get_tag()
        if platform_tag != "win_amd64":
            raise RuntimeError("Scan2CAD's bundled native library requires Windows x64")
        return "py3", "none", platform_tag


if "bdist_wheel" in sys.argv and (
    sys.platform != "win32"
    or platform.machine().lower() not in ("amd64", "x86_64")
    or struct.calcsize("P") != 8
):
    raise RuntimeError("Scan2CAD's bundled native library requires Windows x64")

setup(
    cmdclass={"build_py": BuildMetadata, "bdist_wheel": WindowsWheel},
    distclass=WindowsNativeDistribution,
)
