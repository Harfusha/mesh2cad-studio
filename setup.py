import atexit
import platform
import struct
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from setuptools import setup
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


class WindowsWheel(bdist_wheel):
    def finalize_options(self):
        if (
            sys.platform != "win32"
            or platform.machine().lower() not in ("amd64", "x86_64")
            or struct.calcsize("P") != 8
        ):
            raise RuntimeError("Scan2CAD's bundled native library requires Windows x64")
        super().finalize_options()
        self.root_is_pure = False

    def get_tag(self):
        # The bundled x64 DLL uses ctypes and has no Python extension ABI.
        return "py3", "none", "win_amd64"

    def run(self):
        with TemporaryDirectory(prefix="scan2cad-wheel-") as stage:
            build = self.reinitialize_command("build", reinit_subcommands=True)
            build.build_base = str(Path(stage) / "build")
            self.bdist_dir = str(Path(stage) / "wheel")
            super().run()


setup(cmdclass={"build_py": BuildMetadata, "bdist_wheel": WindowsWheel})
