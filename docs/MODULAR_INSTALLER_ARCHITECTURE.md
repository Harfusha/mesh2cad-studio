# Scan2CAD packaging and runtime architecture

This page describes the checked-in build, not a proposed installer split. The
supported release recipe is **Windows x64, Python 3.11, Tauri 1.x, and a bundled
Python sidecar**. Package and product versions are separate: the Python engine is
`0.6.0`, while the desktop/frontend product is `1.0.0`. Version numbers alone do
not establish release acceptance; see [release evidence](RELEASE_EVIDENCE.md).

## What is packaged

| Component | Current implementation | Source of truth |
|---|---|---|
| Desktop shell | Rust/Tauri 1.x, Windows NSIS installer | [Cargo.toml](../src-tauri/Cargo.toml), [tauri.conf.json](../src-tauri/tauri.conf.json) |
| Studio UI | HTML, CSS and JavaScript modules; selected TypeScript source | [web/](../web/), [package.json](../package.json) |
| Local service | FastAPI server frozen as `scan2cad-server.exe` with PyInstaller | [PyInstaller recipe](../packaging/scan2cad-server.spec) |
| Geometry | CadQuery/OpenCASCADE plus a Rust geometry DLL built from repository source | [geometry crate](../crates/scan2cad-geometry-core/) |
| Python dependencies | Locked Windows/Python 3.11 environment, including `release` and `gpu` extras | [pyproject.toml](../pyproject.toml), [uv.lock](../uv.lock) |
| Optional language/vision models | Separately supplied local model files or local model runtimes | [model_manager.py](../scan2cad_recovery/model_manager.py), [offline models](OFFLINE_MODELS_MANIFEST.md) |

The Windows build currently includes PyTorch with CUDA 13.0. A CPU-only source
environment can omit the `gpu` extra, but there is no separate downloadable GPU
extension or two-tier NSIS installation implemented by this recipe.
`model_manager.py` registers and verifies local AI models; it does not install
PyTorch or a CUDA extension. Installer size, installation duration and task
latency must be measured for the artifact being distributed.

## Build and artifact flow

Run [scripts/build_windows_dist.ps1](../scripts/build_windows_dist.ps1) from a
Windows x64 MSVC build environment. It requires Python 3.11, `uv` 0.11.30, Rust,
Cargo and a compatible Tauri 1.x CLI. Its steps are:

1. Build the Rust geometry crate with `cargo build --locked --release`.
2. Create a separate locked Python release environment with the `release` and
   `gpu` extras; verify that the installed PyTorch runtime reports CUDA `13.0`.
3. Generate source metadata from the built DLL before staging it into the tracked
   Python package path. Verify metadata hash and staged DLL bytes match; genuine
   dirty source remains marked dirty.
4. Build the wheel and freeze the sidecar using the versioned PyInstaller recipe.
5. Copy the sidecar into Tauri's target-specific `binaries` path and generate its
   size/SHA-256 manifest.
6. Build the NSIS installer, reject a stale installer artifact, and write an
   installer manifest and SBOM tied to the current sidecar and lockfile.

The wheel and standalone sidecar are written to `dist/windows` by default. The
NSIS installer and `installer-release-manifest.json` are written to
`src-tauri/target/release/bundle/nsis` by default; `CARGO_TARGET_DIR` changes the
Cargo output root. The final SBOM is `scan2cad-release.cdx.json` beside the
installer. `-OutputDir` controls the Python artifact directory, not the NSIS
bundle directory.

An installer build does not itself prove installation, offline execution,
uninstallation or GPU behavior on a clean machine. Follow the
[Windows installation guide](WINDOWS_CLEAN_INSTALL_GUIDE.md) and retain receipts
for the exact installer hash.

## Runtime boundaries

The desktop shell supervises a local Python service and loads the same Studio
web assets used by browser mode. Browser mode can also be started directly with
`uv run --locked python -m scan2cad_recovery.server --browser`; it does not build
or launch the native desktop shell.

The HTTP server binds `127.0.0.1`, chooses an available port unless one is supplied,
and uses a session token for API access. Windows process ownership and shutdown
are handled by the launcher. This local binding is not an operating-system
firewall rule: dependency downloads and optional model runtimes require their
own network controls when an isolated deployment is needed.

CAD work is implemented through dedicated worker modules and process-isolation
helpers. [daemon_worker.py](../scan2cad_recovery/daemon_worker.py) also contains
a `WarmDaemonWorker` for selected operations. The presence of that class does not
mean that every request runs in a warm pool or has a fixed sub-50 ms latency.

Project data is kept outside the installed executable directory. The default is
`~/.scan2cad-recovery`; source server/MCP processes also accept `--data-dir`, and
`SCAN2CAD_DATA_DIR` sets a shared environment override. Consult
[data_paths.py](../scan2cad_recovery/data_paths.py) when integrating another
entry point rather than inventing another default directory.

## Source and release support

The package metadata allows Python 3.11+, but the checked-in `uv` environment and
Windows release script specifically target Python 3.11 on Windows AMD64. Do not
present a Linux CPU test run, another Python version, or a browser screenshot as
proof that a Windows installer passed. Development/test commands are maintained
in [AGENTS.md](../AGENTS.md).

