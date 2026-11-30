import atexit
from pathlib import Path
import subprocess
import sys

from setuptools import setup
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


setup(cmdclass={"build_py": BuildMetadata})
