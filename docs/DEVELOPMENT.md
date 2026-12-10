# Development and verification

This guide follows [pyproject.toml](../pyproject.toml), [package.json](../package.json),
[the main CI workflow](../.github/workflows/ci.yml) and
[the PCVR workflow](../.github/workflows/pcvr-geometry.yml). Run commands from the
repository root unless a section says otherwise. For ordinary source checkpoints,
run focused checks and record remaining blockers in the [live plan](PLAN.md); do
not create duplicate plans or reports. Full-suite, distribution, CUDA and headset
checks remain separate verification gates.

## Supported development environments

| Area | Environment defined by the repository |
|---|---|
| Locked Python application and main Python CI | Windows x64/AMD64, Python 3.11, uv **0.11.30** |
| Frontend CI | Node.js **22**, npm lockfile, Ubuntu runner |
| Desktop and native geometry CI | Windows, stable Rust with rustfmt/clippy, MSVC target |
| Synthetic PCVR geometry CI | Isolated Python 3.11 environment with the dependencies pinned in its workflow |
| VR guidance helper tests | .NET **8**; no Unity headset runtime involved |
| Unity client/player build | Exact editor version from `pcvr/ProjectSettings/ProjectVersion.txt`; see [PCVR setup](../pcvr/README.md) |

The Python distribution declares `requires-python >=3.11`, but uv's configured
resolution environment is narrower. Do not remove that restriction to make an
unsupported host appear to pass a locked release install. The Linux frontend and
synthetic geometry jobs do not establish Linux/macOS desktop support.

## Python setup and application entry points

In PowerShell on the supported Windows host:

```powershell
uv --version
uv sync --locked --python 3.11 --extra test --extra gpu --extra quality
uv run --locked playwright install chromium
```

The extras have separate purposes:

| Extra | Contents / purpose |
|---|---|
| `test` | Pytest, HTTP test client, Playwright, coverage, opt-in testmon |
| `gpu` | Pinned PyTorch CUDA 13.0 wheel; physical CUDA use still depends on runtime availability |
| `quality` | Pinned Ruff and Mypy |
| `release` | Python build, setuptools and PyInstaller |

A source user who only needs the basic application can omit test/quality extras;
PyTorch-dependent paths need `gpu` even when they use a CPU fallback. Preserve the
required extras when explicitly resynchronizing an environment. The base Python environment already includes `opencv-python-headless`. The
optional PCVR helper replaces it with a pinned contrib build for that workflow;
it is not the initial installation of all stereo support. Its separate
`--no-sync` instructions are in the [PCVR README](../pcvr/README.md).

```powershell
# Studio in a browser, fixed local port and explicit workspace
uv run --locked python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765 --browser

# In a separate terminal, MCP over the same workspace
uv run --locked python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace

# CLI argument reference
uv run --locked python -m scan2cad_recovery.cli --help
uv run --locked python -m scan2cad_recovery.workflow_cli --help
uv run --locked python -m scan2cad_recovery.workspace_backup --help
```

The first command is a long-running server: stop it or use another terminal for
the other commands. All examples assume the same working directory; external MCP
client configurations should use an absolute data path. See the
[integration guide](INTEGRATION_GUIDE.md) for authentication and approved file roots.

## Python tests

Choose a marker and the test files relevant to the change. The registered markers
are `unit`, `integration`, `gpu`, `browser`, `e2e`, `slow`, `distribution` and
`large_benchmark`.
Multiple markers may apply to the same test; `unit or integration` does not
implicitly exclude `slow` or prove that no file/network operations occur.

```powershell
# Example focused contract selection
uv run --locked pytest -q --no-testmon -m unit tests/test_docs_and_product_polish.py tests/test_dependency_manifest.py

# Main CI suite: all applicable non-browser tests, including GPU-marked CPU paths
uv run --locked pytest -q --no-testmon -m "not browser and not distribution and not large_benchmark" --junitxml=reports/junit-non-browser.xml

# Separate browser job; missing Chromium must be an error
$env:SCAN2CAD_REQUIRE_BROWSER_E2E = "1"
uv run --locked pytest -q --no-testmon -m browser --junitxml=reports/junit-browser.xml
```

After the Python and frontend setup, use the PowerShell runner for local browser
tests. It builds the current TypeScript before Chromium loads Studio. Pass a test
path or node ID to keep the run focused:

```powershell
./scripts/test_browser.ps1 tests/test_project_library_browser.py::test_created_project_survives_a_failed_list_refresh_without_another_post
```

The 200% zoom regression uses a temporary Chromium extension to set page zoom and verifies the resulting CSS viewport. Use the Playwright-installed Chromium for this check.

To include the tests that require an explicit Rust library in a local Windows
run, build the geometry crate and set these variables before running the
non-browser command above. Use the matching target directory if you set
`CARGO_TARGET_DIR`.

```powershell
cargo build --locked --release --manifest-path crates/scan2cad-geometry-core/Cargo.toml
$env:SCAN2CAD_TEST_RUST_DLL = (Resolve-Path .\crates\scan2cad-geometry-core\target\release\scan2cad_geometry_core.dll).Path
$env:SCAN2CAD_TEST_PLY_DLL = $env:SCAN2CAD_TEST_RUST_DLL
$env:SCAN2CAD_TEST_GEOMETRY_DLL = $env:SCAN2CAD_TEST_RUST_DLL
```

Tests using a physical GPU may skip on a CPU host; report those skips instead of
claiming hardware coverage. A marker describes the test selection, not the device
that actually ran it. Distribution tests are separate:

```powershell
# Only after creating the release artifacts required by these tests
uv run --locked pytest -q --no-testmon -m distribution
```

### Testmon and coverage

Testmon is opt-in and useful only for a local edit loop. It is not used by the
full CI commands above.

```powershell
uv run --locked pytest -m unit --testmon
uv run --locked pytest -m unit --testmon --testmon-noselect
uv run --locked pytest -m "unit or integration" --no-testmon --cov --cov-report=html
```

Do not combine testmon collection with an explicit coverage run. Local testmon
and coverage data are disposable, ignored outputs. For documentation-only checks
that do not need the application fixtures, `--noconftest` can isolate the relevant
tests; state that narrower scope when reporting the result.

## Python quality gates

```powershell
uv run --locked ruff check . --output-format concise
uv audit --locked --preview-features audit-command
```

Ruff currently selects **F821 (undefined names)** in `pyproject.toml`. This is a
real CI gate, not a claim that all Ruff rule families or formatting are clean.
Mypy has strict overrides for selected modules and ignores errors in several
others. Use the explicit module list in `.github/workflows/ci.yml` to reproduce
that gate. It includes strict checks for `scan2cad_recovery/api.py`,
`scan2cad_recovery/mcp_server.py`, `scan2cad_recovery/scan_cleaning.py`, the
`scripts/migrate_project_store.py`, build/runtime metadata, dependency inventory,
release SBOM, wheel/Rust export, Windows release receipts, synthetic geometry
generator, privacy audit, audit-registry verification, checkpoint photo-mask,
NPZ compatibility, photo-array serialization, process-restart and PCVR backend
verifiers, selected planar geometry screens, installed-heatmap verifier,
frozen CLI, and physical-acceptance
entry points, plus the full
`scan2cad_recovery/` package except `server.py` and
`smart_cad_engine.py`, which remain excluded while their concurrent work is
unreleased; `mypy --strict .` is a different, broader check.

The Windows Python CI runs the two suites in independent jobs. Each uploads its
own JUnit report even if the other suite fails. Large benchmark payloads use Git
LFS and stay out of default checkout and CI. Registry JSON, checksums, attribution
and physical acceptance evidence remain in Git. Small deterministic fixtures and
`fixtures/real_scans` remain available without fetching the large suite.

To run the optional large benchmark tests, hydrate only their pinned files, then
select the marker:

```powershell
git lfs pull --include "fixtures/large_scale_benchmark/**"
uv run --locked pytest -q --no-testmon -m large_benchmark tests/test_large_scale_benchmark.py tests/test_strict_large_benchmark_runner.py
```

The tests verify materialized bytes against registry SHA-256 values. Matching LFS
pointers are reported as skipped data tests; checksum or pointer mismatches fail.
The package smoke is not the Windows desktop release pipeline.

## Frontend

```powershell
npm ci
npm run typecheck
npm run test:typescript
```

`typecheck` checks TypeScript modules and tests with strict indexed-access,
optional-property, isolated-module and explicit type-only import checks.
`test:typescript` builds ignored `web/dist/` assets and runs all frontend Node
tests on Node 22. The build uses `tsconfig.build.json`; it is not a React/Vite
bundle, an HTTP dev server or a Tauri installer command. The app entry and
helpers are authored in strict TypeScript; `web/dist/app.js` is generated for
the browser and packaged desktop WebView. `web/dist` is ignored build output.

CI syntax-checks generated browser scripts in `web/dist/` with `node --check`.
When editing UI copy, check both EN and CS through the localization helpers and follow the
[copy guide](studio-copy-guide.md). UI behavior changes need the affected browser
or Node tests as appropriate.

## Native Rust and desktop

On the Windows/MSVC host:

```powershell
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo fmt --manifest-path crates/scan2cad-geometry-core/Cargo.toml --all -- --check
cargo clippy --locked --all-targets --manifest-path crates/scan2cad-geometry-core/Cargo.toml -- -D warnings
cargo test --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml
cargo clippy --locked --all-targets --manifest-path src-tauri/Cargo.toml -- -D warnings
cargo check --locked --manifest-path src-tauri/Cargo.toml
```

The desktop check requires the configured sidecar path. CI creates an **empty
placeholder only for compile checking**; do not launch it or treat that job as a
working desktop. A runnable distribution needs the real sidecar and matching
manifest from `scripts/build_windows_dist.ps1`. Follow the
[Windows build guide](WINDOWS_CLEAN_INSTALL_GUIDE.md) and
[packaging reference](MODULAR_INSTALLER_ARCHITECTURE.md).

Native Rust geometry tests, Python adapter parity tests and measured CUDA paths
are separate evidence. Building the Rust crate alone does not prove that Python
loaded its DLL or that a particular operation used the native backend.
The Windows Python CI job runs `cargo build --locked --release --manifest-path crates/scan2cad-geometry-core/Cargo.toml` and stages the resulting DLL at `scan2cad_recovery/scan2cad_geometry_core.dll` before application smoke, adapter tests, and package build. This is the same package path that the runtime loads. A normal Python dependency sync uses the checked-in library and does not compile Rust.

The Windows release script supplies the Cargo output through
`SCAN2CAD_BUILD_GEOMETRY_DLL`. The wheel stages it in its temporary build tree
and PyInstaller reads it from the Cargo target. Both verify its SHA-256 against
the release metadata before packaging.

## PCVR validation

Use the dependency pins and commands in the dedicated PCVR workflow for its
synthetic geometry job. The guidance helper is independently runnable with:

```powershell
dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release
```

That tests selected production guidance/locale C# through a helper harness.
The harness enables nullable analysis, .NET analyzers and warnings-as-errors for
the compiled production subset.
Unity import/compilation, a Windows player build, Meta Link/camera transport and
physical headset acceptance are additional checks. Record them separately in the
[acceptance matrix](QUEST_PCVR_ACCEPTANCE.md).

## Large scan profiling

Run the local upload and first-preview benchmark from the repository root with
the locked test environment. Repeat it on the revisions being compared.

```powershell
uv run --locked python -m scripts.benchmark_large_scan_http --points 100000 500000 --runs 5
```

The JSON receipt contains timings for upload, a health request during intake
and the first preview, plus hashes of the synthetic input and the displayed
points. The benchmark uses ASGI TestClient and the production preview subprocess.
Parent peak RSS includes interpreter and application startup and excludes the
preview subprocess. Camera, reconstruction, hardware and physical acceptance
have separate measurements.

For the Windows SMART server-loss test, run the 500k variants serially. Each
variant uses the same scan and changes only the resume interface. The owned
server tree has a 6 GiB Job Object commit limit by default. Allow 9 GiB of free
host RAM for that run. The test checks SMART and CAD capability through its
loopback server. To run the same input under a 5 GiB commit limit, use a fresh
PowerShell with at least 7.5 GiB free:

```powershell
$env:SCAN2CAD_SMART_TEST_JOB_MAX_MB = '5120'
uv run --locked --no-sync pytest -q -rs --no-testmon -o junit_family=legacy --junitxml=reports/smart-restart-junit.xml tests/test_large_reconstruction_cancel.py::test_server_restart_interrupts_real_smart_worker_and_preserves_checkpoint_for_synthetic_500k_torus
```

Add `[rest]`, `[lifecycle_cli]` or `[mcp_stdio]` to the quoted test node ID to
run one interface.

The report records the configured commit limit and the peak Job Object commit
for each server tree. To verify the Windows long-path fix end to end, supply an
unused deeply nested `--basetemp` and check that both
`initial_staging_stl_path_chars` and `resumed_staging_stl_path_chars` in the
passing JUnit case exceed 260. These properties come from each live worker's
actual staging directory. Use `4096` with at least 7 GiB free to reproduce the lower
limit check. A 4 GiB run reached the saved checkpoint and failed during resumed
solid export. Record failures and repeat at a higher limit when resources allow.

Run the filesystem-full storage regression from the repository root in a Linux
shell with pytest and private user/mount namespaces enabled. The command creates
one empty 1 MiB tmpfs within the child namespace and removes the mount after the
test. The test exercises the production store and upload staging without the
HTTP application or the Windows release environment.

```bash
unshare --user --map-root-user --mount --propagation private sh -c '
  set -eu
  target=$(mktemp -d /tmp/scan2cad-enospc.XXXXXX)
  trap "umount \"$target\" 2>/dev/null || true; rmdir \"$target\"" EXIT
  mount -t tmpfs -o size=1m,nosuid,nodev,noexec tmpfs "$target"
  SCAN2CAD_ENOSPC_TMPFS="$target" PYTHONDONTWRITEBYTECODE=1 \
    python3 -m pytest --noconftest -p no:cacheprovider -q -rs tests/test_upload_staging_capacity.py
'
```

## Documentation and generated metadata

Update the relevant current guide with the code. The documentation contract test
checks README navigation/version information and the MCP inventory against source
registrations. Dependency documentation is generated from repository manifests:

```powershell
uv run --locked python scripts/generate_dependency_manifest.py
```

Review changes to `docs/DEPENDENCY_MANIFEST.json` and `docs/LICENSE_INVENTORY.md`;
this inventory is not the release SBOM or a legal/compliance attestation.

`run_local_ci.ps1` is an older helper, not a complete mirror of current CI: it
omits quality/audit/frontend/native-geometry steps and its non-browser selection
does not exclude distribution tests. Use the commands and workflows above as the
current verification reference.

Record the actual command, revision/worktree, environment, passed/failed/skipped
results and missing prerequisites. Keep dated evidence under its own revision;
[the documentation index](README.md) explains which documents describe current
behavior and which preserve historical plans or receipts.
