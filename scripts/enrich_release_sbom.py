"""Bind a locked Python CycloneDX BOM to the exact Windows release files."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any
from urllib.parse import quote


_CARGO_MANIFESTS = {
    "src-tauri": (Path("src-tauri/Cargo.toml"), "custom-protocol"),
    "geometry": (Path("crates/scan2cad-geometry-core/Cargo.toml"), None),
}
_CARGO_TARGET = "x86_64-pc-windows-msvc"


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


def _cargo_metadata(manifest: Path, features: str | None) -> tuple[dict[str, Any] | None, str | None]:
    command = [
        "cargo", "metadata", "--format-version", "1", "--frozen",
        "--filter-platform", _CARGO_TARGET, "--manifest-path", str(manifest),
    ]
    if features:
        command.extend(["--features", features])
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        metadata = json.loads(result.stdout)
        if not isinstance(metadata, dict) or not isinstance(metadata.get("resolve"), dict):
            raise ValueError("invalid cargo metadata")
        return metadata, None
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError):
        return None, "cargo-metadata-unavailable"


def _cargo_ref(package: dict[str, Any]) -> str:
    source = package.get("source") or "workspace"
    return f"pkg:cargo/{quote(package['name'], safe='')}@{quote(package['version'], safe='')}?source={quote(source, safe='')}"


def _merge_cargo_graph(bom: dict[str, Any], manifest_name: str, metadata: dict[str, Any]) -> str:
    resolve = metadata.get("resolve")
    packages = metadata.get("packages")
    if not isinstance(resolve, dict) or not isinstance(packages, list):
        raise ValueError("INVALID_CARGO_METADATA")
    package_by_id = {package["id"]: package for package in packages if isinstance(package, dict) and isinstance(package.get("id"), str)}
    root_id = resolve.get("root")
    nodes = resolve.get("nodes")
    if not isinstance(root_id, str) or root_id not in package_by_id or not isinstance(nodes, list):
        raise ValueError("INVALID_CARGO_METADATA")
    node_by_id = {node["id"]: node for node in nodes if isinstance(node, dict) and isinstance(node.get("id"), str)}
    if root_id not in node_by_id:
        raise ValueError("INVALID_CARGO_METADATA")

    scope_by_id: dict[str, set[str]] = {root_id: {"runtime"}}
    pending = [(root_id, frozenset({"runtime"}))]
    visited: set[tuple[str, frozenset[str]]] = set()
    while pending:
        node_id, inherited_scope = pending.pop()
        if (node_id, inherited_scope) in visited:
            continue
        visited.add((node_id, inherited_scope))
        node = node_by_id.get(node_id, {})
        for dependency in node.get("deps", []):
            target_id = dependency.get("pkg")
            if target_id not in node_by_id or target_id not in package_by_id:
                continue
            kinds = dependency.get("dep_kinds") or [{"kind": None}]
            for kind_record in kinds:
                edge_kind = kind_record.get("kind")
                edge_scope = "runtime" if edge_kind is None else edge_kind
                if edge_scope not in {"runtime", "build", "dev"}:
                    continue
                scopes = set(inherited_scope) - {"runtime"}
                if edge_scope != "runtime":
                    scopes.add(edge_scope)
                if not scopes:
                    scopes.add("runtime")
                scope = frozenset(scopes)
                scope_by_id.setdefault(target_id, set()).update(scopes)
                pending.append((target_id, scope))

    components: list[dict[str, Any]] = []
    dependencies: list[dict[str, Any]] = []
    for package_id, scopes in scope_by_id.items():
        package = package_by_id[package_id]
        ref = _cargo_ref(package)
        component_type = "application" if any(
            "bin" in target.get("kind", []) for target in package.get("targets", [])
        ) else "library"
        components.append({
            "type": component_type,
            "bom-ref": ref,
            "name": package["name"],
            "version": package["version"],
            "purl": ref,
            "properties": [
                {"name": "scan2cad:dependency-kinds", "value": ",".join(sorted(scopes))},
                {"name": "scan2cad:cargo-manifest", "value": manifest_name},
                {"name": "scan2cad:license-review", "value": "UNVERIFIED"},
            ],
        })
        node = node_by_id[package_id]
        child_refs = sorted({
            _cargo_ref(package_by_id[dependency["pkg"]])
            for dependency in node.get("deps", [])
            if dependency.get("pkg") in package_by_id and dependency.get("pkg") in scope_by_id
        })
        dependencies.append({"ref": ref, "dependsOn": child_refs})

    existing_components = bom.get("components")
    if not isinstance(existing_components, list):
        existing_components = []
        bom["components"] = existing_components
    known_refs = {item.get("bom-ref") for item in existing_components if isinstance(item, dict)}
    existing_components.extend(item for item in components if item["bom-ref"] not in known_refs)
    existing_dependencies = bom.get("dependencies")
    if not isinstance(existing_dependencies, list):
        existing_dependencies = []
        bom["dependencies"] = existing_dependencies
    dependencies_by_ref = {item.get("ref"): item for item in existing_dependencies if isinstance(item, dict)}
    for item in dependencies:
        current = dependencies_by_ref.get(item["ref"])
        if current is None:
            existing_dependencies.append(item)
            dependencies_by_ref[item["ref"]] = item
        else:
            existing_child_refs = current.get("dependsOn")
            if not isinstance(existing_child_refs, list):
                existing_child_refs = []
            current["dependsOn"] = sorted(
                set(existing_child_refs) | set(item["dependsOn"])
            )
    return _cargo_ref(package_by_id[root_id])


def build_release_sbom(
    input_bom_path: Path,
    sidecar_path: Path,
    installer_path: Path,
    lock_path: Path,
    output_bom_path: Path,
    sidecar_name: str | None = None,
    cargo_metadata: dict[str, dict[str, Any] | None] | None = None,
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
    repo_root = Path(__file__).resolve().parents[1]
    cargo_graphs: dict[str, tuple[str, dict[str, Any] | None, str | None]] = {}
    cargo_root_refs: list[str] = []
    for manifest_name, (relative_manifest, features) in _CARGO_MANIFESTS.items():
        manifest = repo_root / relative_manifest
        manifest_lock = _required_file(manifest.with_name("Cargo.lock"), f"{manifest_name} Cargo.lock")
        metadata = cargo_metadata.get(manifest_name) if cargo_metadata is not None else None
        error = None
        if cargo_metadata is None:
            metadata, error = _cargo_metadata(manifest, features)
        elif manifest_name not in cargo_metadata or metadata is None:
            error = "cargo-metadata-unavailable"
        cargo_graphs[manifest_name] = (_sha256(manifest_lock), metadata, error)
        if metadata is not None:
            cargo_root_refs.append(_merge_cargo_graph(bom, manifest_name, metadata))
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
        "scan2cad:cargo-graph-status": "complete" if all(graph[1] is not None for graph in cargo_graphs.values()) else "incomplete",
    }
    for manifest_name, (cargo_lock_hash, metadata, error) in cargo_graphs.items():
        release_properties[f"scan2cad:cargo-{manifest_name}-lock-sha256"] = cargo_lock_hash
        release_properties[f"scan2cad:cargo-{manifest_name}-graph-status"] = "complete" if metadata is not None else "incomplete"
        features = "default,custom-protocol" if manifest_name == "src-tauri" else "default"
        release_properties[f"scan2cad:cargo-{manifest_name}-features"] = features
        release_properties[f"scan2cad:cargo-{manifest_name}-target"] = _CARGO_TARGET
        if error:
            release_properties[f"scan2cad:cargo-{manifest_name}-graph-error"] = error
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
    root_dependency["dependsOn"] = list(dict.fromkeys([*current_refs, *artifact_refs, *cargo_root_refs]))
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

    return {
        "output": output,
        "sha256": _sha256(output),
        "release_hashes": release_hashes,
        "lock_sha256": lock_hash,
        "cargo_graph_status": release_properties["scan2cad:cargo-graph-status"],
    }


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
        "cargo_graph_status": result["cargo_graph_status"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
