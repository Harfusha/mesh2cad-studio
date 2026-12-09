from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from typing import Any
import pytest
from scripts.enrich_release_sbom import build_release_sbom

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[1]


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
        root_id = "path+file:///repo/src-tauri#scan2cad-studio@1.0.0"
        runtime_id = "registry+https://example.invalid#index#runtime-lib@1.2.0"
        build_id = "registry+https://example.invalid#index#build-tool@2.0.0"
        dev_id = "registry+https://example.invalid#index#dev-tool@3.0.0"
        dev_build_id = "registry+https://example.invalid#index#dev-build-tool@4.0.0"
        self.cargo_metadata: dict[str, dict[str, Any] | None] = {
            "src-tauri": {
                "packages": [
                    {"id": root_id, "name": "scan2cad-studio", "version": "1.0.0", "source": None, "targets": [{"kind": ["bin"]}]},
                    {"id": runtime_id, "name": "runtime-lib", "version": "1.2.0", "source": "registry+https://example.invalid#index"},
                    {"id": build_id, "name": "build-tool", "version": "2.0.0", "source": "registry+https://example.invalid#index"},
                    {"id": dev_id, "name": "dev-tool", "version": "3.0.0", "source": "registry+https://example.invalid#index"},
                    {"id": dev_build_id, "name": "dev-build-tool", "version": "4.0.0", "source": "registry+https://example.invalid#index"},
                    {"id": "locked-only", "name": "locked-only", "version": "9.9.9", "source": "registry+https://example.invalid#index"},
                ],
                "resolve": {
                    "root": root_id,
                    "nodes": [
                        {"id": root_id, "deps": [
                            {"pkg": runtime_id, "dep_kinds": [{"kind": None}]},
                            {"pkg": build_id, "dep_kinds": [{"kind": "build"}]},
                            {"pkg": dev_id, "dep_kinds": [{"kind": "dev"}]},
                        ]},
                        {"id": runtime_id, "deps": []},
                        {"id": build_id, "deps": []},
                        {"id": dev_id, "deps": [{"pkg": dev_build_id, "dep_kinds": [{"kind": "build"}]}]},
                        {"id": dev_build_id, "deps": []},
                    ],
                },
            },
            "geometry": {
                "packages": [{"id": "geometry-root", "name": "scan2cad-geometry-core", "version": "0.1.0", "source": None, "targets": [{"kind": ["cdylib", "rlib"]}]}],
                "resolve": {"root": "geometry-root", "nodes": [{"id": "geometry-root", "deps": []}]},
            },
        }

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
            self.input_bom, self.sidecar, self.installer, self.lock, self.output_bom,
            cargo_metadata=self.cargo_metadata,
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
        self.assertIn(components["scan2cad-studio"]["bom-ref"], root_dependencies)
        self.assertIn(components["scan2cad-geometry-core"]["bom-ref"], root_dependencies)
        self.assertEqual(components["scan2cad-studio"]["type"], "application")
        self.assertEqual(components["scan2cad-geometry-core"]["type"], "library")
        tauri_edges = next(
            item["dependsOn"] for item in bom["dependencies"]
            if item["ref"] == components["scan2cad-studio"]["bom-ref"]
        )
        self.assertIn(components["runtime-lib"]["bom-ref"], tauri_edges)
        self.assertIn(components["build-tool"]["bom-ref"], tauri_edges)
        self.assertNotIn("locked-only", components)
        self.assertEqual(components["runtime-lib"]["properties"][0]["value"], "runtime")
        self.assertEqual(components["build-tool"]["properties"][0]["value"], "build")
        self.assertEqual(components["dev-tool"]["properties"][0]["value"], "dev")
        self.assertEqual(components["dev-build-tool"]["properties"][0]["value"], "build,dev")
        self.assertEqual(components["runtime-lib"]["properties"][2]["value"], "UNVERIFIED")
        self.assertEqual(props["scan2cad:cargo-graph-status"], "complete")
        self.assertEqual(props["scan2cad:cargo-src-tauri-features"], "default,custom-protocol")
        self.assertEqual(props["scan2cad:cargo-src-tauri-target"], "x86_64-pc-windows-msvc")
        self.assertEqual(
            props["scan2cad:cargo-src-tauri-lock-sha256"],
            hashlib.sha256((ROOT / "src-tauri" / "Cargo.lock").read_bytes()).hexdigest(),
        )
        self.assertNotIn(str(self.temp_root), self.output_bom.read_text(encoding="utf-8"))

    def test_refuses_non_cyclonedx_input(self) -> None:
        self.input_bom.write_text('{"bomFormat":"Other","specVersion":"1.5"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "INVALID_CYCLONEDX_BOM"):
            build_release_sbom(
                self.input_bom, self.sidecar, self.installer, self.lock, self.output_bom
            )

    def test_missing_cargo_metadata_marks_graph_incomplete_without_using_lock_packages(self) -> None:
        geometry_metadata = self.cargo_metadata["geometry"]
        assert geometry_metadata is not None
        build_release_sbom(
            self.input_bom, self.sidecar, self.installer, self.lock, self.output_bom,
            cargo_metadata={"src-tauri": None, "geometry": geometry_metadata},
        )
        bom = json.loads(self.output_bom.read_text(encoding="utf-8"))
        root = bom["metadata"]["component"]
        props = {item["name"]: item["value"] for item in root["properties"]}
        self.assertEqual(props["scan2cad:cargo-graph-status"], "incomplete")
        self.assertEqual(props["scan2cad:cargo-src-tauri-graph-status"], "incomplete")
        self.assertEqual(props["scan2cad:cargo-src-tauri-graph-error"], "cargo-metadata-unavailable")
        self.assertFalse(any(item.get("name") == "locked-only" for item in bom["components"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
