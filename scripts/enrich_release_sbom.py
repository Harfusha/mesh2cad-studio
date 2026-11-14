"""Bind a locked Python CycloneDX BOM to the exact Windows release files."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _required_file(path: Path, label: str) -> Path:
    resolved = path.resolve(strict=True)
    if not resolved.is_file() or resolved.stat().st_size <= 0:
        raise ValueError(f"{label.upper()}_MISSING_OR_EMPTY")
    return resolved


def build_release_sbom(
    input_bom_path: Path,
    sidecar_path: Path,
    installer_path: Path,
    lock_path: Path,
    output_bom_path: Path,
    sidecar_name: str | None = None,
) -> dict[str, Any]:
    """Enrich a CycloneDX 1.5 dependency BOM with hash-bound release artifacts."""
    source = _required_file(Path(input_bom_path), "CycloneDX input")
    sidecar = _required_file(Path(sidecar_path), "sidecar")
    installer = _required_file(Path(installer_path), "installer")
    lock = _required_file(Path(lock_path), "uv lock")
    output = Path(output_bom_path).resolve(strict=False)
    if output in {source, sidecar, installer, lock}:
        raise ValueError("SBOM_OUTPUT_MUST_BE_SEPARATE")

    try:
        bom = json.loads(source.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("INVALID_CYCLONEDX_BOM") from exc
    if not isinstance(bom, dict) or bom.get("bomFormat") != "CycloneDX" or bom.get("specVersion") != "1.5":
        raise ValueError("INVALID_CYCLONEDX_BOM")

    metadata = bom.get("metadata")
    if not isinstance(metadata, dict) or not isinstance(metadata.get("component"), dict):
        raise ValueError("INVALID_CYCLONEDX_ROOT_COMPONENT")
    root = metadata["component"]
    root_ref = root.get("bom-ref")
    if not isinstance(root_ref, str) or not root_ref:
        raise ValueError("INVALID_CYCLONEDX_ROOT_COMPONENT")

    lock_hash = _sha256(lock)
    artifact_records = [
        (sidecar, "sidecar", sidecar_name or sidecar.name),
        (installer, "installer", installer.name),
    ]
    artifact_components: list[dict[str, Any]] = []
    artifact_refs: list[str] = []
    release_hashes: dict[str, str] = {}
    for artifact, role, display_name in artifact_records:
        digest = _sha256(artifact)
        release_hashes[role] = digest
        ref = f"urn:sha256:{digest}"
        artifact_refs.append(ref)
        artifact_components.append({
            "type": "file",
            "bom-ref": ref,
            "name": display_name,
            "hashes": [{"alg": "SHA-256", "content": digest}],
            "properties": [{"name": "scan2cad:artifact-role", "value": role}],
        })

    components = bom.get("components")
    if not isinstance(components, list):
        components = []
    artifact_ref_set = set(artifact_refs)
    bom["components"] = [
        item for item in components
        if not isinstance(item, dict) or item.get("bom-ref") not in artifact_ref_set
    ] + artifact_components

    properties = root.get("properties")
    if not isinstance(properties, list):
        properties = []
    release_properties = {
        "scan2cad:uv-lock-sha256": lock_hash,
        "scan2cad:sidecar-sha256": release_hashes["sidecar"],
        "scan2cad:installer-sha256": release_hashes["installer"],
    }
    property_names = set(release_properties)
    root["properties"] = [
        item for item in properties
        if not isinstance(item, dict) or item.get("name") not in property_names
    ] + [{"name": name, "value": value} for name, value in release_properties.items()]

    dependencies = bom.get("dependencies")
    if not isinstance(dependencies, list):
        dependencies = []
    root_dependency = next(
        (item for item in dependencies if isinstance(item, dict) and item.get("ref") == root_ref),
        None,
    )
    if root_dependency is None:
        root_dependency = {"ref": root_ref, "dependsOn": []}
        dependencies.append(root_dependency)
    current_refs = root_dependency.get("dependsOn")
    if not isinstance(current_refs, list):
        current_refs = []
    root_dependency["dependsOn"] = list(dict.fromkeys([*current_refs, *artifact_refs]))
    bom["dependencies"] = dependencies

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=output.parent,
        prefix=f".{output.name}.", suffix=".tmp", delete=False,
    ) as stream:
        temporary = Path(stream.name)
        json.dump(bom, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    try:
        os.replace(temporary, output)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise

    return {"output": output, "sha256": _sha256(output), "release_hashes": release_hashes, "lock_sha256": lock_hash}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--sidecar", required=True, type=Path)
    parser.add_argument("--installer", required=True, type=Path)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--sidecar-name", default="")
    args = parser.parse_args()
    result = build_release_sbom(args.input, args.sidecar, args.installer, args.lock, args.output, args.sidecar_name or None)
    print(json.dumps({
        "output": str(result["output"]),
        "sha256": result["sha256"],
        "release_hashes": result["release_hashes"],
        "lock_sha256": result["lock_sha256"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
