# Scan2CAD Studio — repository instructions

Maintain [docs/PLAN.md](docs/PLAN.md) as the single live project plan. In the same commit as an implementation change, update the affected technical documentation and the live plan; remove verified-complete work instead of copying it into another checklist. Keep release-specific evidence and real acceptance requirements separate.

## Repository hygiene

- Git tracks source, necessary configuration and lockfiles, documentation, and intentionally maintained small fixtures. Keep reproducible build/install/release outputs, compiled binaries, downloaded dependencies, model weights, caches, logs, generated reports, backups, and dataset dumps outside Git. Store reproducible outputs in ignored build directories or immutable artifact storage; pin external inputs by version and SHA-256 and preserve rollback and license records.
- Before every commit, inspect staged paths and sizes. Reject generated outputs; investigate any new file over 5 MiB or cumulative binary/generated data over 10 MiB. Keep larger indispensable source assets or fixtures only with documented justification and explicit approval.
- Update `.gitignore` for new output paths. Preserve generated frontend files required by the build contract, deliberately versioned source assets, and checked-in Studio JavaScript and fixtures until their replacements are validated. Never force-add generated outputs or add packaged desktop/VR builds or generated benchmark outputs.
- Preserve existing user work. Do not rewrite history, force-push, or delete unverified branches, worktrees, or an artifact's only copy.

## Start from the current source

The product is **Scan2CAD Studio**, the repository is `Harfusha/mesh2cad-studio`,
and the Python distribution is `scan2cad-recovery-module`.

Read [the documentation index](docs/README.md) and
[implementation status](docs/IMPLEMENTATION_STATUS.md) for the current map.
Use [DEVELOPMENT.md](docs/DEVELOPMENT.md) for setup and validation commands.
The code, lockfiles, schemas and CI workflows define current behavior; dated
plans, audit handoffs and test receipts describe their recorded revision.
Do not treat an unchecked plan as proof that code is absent, or an old PASS as
proof that the current branch works.

## Repository map

| Path | Responsibility |
|---|---|
| `scan2cad_recovery/` | FastAPI backend, MCP, CLI, project store, geometry and worker orchestration |
| `scan2cad_recovery/routes/`, `scan2cad_recovery/services/` | Extracted routes/services; `api.py` still contains substantial application behavior |
| `scan2cad_recovery/adaptive/` | Adaptive workflow, evidence, backend registry and decision layer |
| `web/` | Studio UI, viewer and generated JavaScript; not a React application |
| `web/app/`, `web/app/locales/` | Guided workflow, state helpers and EN/CS localization |
| `src-tauri/` | Tauri 1 Windows desktop shell and sidecar lifecycle |
| `crates/scan2cad-geometry-core/` | Native Rust geometry kernels used through the Python adapter |
| `pcvr/` | Separate Unity Windows PCVR client; not a standalone Quest APK |
| `scripts/` | Packaging, migration, evidence, verification and benchmark entry points |
| `tests/`, `fixtures/` | Regression suites and test data; evidence classes are not interchangeable |
| `docs/` | Current guides plus dated design, audit and verification records |

## Environment and commands

- The reproducible Python lock targets **Windows AMD64 / Python 3.11** and requires
  **uv 0.11.30**. `requires-python >=3.11` does not widen the lock's environment.
- Use `uv sync --locked` with the extras needed by the task and `uv run --locked`.
  Do not replace the release lock with an ad hoc `uv pip install -e` environment.
  The separate synthetic PCVR CI job intentionally has its own bounded dependencies.
- Test/quality setup, browser installation and exact CI commands are in
  [DEVELOPMENT.md](docs/DEVELOPMENT.md). Frontend CI uses Node 22, `npm ci`,
  `npm run typecheck`, `node --test tests/*.cjs` and script syntax checks.
- Ruff **is enforced** in CI, currently for `F821`. Mypy checks a selected list of
  modules; do not describe it as whole-project strict typing. Avoid whole-repo
  formatting churn for unrelated edits.
- `scripts/run_local_ci.ps1` is a historical helper with a narrower/different step
  set. It does not replace `.github/workflows/ci.yml`.
- Native Windows packaging uses `scripts/build_windows_dist.ps1`. A placeholder
  sidecar used by CI's `cargo check` is not a runnable desktop build.

## Make changes at the right boundary

- Keep the project single-owner/local. Do not introduce tenant scaffolding or
  external runtime services to solve a local task.
- Preserve original scan assets, candidate lineage, hashes, revisions and
  review/confirmation semantics. Never silently infer physical scale, fill unknown
  geometry as observed, or label a geometric check as physical certification.
- Use the actual supported MCP/API names and request schemas. Check
  `mcp_server.py`, the route factories, `contracts.py` and the contract fixtures;
  [the MCP matrix](docs/MCP_CAPABILITY_MATRIX.md) explains operation boundaries.
- Schema changes belong in explicit, versioned migrations, with current-schema
  reads after migration. Do not add silent legacy readers or compatibility aliases.
  The current project-store migration entry point is `scripts/migrate_project_store.py`.
- Keep Studio English by default with explicit, persisted Czech selection. Follow
  [the copy guide](docs/studio-copy-guide.md). Preserve user content and protocol
  identifiers when translating. Frontend catalogs and Unity localization are
  separate implementations that must stay coherent.
- Inspect `tsconfig.build.json` before changing generated JS. Edit the relevant
  `.ts` source and rebuild its output where the file is generated; plain JS/MJS
  modules remain plain JS/MJS.
- GPU, native Rust, CadQuery and local-model availability are distinct. Check the
  actual adapter and reported capability; do not promise universal GPU acceleration
  or a CPU fallback for every operation. B-Rep construction uses CPU.
- Do not edit `.local-ai-hub/` state files directly.

## Validation proportional to the change

- Run focused tests for changed behavior first. Use registered pytest markers in
  the local edit loop; tests may carry more than one marker. A `gpu` marker does
  not itself prove that a GPU was used.
- CI's general Python suite selects `not browser and not distribution`; browser
  tests run separately with installed Chromium. Distribution tests require real
  built release artifacts. See the exact commands in the development guide.
- Testmon is **opt-in**. It may speed up a local loop but must not hide untested
  changes in a claimed complete run. Use `--no-testmon` for full verification and
  explicit coverage runs.
- Register new markers in `pyproject.toml` before using them and add an appropriate
  module-level `pytestmark`. GPU-only tests should skip honestly when hardware is
  missing; CPU-capable tests should still exercise the CPU path.
- For documentation-only work, verify commands/flags against their parsers,
  relative links and tool names against the checkout, and the affected documentation
  contract tests. Do not claim a Windows install, live model, CUDA, Unity or headset
  run from static inspection.

## Keep documentation synchronized

Update the guide for the changed public behavior in the same change:

| Change | Update/check |
|---|---|
| Setup, entry points, platform/lock or CI | `README.md`, `docs/DEVELOPMENT.md`, Windows guide, these instructions |
| User workflow or UI labels | Beginner/expert guides, EN/CS catalogs, copy guide |
| Backend boundaries or supported capabilities | `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_STATUS.md` |
| MCP tools, flags or schemas | MCP matrix, integration guide, contract fixture/tests |
| Desktop packaging | Windows guide, installer architecture, generated dependency inventory |
| PCVR setup, protocol or capability | `pcvr/README.md`, Quest realtime reference and acceptance matrix |

Keep runnable instructions in the current guides rather than copying them into
every audit. Link to the source of a version or capability instead of maintaining
unexplained endpoint/test counts. Generated files must be updated through their
generator where one exists.

For each reported verification, state the command, source revision/worktree,
environment and outcome, including skips and blockers. Preserve historical
evidence with its original scope. Synthetic success, host smoke, a clean-VM run
and independent physical acceptance are different claims. A source change or
documentation repair does not close an acceptance gate by itself.
