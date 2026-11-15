from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import pytest
pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from enrich_release_sbom import build_release_sbom


class ReleaseSbomTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_root = Path(tempfile.mkdtemp(prefix="scan2cad-sbom-test-"))
        self.input_bom = self.temp_root / "dependencies.cdx.json"
        self.output_bom = self.temp_root / "release.cdx.json"
        self.sidecar = self.temp_root / "scan2cad-server.exe"
        self.installer = self.temp_root / "Scan2CAD-Studio-setup.exe"
        self.lock = self.temp_root / "uv.lock"
        self.input_bom.write_text(json.dumps({
            "bomFormat": "CycloneDX",
            "specVersion": "1.5",
            "version": 1,
            "metadata": {
                "component": {
                    "type": "application",
                    "name": "Scan2CAD Studio",
                    "version": "1.0.0",
                    "bom-ref": "pkg:generic/scan2cad-studio@1.0.0",
                }
            },
            "components": [{
                "type": "library",
                "name": "example-dependency",
                "version": "2.3.4",
                "bom-ref": "pkg:pypi/example-dependency@2.3.4",
                "purl": "pkg:pypi/example-dependency@2.3.4",
            }],
            "dependencies": [{
                "ref": "pkg:generic/scan2cad-studio@1.0.0",
                "dependsOn": ["pkg:pypi/example-dependency@2.3.4"],
            }],
        }), encoding="utf-8")
        self.sidecar.write_bytes(b"frozen sidecar")
        self.installer.write_bytes(b"fresh installer")
        self.lock.write_text("version = 1\n", encoding="utf-8")

    def tearDown(self) -> None:
        temp_root = Path(tempfile.gettempdir()).resolve()
        resolved = self.temp_root.resolve()
        if temp_root not in resolved.parents or not resolved.name.startswith("scan2cad-sbom-test-"):
            raise RuntimeError("Refusing to remove test data outside its unique temporary directory")
        for child in resolved.iterdir():
            if child.is_file() or child.is_symlink():
                child.unlink()
            else:
                raise RuntimeError("Unexpected nested test directory; refusing recursive deletion")
        resolved.rmdir()

    def test_binds_dependency_bom_to_locked_sidecar_and_installer_hashes(self) -> None:
        build_release_sbom(
            self.input_bom, self.sidecar, self.installer, self.lock, self.output_bom
        )

        bom = json.loads(self.output_bom.read_text(encoding="utf-8"))
        root = bom["metadata"]["component"]
        props = {item["name"]: item["value"] for item in root["properties"]}
        sidecar_hash = hashlib.sha256(self.sidecar.read_bytes()).hexdigest()
        installer_hash = hashlib.sha256(self.installer.read_bytes()).hexdigest()
        lock_hash = hashlib.sha256(self.lock.read_bytes()).hexdigest()

        self.assertEqual(props["scan2cad:uv-lock-sha256"], lock_hash)
        self.assertEqual(props["scan2cad:sidecar-sha256"], sidecar_hash)
        self.assertEqual(props["scan2cad:installer-sha256"], installer_hash)
        components = {component["name"]: component for component in bom["components"]}
        self.assertEqual(components[self.sidecar.name]["hashes"][0]["content"], sidecar_hash)
        self.assertEqual(components[self.installer.name]["hashes"][0]["content"], installer_hash)
        root_dependencies = next(
            item["dependsOn"] for item in bom["dependencies"] if item["ref"] == root["bom-ref"]
        )
        self.assertIn(components[self.sidecar.name]["bom-ref"], root_dependencies)
        self.assertIn(components[self.installer.name]["bom-ref"], root_dependencies)
        self.assertNotIn(str(self.temp_root), self.output_bom.read_text(encoding="utf-8"))

    def test_refuses_non_cyclonedx_input(self) -> None:
        self.input_bom.write_text('{"bomFormat":"Other","specVersion":"1.5"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "INVALID_CYCLONEDX_BOM"):
            build_release_sbom(
                self.input_bom, self.sidecar, self.installer, self.lock, self.output_bom
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
