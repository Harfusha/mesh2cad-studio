"""Generate a source inventory from repository locks, without probing installed packages."""

from __future__ import annotations

import json
from pathlib import Path
import re
import tomllib
from typing import Any


REPOSITORY_URL = "https://github.com/Harfusha/mesh2cad-studio"
UNVERIFIED_LICENSE = "UNVERIFIED"


def _read_toml(root: Path, relative: str) -> dict[str, Any]:
    return tomllib.loads((root / relative).read_text(encoding="utf-8"))


def _python_name(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    if match is None:
        raise ValueError(f"Invalid Python dependency: {requirement!r}")
    return re.sub(r"[-_.]+", "-", match.group(1)).lower()


def _locked_package(
    lock: dict[str, Any], name: str, source: str, version: str | None = None
) -> dict[str, Any]:
    matches = [
        item
        for item in lock.get("package", [])
        if item.get("name") == name
        and (version is None or item.get("version") == version)
    ]
    if not matches:
        raise ValueError(f"{name} is missing from {source}")
    if len(matches) != 1:
        raise ValueError(
            f"{name} is ambiguous in {source}; select its locked dependency edge"
        )
    result: dict[str, Any] = matches[0]
    if not isinstance(result.get("version"), str) or not result["version"]:
        raise ValueError(f"{name} has no version in {source}")
    return result


def _entry(
    name: str,
    package: str,
    category: str,
    version: str,
    version_source: str,
    url: str,
    notes: str,
    scopes: list[str],
    ecosystem: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "package": package,
        "category": category,
        "version": version,
        "version_source": version_source,
        "license": UNVERIFIED_LICENSE,
        "url": url,
        "notes": notes,
        "compliance_checked": False,
        "scopes": scopes,
        "ecosystem": ecosystem,
    }


def _python_dependencies(
    project_data: dict[str, Any], lock: dict[str, Any]
) -> list[dict[str, Any]]:
    project = project_data["project"]
    package = _python_name(project["name"])
    app = _locked_package(lock, package, "uv.lock")
    if app["version"] != project["version"]:
        raise ValueError(
            "Application version differs between pyproject.toml and uv.lock"
        )
    result = [
        _entry(
            "Scan2CAD Python engine",
            package,
            "application",
            project["version"],
            "pyproject.toml + uv.lock",
            REPOSITORY_URL,
            "Python engine version; distinct from the desktop product version.",
            ["application"],
            "python",
        )
    ]
    declared: dict[str, dict[str, set[str]]] = {}
    groups = {"runtime": project.get("dependencies", [])}
    groups.update(
        (f"extra:{name}", requirements)
        for name, requirements in project.get("optional-dependencies", {}).items()
    )
    groups["build-system"] = project_data.get("build-system", {}).get("requires", [])
    for scope, requirements in groups.items():
        for requirement in requirements:
            item = declared.setdefault(
                _python_name(requirement), {"scopes": set(), "requirements": set()}
            )
            item["scopes"].add(scope)
            item["requirements"].add(requirement)

    # OCP is a selected transitive dependency because its distribution name differs
    # from its Python import name. This is not a traversal of every transitive wheel.
    if "cadquery" in declared:
        cadquery = _locked_package(lock, "cadquery", "uv.lock")
        if not any(
            item.get("name") == "cadquery-ocp"
            for item in cadquery.get("dependencies", [])
        ):
            raise ValueError(
                "cadquery-ocp is missing from CadQuery's uv.lock dependencies"
            )
        declared.setdefault("cadquery-ocp", {"scopes": set(), "requirements": set()})[
            "scopes"
        ].add("transitive:cadquery")

    for package, details in sorted(declared.items()):
        locked = _locked_package(lock, package, "uv.lock")
        scopes = sorted(details["scopes"])
        notes = (
            "Declared selection; actual bundled files depend on the release artifact."
        )
        name = package
        category = "python_dependency"
        if package == "cadquery-ocp":
            name = "OCP (cadquery-ocp distribution)"
            category = "cad_kernel"
            notes = "Selected CadQuery dependency; the Python import is OCP, not the distribution ocp."
        elif package == "torch":
            name = "PyTorch"
            notes = "GPU extra; the Windows build recipe selects this extra."
        entry = _entry(
            name,
            package,
            category,
            locked["version"],
            "uv.lock",
            f"https://pypi.org/project/{package}/",
            notes,
            scopes,
            "python",
        )
        entry["declared_requirements"] = sorted(details["requirements"])
        result.append(entry)
    return result


def _desktop_dependencies(
    cargo: dict[str, Any], lock: dict[str, Any]
) -> list[dict[str, Any]]:
    package = cargo["package"]
    source = "src-tauri/Cargo.lock"
    app = _locked_package(lock, package["name"], source, package["version"])
    result = [
        _entry(
            "Scan2CAD desktop",
            package["name"],
            "application",
            package["version"],
            "src-tauri/Cargo.toml + src-tauri/Cargo.lock",
            REPOSITORY_URL,
            "Windows desktop product version; bundled Python sidecar architecture.",
            ["application"],
            "cargo",
        )
    ]
    if package.get("license"):
        result[0]["declared_license"] = package["license"]
        result[0]["license_source"] = "src-tauri/Cargo.toml (declaration, not reviewed)"

    declared: dict[str, set[str]] = {}
    for section in ("dependencies", "build-dependencies", "dev-dependencies"):
        for alias, declaration in cargo.get(section, {}).items():
            name = (
                declaration.get("package", alias)
                if isinstance(declaration, dict)
                else alias
            )
            declared.setdefault(name, set()).add(section)
    for name, scopes in sorted(declared.items()):
        # Cargo.lock can contain several versions of one crate. Follow the root
        # package's dependency reference rather than selecting the first match.
        references = [
            item.split()
            for item in app.get("dependencies", [])
            if item.split()[0] == name
        ]
        if len(references) != 1:
            raise ValueError(
                f"{name} has no unique desktop dependency edge in {source}"
            )
        reference = references[0]
        version = reference[1] if len(reference) > 1 else None
        locked = _locked_package(lock, name, source, version)
        title = (
            f"Tauri {locked['version'].split('.')[0]}.x" if name == "tauri" else name
        )
        result.append(
            _entry(
                title,
                name,
                "desktop_shell" if name == "tauri" else "rust_dependency",
                locked["version"],
                source,
                f"https://crates.io/crates/{name}",
                "Direct desktop dependency; native installation requires artifact-specific verification.",
                sorted(scopes),
                "cargo",
            )
        )
    return result


def _external_components() -> list[dict[str, Any]]:
    return [
        _entry(
            name,
            package,
            category,
            "NOT_PINNED",
            "not in repository dependency locks",
            f"{REPOSITORY_URL}/blob/master/docs/OFFLINE_MODELS_MANIFEST.md",
            "Separately supplied; verify the actual runtime or model artifact and its terms before use.",
            ["optional-external"],
            "external",
        )
        for name, package, category in (
            ("llama.cpp runtime", "llama.cpp", "ai_runtime"),
            ("Ollama runtime", "ollama", "ai_runtime"),
            (
                "Local language/vision model weights",
                "local-model-weights",
                "model_weights",
            ),
        )
    ]


def _render_inventory(manifest: dict[str, Any]) -> str:
    lines = [
        "# Scan2CAD Studio — dependency and license review inventory",
        "",
        "Generated by `python scripts/generate_dependency_manifest.py` from repository",
        "manifests and locks. Versions describe source selections, not packages discovered",
        "on the machine running the generator or proof of a distributed binary.",
        "",
        "This inventory covers direct Python requirements (including extras and build tools),",
        "the selected transitive `cadquery-ocp` dependency, and direct desktop Rust dependencies.",
        "It is **not a complete transitive SBOM or a license audit**. License fields remain",
        "`UNVERIFIED`; no commercial-use, redistribution, notice-completeness or network",
        "isolation conclusion is made. A source manifest declaration is not a license review.",
        "",
        "Sources: [pyproject.toml](../pyproject.toml), [uv.lock](../uv.lock),",
        "[desktop Cargo.toml](../src-tauri/Cargo.toml) and [Cargo.lock](../src-tauri/Cargo.lock).",
        "",
        f"Release target: **{manifest['target_os']}**, Python **{manifest['target_python']}**.",
        f"GPU runtime: {manifest['target_gpu']}.",
        f"Required uv version: `{manifest['uv_required_version']}`.",
        "",
        "The Windows recipe selects `release` and `gpu` extras. Test/quality requirements",
        "are listed for development and are not evidence that those tools ship in the installer.",
        "",
    ]
    for ecosystem, title in (
        ("python", "Python selections"),
        ("cargo", "Desktop Rust selections"),
    ):
        lines.extend(
            [
                f"## {title}",
                "",
                "| Component | Version | Selection | Version source | License review |",
                "|---|---|---|---|---|",
            ]
        )
        for item in manifest["dependencies"]:
            if item["ecosystem"] == ecosystem:
                scopes = ", ".join(f"`{scope}`" for scope in item["scopes"])
                lines.append(
                    f"| [{item['name']}]({item['url']}) | `{item['version']}` | {scopes} | "
                    f"`{item['version_source']}` | {item['license']} |"
                )
        lines.append("")
    lines.extend(
        [
            "## Separately supplied components",
            "",
            "The following optional integrations are outside the Python and Cargo dependency",
            "locks. They are not reported as bundled or installed. The selected model and",
            "runtime may differ between machines; inspect their actual identity and files.",
            "",
            "| Component | Version | License review |",
            "|---|---|---|",
        ]
    )
    for item in manifest["external_components"]:
        lines.append(f"| {item['name']} | `{item['version']}` | {item['license']} |")
    lines.extend(
        [
            "",
            "See [offline model configuration](OFFLINE_MODELS_MANIFEST.md) for runtime setup.",
            "",
            "## Evidence for a particular release",
            "",
            "[build_windows_dist.ps1](../scripts/build_windows_dist.ps1) exports the locked",
            "Python dependency SBOM (`scan2cad-dependencies.cdx.json`) and writes an artifact-bound",
            "`scan2cad-release.cdx.json` beside the NSIS installer. The latter is referenced by",
            "`installer-release-manifest.json` with a size and SHA-256 digest.",
            "Inspect those actual build outputs and the bundled licenses/notices. The generated",
            "SBOM does not by itself establish completeness for native libraries, Rust crates,",
            "PCVR/system components or externally supplied model weights.",
            "",
            "[Packaging architecture](MODULAR_INSTALLER_ARCHITECTURE.md) and",
            "[release evidence](RELEASE_EVIDENCE.md) describe the separate build and acceptance work.",
            "",
        ]
    )
    return "\n".join(lines)


def build_manifest(root: Path) -> dict[str, Any]:
    project_data = _read_toml(root, "pyproject.toml")
    lock = _read_toml(root, "uv.lock")
    cargo = _read_toml(root, "src-tauri/Cargo.toml")
    cargo_lock = _read_toml(root, "src-tauri/Cargo.lock")
    dependencies = _python_dependencies(project_data, lock)
    dependencies.extend(_desktop_dependencies(cargo, cargo_lock))
    environments = project_data.get("tool", {}).get("uv", {}).get("environments", [])
    python_versions = {
        match.group(1)
        for environment in environments
        for match in re.finditer(
            r"python_version\s*==\s*['\"]([^'\"]+)['\"]", environment
        )
    }
    if len(python_versions) != 1 or not all(
        "win32" in item and "AMD64" in item for item in environments
    ):
        raise ValueError(
            "Inventory release target requires one explicit Windows AMD64 Python environment"
        )
    torch = next((item for item in dependencies if item["package"] == "torch"), None)
    cuda = re.search(r"\+cu(\d{2,})", torch["version"]) if torch else None
    target_gpu = "No CUDA runtime version recorded in the selected torch package"
    if cuda:
        digits = cuda.group(1)
        target_gpu = (
            f"Optional NVIDIA acceleration; PyTorch CUDA {digits[:-1]}.{digits[-1]}"
        )
    manifest = {
        "project": "Scan2CAD Studio",
        "spec_version": "v10.0",
        "schema_version": "1.0.0",
        "target_os": "Windows x64 (AMD64)",
        "target_python": next(iter(python_versions)),
        "target_gpu": target_gpu,
        "uv_required_version": project_data["tool"]["uv"]["required-version"],
        "locked_environments": environments,
        "inventory_scope": "Direct Python requirements/extras/build tools, selected OCP dependency, direct desktop Rust dependencies; not a complete SBOM or license review.",
        "dependencies": dependencies,
        "external_components": _external_components(),
    }
    output = root / "docs"
    output.mkdir(parents=True, exist_ok=True)
    (output / "DEPENDENCY_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (output / "LICENSE_INVENTORY.md").write_text(
        _render_inventory(manifest), encoding="utf-8", newline="\n"
    )
    return manifest


if __name__ == "__main__":
    build_manifest(Path(__file__).resolve().parents[1])
