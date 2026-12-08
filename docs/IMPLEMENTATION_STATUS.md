# Scan2CAD Studio — current implementation map

**Source reviewed:** Local `master` HEAD `5c3f06390153a3bf5a491a26309c3b8b9df63325`, 2026-12-08. The shared worktree also contains independent dirty PCVR, backend, browser/UI and evidence-inventory changes that are not part of this checkpoint.

**Strict script typing checkpoint (code verified through `2eb585f`, 2026-12-08):** CI now runs strict Mypy over **93 of 279** tracked `scripts/*.py`; this adds strict checks for stereo matchers, SfM cache/Jacobian screens, Unity gzip probe, viewer polygon benchmark, rotational mesh screen and five clean standalone scripts. Focused Mypy/Ruff, CI-YAML parsing and changed-file checks passed. `tests/test_stereo_lr_grid.py tests/test_stereo_lr_rust.py` passed **7**; `tests/test_sfm_grouped_jacobian.py` passed **51**; `tests/test_rotational_mesh_evidence.py` passed **18**. The synthetic two-view observation-cache screen had exact output parity and median 453.3 ms baseline / 407.6 ms candidate in five paired runs; this is a local synthetic result, not a production speedup claim. An all-scripts Mypy inventory at `1dec0ba` (before the last Unity/viewer/rotational fixes) reported 1,515 diagnostics in 195 files. That inventory has not been rerun; **186 tracked scripts remain outside the strict CI target list**. Unity gzip, browser polygon performance and the sparse-Jacobian evidence screen were not run; hosted CI was skipped because the private Actions quota is exhausted.

**Strict helper-script checkpoint (worktree based on `19e09a6`, 2026-12-08):** Added ten benchmark/evidence scripts to a dedicated CI Mypy step. Strict Mypy passed **10/10**; the existing strict CI command passed **255 source files**; Ruff passed for the ten files. JSON samples stay typed at the subprocess parsing boundary. No benchmark was executed; runtime behavior is unchanged.

**Rust sampler benchmark typing (worktree based on `9617dbb`, 2026-12-08):** `benchmark_farthest_point_rust.py` now types its measured callbacks as NumPy-array producers and is included in the strict auxiliary CI step. Focused Mypy passed **1/1**; the production sampler regression test was run separately. No benchmark workload was executed.

**Checkpoint rejection benchmark typing (worktree based on `9508edc`, 2026-12-08):** Sample durations now have an explicit float type and the timing variable no longer shadows the source offset. Focused Mypy passed **1/1**; checkpoint regressions are recorded separately. The benchmark was not run and created no evidence file.

**16 GB model benchmark typing (worktree based on `2c40465`, 2026-12-08):** The benchmark entry point now declares its no-result contract and is covered by the strict auxiliary CI step. Focused Mypy and Ruff passed; the script was not run because it queries installed Ollama models and writes a report.

**Installed-wheel verifier typing (worktree based on `75e1bc6`, 2026-12-08):** Four installed-package verifiers are now included in the auxiliary strict CI step; Mypy passed **17/17** scripts. Their offline wheel-install and runtime verification was not run in this checkpoint.

**Synthetic PCVR geometry verifier typing (worktree based on `52fe079`, 2026-12-08):** `verify_pcvr_geometry.py` now narrows rejected marker settings before calling the production tracker and is in strict CI. Mypy passed; the synthetic stereo smoke passed for yaw 15°, 30° and 45°. This does not verify Unity, headset calibration, physical geometry or CAD accuracy.

**Staged native wheel verifier typing (worktree based on `cb4e817`, 2026-12-08):** The wheel smoke verifier now types its worker timing payload and uses a distinct handle name for the wheel input stream. Focused Mypy and Ruff passed. The verifier itself was not run because it builds and installs a candidate wheel/DLL into a temporary environment.

**Installed candidate verifier typing (worktree based on `d2b3db2`, 2026-12-08):** The offline wheel verifier now keeps its temporary root as a `Path`, narrows the generated geometry to a triangle mesh and declares its no-result entry point. Its test-fixture import has a narrow `import-not-found` suppression because the verifier explicitly adds `tests/` to `sys.path`. Focused Mypy/Ruff and `--help` passed; wheel installation/runtime was not run.

**Quest short-label screen typing (worktree based on `3b2424e`, 2026-12-08):** The synthetic C# label-screen driver already passes strict Mypy and is now covered by the auxiliary CI gate. Its Dotnet/Unity fuzz run was not repeated because it writes a dated evidence file.

**Quest heatmap screen typing (worktree based on `a1895ec`, 2026-12-08):** The pick and transform screens pass strict Mypy and are now included in the auxiliary CI gate. Their Unity/Dotnet runs were not executed; those screens write dated evidence and do not establish headset acceptance.

**Quest heatmap parser screen typing (worktree based on `6eeeb27`, 2026-12-08):** Added the missing `main() -> None` annotation and included the parser screen in the auxiliary gate. Strict Mypy, Ruff and `--help` passed. The Dotnet probe was not run and no evidence report was generated.

**Desktop-managed PCVR handoff tests (exact `5c3f063`, Windows):** `cargo test --locked --offline --manifest-path src-tauri/Cargo.toml` passed **13/13**. Coverage includes validated project/asset/revision handoff, launch environment filtering and child-process containment. This verifies Tauri-side logic only; no Unity build, PCVR player launch or headset run occurred.

**Strict typing and desktop companion checkpoint (`b47c50b05fc7bec958fbe2d315a0e501218f281c`, 2026-12-08):** On the shared Windows checkout, the CI Mypy command passed **207 source files**: the strict `scan2cad_recovery/` package except concurrently owned `server.py` and `smart_cad_engine.py`, plus ten release/workflow scripts. Tauri formatting and all-target Clippy with warnings denied passed; `cargo test --locked --offline --manifest-path src-tauri/Cargo.toml` passed **13/13**, including desktop-managed PCVR launch, handoff validation and process containment. Independent dirty UI, backend, Unity and evidence files were not included in this checkpoint. Hosted CI, a current Unity build and physical Quest acceptance were not run. A broad diagnostic at the pre-ratchet source `b050bef` found **1,930 strict Mypy errors across 263 of 279 scripts**; ten scripts have since entered the CI gate, but the remaining tooling is still outside it.

**Release receipt verifier follow-up (`9a2071bdf7da3e4d0b9098c724dc09d836fd50f4`, 2026-12-08):** The exact CI Mypy command passed **208 source files**, now including eleven release/workflow scripts. Release verifier, evidence-truth and release-gate helper tests passed **42/42** on Windows/Python 3.11. Coverage includes malformed PowerShell process snapshots failing closed and valid single-row responses. This is source/test verification; no installed NSIS package or clean-VM acceptance was run.

**Synthetic acceptance generator follow-up (`f53c1cae93242bfdceee6f6da9273576020ef047`, 2026-12-08):** The exact CI Mypy command passed **209 source files**, including the synthetic geometry generator. Generator helpers and acceptance validation tests passed **23/23** on Windows/Python 3.11. The generator was not executed; no synthetic evidence/report files were created.

**Privacy audit typing follow-up (`aa4444314d432a02cbbd66f56ef4612883ebd18d`, 2026-12-08):** The exact CI Mypy command passed **210 source files**. `tests/test_docs_and_product_polish.py` passed **7/7**, including repository privacy and credential-scan contracts, on Windows/Python 3.11.

**Calibration jig typing follow-up (`df279a504bafb23bb564fd77cbd974d9edee6fea`, 2026-12-08):** The exact CI Mypy command passed **211 source files**, now including the metrology jig generator. `tests/test_metrology_jig_calibration.py` passed **8/8** on Windows/Python 3.11; one upstream Starlette/httpx deprecation warning. The added test builds and checks the in-memory B-Rep only; the generator's STEP/STL export entry point was not run.

**Benchmark helper typing follow-up (`ad753a6`, 2026-12-08):** Strict CI Mypy passed **213 source files**, including fixture-mask and Rust face-component benchmark helpers. Ruff passed. Benchmarks were not run; no generated timing reports were written.

**Assembly benchmark typing follow-up (`5dff2eb`, 2026-12-08):** Strict CI Mypy passed **214 source files** after adding the assembly clustering benchmark. Ruff passed. The benchmark was not run and wrote no report.

**B-Rep benchmark typing follow-up (`ad140f5`, 2026-12-08):** Strict CI Mypy passed **216 source files** after adding the direct and premeshed B-Rep benchmark helpers. `tests/test_cad_feature_preview.py` passed **18/18**; one upstream Starlette/httpx warning. Tests cover generated in-memory shapes and tessellation, not benchmark timings or report exports. OCP imports remain narrowly marked untyped because installed OCP modules provide no typing metadata.

**Pose-graph benchmark typing follow-up (`c2830d5`, 2026-12-08):** Strict CI Mypy passed **220 source files**, including metrology worker scaling and three pose-graph benchmark scripts. Ruff passed. Benchmarks were not run; they read large scan fixtures and write evidence reports, so no benchmark outputs were created.

**Mesh benchmark typing follow-up (`1871998`, 2026-12-08):** Strict CI Mypy passed **222 source files**, including the independent reconstruction benchmark and CPU multiscan parity screen. Ruff passed. Neither report-producing script was run.

**Surface-normal benchmark typing follow-up (`d807696`, 2026-12-08):** Strict CI Mypy passed **223 source files**, including the matched normal-estimation benchmark. Ruff passed. The benchmark was not run and created no evidence report.

**Multiscan query-screen typing follow-up (`ef72ed9`, 2026-12-08):** Strict CI Mypy passed **224 source files**, including the cKDTree worker-scaling screen. Ruff passed. The report-producing benchmark was not run.

**GPU KNN screen typing follow-up (`a0731b2`, 2026-12-08):** Strict CI Mypy passed **225 source files**, including the exact-parity KNN worker screen. Ruff passed. The 100k-point screen was not run.

**Outlier worker benchmark typing follow-up (`1fa505f`, 2026-12-08):** Strict CI Mypy passed **226 source files**, including the statistical outlier worker benchmark. Ruff passed. The benchmark was not run; its 200k-point and concurrent workloads remain unmeasured in this checkpoint.

**Mesh cache screen typing follow-up (`ce490c7`, 2026-12-08):** Strict CI Mypy passed **227 source files**, including the cached nearest-vertex screen. Ruff passed. The real-scan and fuzz options were not run; no reports were written.

**SfM profiling tool typing follow-up (`bc649fb`, 2026-12-08):** Strict CI Mypy passed **228 source files**, including the deterministic small-SfM profile harness. Ruff passed. The profile was not run and created no evidence file.

**QEF worker benchmark typing follow-up (local source after `eea3b47`, 2026-12-08):** The exact CI strict Mypy command passed **229 source files**, including `scripts/benchmark_qef_grid_workers.py`; Ruff passed. The benchmark was not run because it reads the large Fandisk fixture and writes an evidence report.

**QEF topology harness typing follow-up (local source after `fb86529`, 2026-12-08):** The exact CI strict Mypy command passed **230 source files**, including `scripts/benchmark_qef_edge_grouping_e2e.py`; Ruff passed. Its focused QEF regressions passed **13/13**, with one upstream Starlette/httpx warning. The report-writing benchmark itself was not run.

**QEF/VTK comparison typing follow-up (local source after `d937963`, 2026-12-08):** The exact CI strict Mypy command passed **231 source files**, now including `scripts/compare_qef_vtk_same_field.py`; Ruff passed. The report-producing QEF/VTK comparison was not run.

**Fandisk topology checker typing follow-up (local source after `1f74ad8`, 2026-12-08):** The exact CI strict Mypy command passed **232 source files**, including `scripts/check_qef_fandisk_topology.py`; Ruff passed. The checker was not run because it reads the large scan fixture and writes an evidence report.

**Fandisk saddle-face inspector typing follow-up (local source after `a7aacba`, 2026-12-08):** The exact CI strict Mypy command passed **233 source files**, including `scripts/inspect_qef_saddle_faces.py`; Ruff passed. The inspector was not run because it reads the large scan fixture and writes an evidence report.

**QEF concurrency profiler typing follow-up (local source after `436b383`, 2026-12-08):** The exact CI strict Mypy command passed **234 source files**, including `scripts/benchmark_qef_concurrency.py`; Ruff passed. The benchmark was not run because it changes the process affinity mask and writes an evidence report.

**QEF edge-grouping benchmark (`9ffae20`, 2026-12-08):** The exact CI strict Mypy command passed **235 source files**, including `scripts/benchmark_qef_edge_grouping.py`; Ruff passed. A synthetic 15,720-edge benchmark measured exact Python/NumPy/Rust parity; Rust FFI median was **21.0034 ms** versus Python **45.2146 ms** (2.153×), on one Windows host. This isolates the grouping kernel; it does not establish full-workflow or physical-scan speedup. See [benchmark evidence](RELEASE_EVIDENCE.md#qef-edge-grouping-benchmark-added-to-strict-mypy--2026-12-08).

**QEF Rust solver benchmark typing follow-up (local source after `87a3880`, 2026-12-08):** The exact CI strict Mypy command passed **236 source files**, including `scripts/benchmark_qef_rust.py`; Ruff passed. The T01 synthetic integration test passed **1/1** after setting an explicit test-only RAM budget, so it no longer depends on host free-memory fluctuations. Production automatic budgeting remains unchanged. Historical solver timing evidence is not refreshed here because the benchmark overwrites its versioned evidence path.

**Evidence rounding checker added to strict mypy (local source after `00599d1`, 2026-12-08):** `scripts/check_evidence_dot_rounding.py` joins the non-browser strict Mypy gate. Its isolated strict Mypy and Ruff checks pass. The checker was not executed because it writes a tracked evidence JSON; this slice claims no new numerical measurement. The CI gate now covers **239 source files**.

**Checkpoint and projection parity checkers added to strict mypy (local source after `3734c25`, 2026-12-08):** `scripts/check_checkpoint_legacy_array_ambiguity.py` and `scripts/check_hull_projection_subset_parity.py` join the non-browser strict gate. Both pass isolated strict Mypy and Ruff. Neither was executed because each writes a tracked evidence JSON. The full gate now covers **241 source files**.

**Checkpoint photo-mask preservation checker (working tree based on `408a03a`, 2026-12-08):** `scripts/check_checkpoint_photo_mask.py` now uses typed engine/result contracts, checks that supplied zero masks remain unchanged after checkpoint restore, and joins the strict Mypy gate. Strict Mypy, Ruff, and the synthetic checker passed; its JSON was written under `D:\CodexScratch`, not into Git. The gate now covers **242 source files**. This does not establish physical photogrammetry quality. See [exact verification](RELEASE_EVIDENCE.md#checkpoint-photo-verifiers-added-to-strict-mypy--2026-12-08).

**Checkpoint NPZ compatibility checker (working tree based on `58795ae`, 2026-12-08):** `scripts/check_checkpoint_npz_compatibility.py` now has strict function and writer annotations and joins the strict Mypy gate. Its synthetic serial/concurrent NPZ parity probe is verified locally; report output remains in `D:\CodexScratch`. The gate now covers **243 source files**; this does not verify concurrent project-store writes or forced I/O failures. See [exact verification](RELEASE_EVIDENCE.md#checkpoint-photo-verifiers-added-to-strict-mypy--2026-12-08).

**Checkpoint photo-array verifier (working tree based on `e01f4c9`, 2026-12-08):** `scripts/check_checkpoint_photo_arrays.py` now supplies the required spatial region to the backend contract, types mixed photo metadata, and verifies decoded images are present before comparing them. It joins strict Mypy; both no-byte and encoded-byte synthetic modes pass. The gate now covers **244 source files**; no physical photogrammetry quality is claimed. See [exact verification](RELEASE_EVIDENCE.md#checkpoint-photo-verifiers-added-to-strict-mypy--2026-12-08).

**Photo checkpoint process-restart verifier (dirty source based on `241be56`, 2026-12-08):** The dead baseline branch was removed from `scripts/check_checkpoint_photo_process_restart.py`, which now has strict report typing and joins the Mypy gate. A real child process exited at the checkpoint and a new process resumed the production serializer/store path; both image and mask arrays survived. Decision/backend were stubs and image data synthetic. The gate now covers **245 source files**. See [exact process result](RELEASE_EVIDENCE.md#photo-checkpoint-process-restart-verifier--2026-12-08).

**PCVR backend preflight strict typing (dirty source based on `640b2fe`, 2026-12-08):** `scripts/verify_pcvr_backend.py` now validates JSON objects, project/asset identifiers and geometry array lengths as typed values before use. Strict Mypy and Ruff pass; the verifier tests pass **7/7**, including malformed response-shape rejection. The CI gate now covers **246 source files**. This is a mocked verifier test, not a live Unity/PCVR run.

**PCVR build deadline and cancellation (dirty source based on `d3c2519`, 2026-12-08):** The Windows wrapper now enforces one total Unity deadline across scene generation and player build, bounds `taskkill` cleanup, and confirms the launched Unity process identity/exit before reporting cancellation as handled. Process-harness tests pass **18/18**. No Unity build or headset runtime was run at this source revision; shared Unity scene/settings files remain dirty under another owner.

**Planar unique-small screen strict typing (dirty source based on `1a9d756`, 2026-12-08):** `scripts/screen_planar_unique_small.py` now annotates its entry point and joins the strict Mypy CI selection. Its embedded subprocess benchmark remains unrun because it requires a specific wheel and fixture. The CI selection now covers **247 source files**.

**Planar screen strict typing expansion (dirty source based on `3752632`, 2026-12-08):** Six additional planar/Rust and heatmap benchmark screens now annotate their entry points and join strict Mypy. No benchmark implementation or result changed. The CI selection now covers **253 source files**.

**Installed heatmap verifier strict typing (dirty source based on `0a1ea82`, 2026-12-08):** `scripts/verify_installed_heatmap.py` now declares its entry point return type and joins strict Mypy. Its installed-wheel benchmark remains unrun. The CI selection now covers **254 source files**.

**TypeScript and Chromium reload recheck (dirty source based on `a84196d`, 2026-12-08):** Node 22.14 `npm run typecheck` passed; `npm run test:typescript` passed **754/754** with no skips. The Chromium multiscan reload test passed **3/3** separate runs. `web/viewer.ts` and `web/types.d.ts` were already dirty; no source files were changed by this recheck. This snapshot did not reproduce the failure, but does not prove its original cause or cover every browser flow.

**Full browser-marked suite (dirty source based on `3c3e211`, 2026-12-08):** **130 passed, 3,697 deselected**, one upstream warning, 973 seconds. It used the same 16 dirty paths listed in release evidence; it is not a clean-commit receipt and does not include Unity/headset acceptance.

**Full non-browser suite rerun (dirty source based on `a0e81a2`, 2026-12-08):** **3,633 passed, 61 skipped, 133 deselected**, no failures, 5 warnings and 47 subtests passed. The earlier six stale test/registry failures were corrected; remaining skips are explicit symlink/platform or unavailable candidate-DLL gates. Distribution tests and hosted CI were not run.

**Current QEF benchmark verifier typing (local source after `26de56b`, 2026-12-08):** The CI strict Mypy gate now also includes `scripts/benchmark_current_qef_wheel.py` and `scripts/benchmark_current_qef_fandisk.py`, for **238 source files** total. Both pass strict Mypy and Ruff. Their DLL-backed benchmarks were not run; they write versioned evidence and require a matching local native artifact. No performance result is claimed by this typing-only slice.

**TypeScript and Chromium reload follow-up (dirty working tree based on `91db448`, 2026-12-08):** `npm run typecheck` passed, `npm run test:typescript` passed **753/753**, and the Chromium multiscan reload E2E passed **3/3** consecutive runs. The E2E used the current dirty `web/viewer.ts` and `web/types.d.ts`; it did not reproduce the earlier reload failure. The existing fix at `32ac090` waits for viewer readiness before applying scan previews; its dedicated six-test contract passes. No deliberately delayed-viewer Chromium run was performed. Exact hashes and scope are in [release evidence](RELEASE_EVIDENCE.md#typescript-and-chromium-reload-follow-up--dirty-snapshot-of-91db448).

**Delayed viewer readiness regression coverage (dirty working tree based on `afce97b`, 2026-12-08):** Added a behavioral test that holds the loaded scan preview until the viewer-ready promise resolves, then verifies the preview applies once. Focused loader tests pass **8/8**; strict TypeScript typecheck passes; full Node suite passes **754/754**. See [exact evidence](RELEASE_EVIDENCE.md#delayed-viewer-readiness-regression-test--dirty-snapshot-of-afce97b).

**Whole-package strict diagnostic (dirty worktree at `3da4239`, 2026-12-08):** `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery --show-error-codes` checked **199 source files** and reported **97 errors in two files**: 93 in `smart_cad_engine.py`, 4 in concurrently modified `server.py`. No other package file reported an error. This is a diagnostic of the dirty shared snapshot, not a clean-tree CI result; both files remain outside this typing slice's ownership.

**Latest frontend checkpoint:** `web/app.ts` is the authored Studio entry and compiles to ignored `web/dist/app.js`; no tracked JavaScript-family source files remain under `web/`. On commit `6d670e5955905a93906a7166c1dccc4d98cd313b`, `npm run typecheck` passed, `npm run test:typescript` passed **752/752**, and the complete local Chromium-marked selection passed **130/130** (3675 deselected, one upstream Starlette/httpx warning) on the shared dirty Windows worktree. The browser run covered saved-proposal parsing fixes for transient revision fields and a `<select>` cleaning-control read. It included independent dirty UI/browser test files, so this is evidence for that tested snapshot, not a clean-tree run. See the [browser and proposal evidence](RELEASE_EVIDENCE.md#browser-suite-and-saved-proposal-validation--2026-12-07-6d670e5).

**TypeScript suite rerun (`e59076e`, 2026-12-08):** On the shared dirty Windows worktree with Node.js `v22.14.0`, `npm run typecheck` passed and `npm run test:typescript` passed **753/753**. The latter rebuilt `web/dist` and ran the complete TypeScript regression suite, including `tests/regression/test_viewer_lifecycle.mts`. The 16 independently modified paths remained untouched. `git ls-files '*.js' '*.mjs' '*.cjs'` returned no tracked JavaScript-family source files. This is snapshot evidence; no Chromium, Unity, headset or clean-checkout run was part of this rerun. See [the exact TypeScript rerun](RELEASE_EVIDENCE.md#typescript-suite-rerun--2026-12-08-e59076e).

**Latest local acceptance evidence:** The full CI-equivalent non-browser/non-distribution/non-large-benchmark Python selection passed **3605/3605** on `5526e7818fa7ba18a933f326b2dd5866d822f935` (62 skips, 138 deselected, 5 warnings). At `1f6dd52972b3fd59fd3213901d1ad9cb404656ca`, the real SMART/OCP cancellation test on a synthetic 500k-vertex torus passed **2/2** with its 6 GiB test Job Object limit, and the pinned large-benchmark selection passed **5/5**. On current source `343ed1616a96d02fb2d70c874b63494224883f9b`, Rust formatting, all-target Clippy with warnings denied, and all **65** geometry-core tests passed. Browser and TypeScript results are recorded above. These used a shared dirty Windows worktree; unrelated PCVR, backend and browser test edits were left untouched. Existing separate evidence records a Unity `6000.5.4f1` PCVR Windows build but not a build of the current dirty Unity scene/settings snapshot. The Quest player was not launched; physical headset/metrology, clean-checkout packaging and hosted CI remain unverified. See the [current source and large-test evidence](RELEASE_EVIDENCE.md#full-python-and-large-geometry-follow-up--2026-12-07-1f6dd52).

**Latest exact-HEAD lifecycle verification:** Local `master` `8f362c924c3f717edae1d76855fc6dd9aa5c217d` passed the REST/MCP/CLI lifecycle selection **139/139** in 133.17 s; exact command and limits are in the [dated evidence](RELEASE_EVIDENCE.md#restmcpcli-lifecycle-parity-on-current-local-master--2026-12-06-8f362c9).
**Prior local rerun:**

**Latest performance profile:** Current `master` `eda803e` profiled a synthetic 100k-point preview at 1/2/4 workers with exact result parity. Four workers gave 120.27 ms median total, with cKDTree query at 63.85 ms and Rust centroid at 2.96 ms; the sequential two-worker sample had one large outlier. This does not measure HTTP/worker startup, reconstruction or a real scan; no additional Rust port is justified. See [100k profile evidence](RELEASE_EVIDENCE.md#synthetic-100k-in-process-preview-profile--2026-12-06-eda803e).

**Previous acceptance evidence (`894a45f`):** Local `master` source HEAD `894a45f25511753090fa52686b61a5265f3a39db` passed frontend typecheck and full TypeScript build/tests (**422/422**), focused multiscan/stage-sync/wizard migration tests (**42/42**), PCVR static contracts (**72/72**) and stage API/PCVR presentation tests (**23/23**). These are source/API checks, not a Unity build or live desktop/headset test. Detailed commands: [current local master verification](RELEASE_EVIDENCE.md#current-local-master-verification--2026-12-05-894a45f25511753090fa52686b61a5265f3a39db). At the final resource check, 6.72 GiB RAM was free: Chromium E2E, the actual Unity player/manifest build and the 500k SMART scan remain unverified. Synthetic ENOSPC is not physical disk exhaustion; no production geometry worker or hardware acceptance is claimed. Hosted CI was not run.

**Previous local follow-up:** On 2026-12-05, tested source revision `25d2f00f59b00bdd80775fb8baf23fc31585f73f` passed `npm run typecheck`, `npm run test:typescript` (**405/405**), `node --check web/app.js`, and the viewer lifecycle regression (**1/1**). `web/app.js` remains the only tracked handwritten JavaScript source and is outside the TypeScript `include`, so syntax validation does not establish JS type safety.

**Previous local follow-up:** On `master` `2229c29680a82465f116dd1b6a058945fdd6ba64` (source changes unchanged from `25d2f00`; later commits only updated docs), the Chromium multiscan reload E2E passed five consecutive runs (**5/5**); MCP cross-symmetry passed **5/5** with its focused proposal test passing twice; lifecycle restart/checkpoint tests passed **2/2**; and `tests/test_pcvr_build_process.py` passed **11/11** with fake processes. Exact commands and limits are in the [focused stability and lifecycle recheck](RELEASE_EVIDENCE.md#focused-stability-and-lifecycle-recheck--2026-12-05-2229c29680a82465f116dd1b6a058945fdd6ba64). No intermittent failure reproduced. No hosted CI ran. After these tests and the documentation check, 8.81 GiB RAM was free, below the 10 GiB safety gate; no current-candidate 500k scan benchmark or Unity PCVR build ran. Quest/Meta Link, camera calibration, and physical measurement still require separate acceptance.

**Latest local follow-up:** On `master` `9280f4445132c53dceeb28e666e78449d7cb24ed`, focused restart and parity coverage passed **6/6**, including SMART startup recovery from `RUNNING`, `PAUSE_REQUESTED` and `CANCEL_REQUESTED`. CLI and MCP integration tests cover cancel and controlled pause/resume. Exact command and limits: [SMART restart status matrix](RELEASE_EVIDENCE.md#smart-restart-status-matrix--2026-12-05-9280f44). These use seeded state and a controlled engine, not production SMART recovery. Free RAM after tests was 6.43 GiB, below the 10 GiB gate; no 500k scan stress or Unity PCVR build ran. No hosted CI.

**Current `master` addendum:** Commit `b3ddc5f` extracts shared frontend run-error reporting. `npm run typecheck` passed and the focused new Node test passed **3/3**. The full TypeScript suite and hosted CI were not rerun; command and revision are in the [web extraction evidence](RELEASE_EVIDENCE.md#web-run-error-reporting-extraction--2026-12-05-b3ddc5f).

**Latest frontend verification:** Source candidate `b725da99b9b6008e04df7222d68e017ff5b82e83` passed `npm run typecheck`, `npm run test:typescript` (**409/409**), and the candidate editability test (**4/4**). `node --check web/app.js` passed on current `master` `0c44b93` (docs-only above that source). Details: [current master frontend verification](RELEASE_EVIDENCE.md#current-master-frontend-verification--2026-12-05-b725da9). No hosted CI or Chromium browser E2E ran for these web commits.

**Latest targeted rerun:** On current `master` `f071656f4e42a1bb72858aa41504fd7f242f15d0`, lifecycle recovery/CLI/MCP passed **6/6**, PCVR process harness **11/11**, MCP symmetry **5/5**, and Chromium multiscan reload **1/1**. Exact commands and limits: [current master targeted verification](RELEASE_EVIDENCE.md#current-master-targeted-lifecyclebrowser-verification--2026-12-05-f071656). Free RAM was 5.05 GiB; no large-scan stress or Unity build.

**Latest change-specific verification:** On `master` commit `3c1b6accdb457010d78baf009ee4a4af0a7b9ae2`, the focused Rust/NumPy distance and surface-precision suite passed **39 tests**. Paired 500-point fixture microbenchmarks and their forced-NumPy controls are recorded under `docs/superpowers/evidence/validation-precise-distance-2026-12-04*.json`; they preserve candidate decisions and hashes but do not establish production-scan speedup or physical accuracy. On `c523afe70dcaec6db84439c9b87e6e9401181ef1`, the focused Windows MCP stdio lifecycle tests passed **2/2** after making the test subprocess stderr handle compatible with pytest capture. On `1a4c2bd6ccd342f8a40aaa087101dcc9610d628b`, the desktop/VR source-only UI pass passed **17 frontend tests and 92 PCVR/locale tests**. No runnable Tauri or Unity package was present in the checkout, and RAM was 2.2 GiB, so no build or runtime session was started. Details and limits are in the [master verification record](RELEASE_EVIDENCE.md#master-windows-mcp-stdio-follow-up--2026-12-04-c523afe70dcaec6db84439c9b87e6e9401181ef1) and [desktop/VR light pass](RELEASE_EVIDENCE.md#desktop-and-vr-light-pass--2026-12-04-1a4c2bd6ccd342f8a40aaa087101dcc9610d628b). Physical Quest/Meta Link and camera-calibration acceptance remain separate.

Scan2CAD Studio is the product in the `Harfusha/mesh2cad-studio` repository. Its current source includes a guided browser/desktop Studio, a separate Quest PCVR client, local HTTP and MCP interfaces, family/general/adaptive reconstruction, and project-bound review/export workflows.

## Version and platform meaning

| Item | Current source definition | Meaning |
|---|---|---|
| Product version | `1.0.0` | Product/desktop identity; not an acceptance result. |
| Python engine/package version | `0.6.0` | Engine package identity, deliberately distinct from product version. |
| Default release channel/status | `beta` / `BETA_NON_CERTIFIED` | Manifest policy; does not mean that the release gate has passed. |
| Locked development/release environment | Windows x64, Python 3.11, `uv` 0.11.30 | The environment encoded in `pyproject.toml`/`uv.lock`. Package metadata's `>=3.11` is broader than that reproducible target. |
| Desktop | Tauri 1.x + packaged Python sidecar | Windows NSIS build path. Linux/macOS source experiments do not establish supported desktop distributions. |
| PCVR | Separate Unity Windows player, optionally bundled by Tauri | Windows/Meta Horizon Link workflow. Bundling requires a completed `dist/pcvr` build; this is not a standalone Quest application. |

Sources: [release manifest](../scan2cad_recovery/release_manifest.py), [Python project configuration](../pyproject.toml), [Tauri configuration](../src-tauri/tauri.conf.json), [PCVR guide](../pcvr/README.md).

## User-requested engineering goal — in progress

The [2026-12-03 design](superpowers/specs/2026-12-03-unified-studio-strict-quality-design.md) and [implementation plan](https://github.com/Harfusha/mesh2cad-studio/blob/3d3105e48587472d38ddb6c67c6afc9be902bbc1/docs/superpowers/plans/2026-12-03-unified-studio-strict-quality.md) track unified desktop/PCVR lifecycle, strict TypeScript source migration, stronger static/test gates and measured optimization. Tauri can manage an optionally bundled Unity Windows companion through the existing local backend, with project handoff and bounded process cleanup. Desktop and VR remain separate native clients. Hardware/runtime acceptance is pending.

**Shared stage state is implemented in source; runtime acceptance remains pending.** Desktop Studio persists local stage changes and hydrates the active workspace from the authenticated project stage route. The PCVR orchestrator now reads that route every two seconds and continues to post local VR transitions. Both clients validate project identity and stage name/index before applying a remote state. This synchronizes stage selection only; it does not unify the native clients or prove browser/Unity runtime behavior. The historical release-evidence heading describing bidirectional synchronization is not current acceptance evidence. The source change has focused TypeScript, PCVR static-contract, stage API and locale packaging tests; browser and Unity verification remain open.

**Cross-client stage contract rechecked (dirty working tree based on `d5dad1a`, 2026-12-08):** The Studio synchronizer passed **6/6** Node tests; stage API and PCVR source-contract tests passed **23/23**; the nullable/analyzers-as-errors .NET harness passed **190 production guidance/locale assertions**. The C# harness project enables nullable analysis and .NET analyzers with warnings as errors. These checks cover source contracts only; they do not prove a running Tauri/Unity session.

## Capability map

“Present in source” below means that the implementation or entry point exists. Runtime availability and evidence requirements remain specific to each row.

| Area | Present in source | Scope / evidence boundary |
|---|---|---|
| Guided Studio | Project library and Add scans → Prepare → Build → Review & export journey; English default and Czech option | Browser checks and screenshots do not prove native installer or headset behavior. See the [beginner guide](BEGINNER_GUIDE.md). |
| Source import and calibration | PLY/OBJ/STL upload, intake validation, physical-scale questions, explicit scale sharing and frame registration | Public intake bounds inputs and serializes geometry processing. Interrupted requests and failed publication preserve the previous project revision. Scale metadata and user confirmation provide no independent metrology evidence. |
| Multiple scans | Registration proposal/status/preview, manual rigid adjustment, confirmation and derived observed-points source | A successful merge is not CAD, does not fit away scale mismatch and does not fill hidden regions. |
| Family-oriented CAD | Family proposals, parameterized builds and supported rebuild paths | Supported family/parameter sets differ by tool; arbitrary meshes are not automatically editable analytic parts. |
| General and smart reconstruction | Source-preserving surface and CAD reconstruction paths. SMART retries a rejected voxel reduction once with CPU quadric reduction when the boundary or topology differs at the maximum face budget. OpenCASCADE solid export and STEP roundtrip checks run in child processes; their running HTTP jobs can be paused or cancelled, and interrupted STEP/STL publication is recovered on retry. | Read the actual representation and validation, including the reduction backend. Open surfaces and tessellated exports have their own validation results. Other phases stop at safe boundaries. |
| Adaptive reconstruction | Backend registry, evidence map, candidate competition, clarification, persisted receipts and checkpoint continuation. Imported coordinates retain double precision through calibration and rigid registration. | Backend registration does not establish installed optional code/weights, runtime success or real-data accuracy. |
| Candidate review and changes | Stored candidate history, validation, hash-bound approval and candidate-change preview/confirm/reject | Approval concerns the exact candidate; it does not certify manufacturing suitability. Parameter bindings are only available when supported. |
| Cleaning and symmetry | Fixture alignment/removal proposals, manual selection/crop, outlier preview, mirror-plane/cross/rotational proposals and reviewed mesh paths | Ambiguous/unsupported results remain questions or preview-only. Inferred repair retains its uncertainty and provenance. |
| Photos | Validated local images, annotations, scan-photo ties, camera-pose review/confirmation and region projection | Photos and local vision proposals do not directly establish physical scale, missing depth or approved CAD. |
| Exports and inspection | STEP/STL and candidate-dependent bundles, DXF/drawings, metrology summaries and preview/measurement tools. The Python PMI exporter binds supported numeric size and form tolerances to an unambiguous face on a hash-identified solid. It verifies the AP242 geometry, values, associations and typed length bounds in OpenCASCADE before publishing. | Export availability varies by representation and stored evidence. AP242 round-trip checks and computed deviation provide software evidence. Independent CAD interoperability and physical metrology are separate checks. |
| MCP | Main scan-to-CAD flow, project/geometry tools, review/confirmation, adaptive tools and local-AI status | [The MCP reference](MCP_CAPABILITY_MATRIX.md) lists actual registrations. It is not full parity with REST/Studio. `cad_compile_script` is registered but explicitly disabled. |
| HTTP services | Route factories plus remaining CAD/cleaning routes in `api.py`; project events and authenticated operations | Router/service extraction is partial. Live `/openapi.json` describes the running server; an old contract snapshot or endpoint count may not. |
| Job continuation | HTTP SMART GPU job controls and adaptive continuation from input-bound checkpoints | MCP guided workflow transitions apply to persisted records; targeted SMART controls delegate to the configured authenticated loopback API. MCP adaptive resume uses the shared execution service and checks the workflow type. `scan2cad-workflow` calls the existing authenticated loopback REST controls; the separate one-shot reconstruction CLI exposes no durable job controls. |
| Local AI | Ollama/llama.cpp identity checks, local GGUF registration and rule-based tasks; adaptive Ridge predictor | Profiles are configuration, not installed models. A rule result is distinct from model inference. See [local AI runtime documentation](OFFLINE_MODELS_MANIFEST.md). |
| CPU / Rust / CUDA | CPU CAD, selected native Rust kernels and optional GPU operations | Octree uses Rust to partition qualifying nodes of at least 50,000 points when the loaded DLL supports it. Smaller nodes and unavailable native kernels use NumPy. Balanced multiscan sampling during confirmation uses the CPU float64 world grid through Rust or NumPy. Check actual device and capability results for the other paths. |
| Workspace integrity | SQLite/project files, revision checks, immutable publication, explicit schema migration, v2 backup/verify/restore and audit | Existing old schemas require the migration command. V1 backup archives are rejected; restore requires a new, non-existing destination. |
| PCVR | Project/model navigation, supported inspection and editing actions, capture/review guidance, local HTTP/WebSocket handoff | Actual camera access, tracking, player behavior and hardware acceptance remain separate from source/static checks. See [PCVR acceptance](QUEST_PCVR_ACCEPTANCE.md). |
| Distribution | Windows build script, Python/wheel/native/web packaging, Tauri sidecar identity and installer integrity checks | The existence of scripts or a checked-in binary does not establish a fresh successful build or a clean Windows installation. |

The implementation boundaries and source owners are explained in [architecture](ARCHITECTURE.md). Detailed operational commands belong in the [integration guide](INTEGRATION_GUIDE.md), [Windows guide](WINDOWS_CLEAN_INSTALL_GUIDE.md) and [troubleshooting guide](TROUBLESHOOTING_AND_FAQ.md).

## What the repository checks — and what that establishes

The [main CI workflow](../.github/workflows/ci.yml) defines Windows Python/browser checks, frontend type/syntax/unit checks and Rust geometry/Tauri checks. The [PCVR geometry workflow](../.github/workflows/pcvr-geometry.yml) defines additional verification. Read the current workflow and the actual run results together: configuration is not a passing run.

The following distinctions are intentional:

- **Source/static checks:** syntax, type checks, registration/schema checks and code inspection.
- **Automated behavior checks:** Python, browser, native geometry and workflow tests using their declared fixtures/environment.
- **Distribution acceptance:** built artifact integrity, a fresh Windows install, startup, workspace persistence and process shutdown receipts tied to those artifacts.
- **PCVR acceptance:** the player and real headset/cameras/controllers in the supported runtime.
- **Physical acceptance:** independent real scan/CMM evidence tied to the evaluated source/model artifacts. Synthetic fixtures cannot substitute for it.

For example, the checked-in [Unity compilation record from 2026-11-30](superpowers/evidence/pcvr-unity-compile-2026-11-30.json) records batch import/C# compilation with zero compile errors. It explicitly records **no Play Mode, XR simulation, player, emulator or headset runtime exercise**. It must not be summarized as a verified Quest workflow.

Recent UI work is documented in dated evidence directories such as [guided Studio](evidence/guided-studio-2026-11-29/README.md), [professional refinement](evidence/professional-refinement-2026-11-29/README.md) and [finished workflows](evidence/finished-workflows-2026-11-29/README.md). Those records retain their own scope; they do not automatically validate later commits or every product feature.

## Release status and open work

A new release decision requires a current [`release_gate.py`](../scan2cad_recovery/release_gate.py) run and matching receipts. The product version/default beta label does not bypass missing installation, shutdown, model-runtime or independent physical evidence. This documentation update does not create a new acceptance receipt or declare the product production-ready.

Use these documents for their specific purposes:

| Document | Purpose |
|---|---|
| [Product direction](SCAN2CAD_PRODUCT_SPEC.md) | Intended user outcome and acceptance requirements. Requirements are not implementation claims. |
| [Live project plan](PLAN.md) | Outstanding implementation and acceptance work. [Historical evidence](SCAN2CAD_COMPLETION_PLAN.md) records dated slice status. |
| [Audit traceability](SCAN2CAD_AUDIT_TRACEABILITY.md) | Requirement-to-implementation/evidence history. |
| [Workflow lifecycle map](WORKFLOW_LIFECYCLE_MAP.md) | Current REST/MCP/CLI lifecycle routes, focused test coverage and evidence limits. |
| [Release evidence](RELEASE_EVIDENCE.md) | Dated commands, observations, limitations and acceptance records. |
| [Historical requirements matrix](REQUIREMENTS_TRACEABILITY.md) | November 2026 snapshot retained for context, not today's completion status. |
| [Documentation index](README.md) | Navigation between current guides, references and historical material. |

When an interface or capability changes, update its current guide/reference in the same change. Record new verification with the source revision, exact command, environment and dataset instead of copying old test totals or marking an entire area “complete” from module presence alone.
