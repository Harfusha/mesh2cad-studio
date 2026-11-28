# Scan2CAD: test, coverage and performance report

Date: 2026-11-28  
Repository: `C:\Ostatní\Scan2Cad`  
Scope: current working tree, including pre-existing uncommitted changes. No dirty files were reset or stashed.

## Results

| Suite | Result | Runtime / evidence |
|---|---:|---|
| Full non-browser, non-distribution matrix: `uv run --locked --no-sync pytest -m "not browser and not distribution" --no-testmon --tb=short -q --durations=15` | 2,475 passed, 5 skipped, 44 subtests passed; 93 deselected | 28m 58s. Slow, GPU, API, processing, persistence, regression and E2E markers were included. |
| Browser GUI: `uv run --locked --no-sync pytest -m browser --no-testmon --tb=short -q` | 89 passed | 15m 42s, Playwright/Chromium. |
| Distribution smoke tests: `uv run --locked --no-sync pytest -m distribution --no-testmon --tb=short -q` | 4 passed | 31.11s; checks the existing wheel, standalone CLI reconstruction and installer `--help`. |
| Python unit/integration coverage, excluding the timing-sensitive 1M-point case while collecting coverage | 2,134 passed, 5 skipped, 44 subtests passed; 434 deselected | 28m 19s. Coverage instrumentation was not used for latency claims. |
| 1M-point spatial LOD stress case, standalone | Passed | The test's `< 3.0s` assertion passed; standalone pytest wall time was 1.97s. It also passed in the full non-browser matrix. |
| Focused corrected regressions | 113 passed; model/runtime/preview subset 57 passed | Route/OpenAPI, VR preview limits, PCVR HUD contracts, photo pose, safe model-runtime mocks and release-gate cases. |

The full matrix collected 2,573 tests. Its 93 deselected were the 89 browser tests and 4 distribution tests; both marker groups were run separately afterward. Across these runs, 2,568 tests passed and 5 were skipped, with 44 subtests passing.

## Python statement coverage

`coverage.xml` records **30,060 of 37,391 statements covered: 80.39%** for `scan2cad_recovery/`. Branch coverage was not enabled (`branches-valid=0`), and the Python coverage configuration does not include the web JavaScript, Tauri host or Unity C#.

Largest remaining low-coverage modules include `design_geometry_worker.py` (0%), `design_worker.py` (0%), `mesh_acceleration.py` (25%), `launcher.py` (25%), `server.py` (26%), `gpu_implicit.py` (33%), `acceptance_validator.py` (34%), `release_gate.py` (39%), `model_manager.py` (47%) and `universal_cad_reconstruction.py` (63%). Some contain platform-, GPU-, subprocess- or hardware-dependent paths that were not executed by the portable suite. These percentages are statement coverage, not proof of output correctness.

## PCVR and GUI evidence

- Browser UI: 89 Playwright/Chromium browser tests passed. This covers the web studio UI in Chromium; it does not exercise the packaged Tauri host's native window and OS integration end to end.
- PCVR simulator run (Unity built-in sequence-point coverage, Development player with coverage enabled): `QuestCaptureHud` 67/116 sequence points (57.76%); `QuestPcvrSceneBuilder` 321/336 (95.54%); `BuildHud()` 101/101. Generated UI events and HUD toggles were exercised through Meta XR Simulator. This is sequence-point coverage, not branch coverage.
- The installed Unity editor was 6000.5.4f1 while `pcvr/ProjectSettings/ProjectVersion.txt` pins 6000.0.66f2. The coverage probe used an isolated project copy to avoid migrating the shared dirty project. The pinned editor's clean release build was not verified.
- Static PCVR contracts passed in the full matrix. Physical controller inputs, passthrough camera permissions, stereo capture quality, headset thermals and actual Quest tracking remain unverified.

## Performance and stress

The full uninstrumented run's slowest cases were dense mirror export over stdio MCP (91.72s), dense cross mesh review after safe reduction (66.58s), dense mesh boundary-preserving preview (63.82s), and dense cross candidate over stdio MCP (59.82s). These are single-run timings on this workstation, not comparative benchmarks or latency guarantees.

The 1M-point spatial LOD case enforces the existing 3-second budget and passed when run without coverage. Coverage instrumentation is deliberately excluded from that timing measurement.

## Test and contract corrections made

- Updated API route and OpenAPI snapshots from the current app contract.
- Aligned regression limits with the implementation's 500,000 point/triangle budget and the imported physical-scan registry status.
- Updated PCVR HUD assertions to the current Czech labels and compact status string.
- Made photo-pose forwarding and terminal opt-in assertions resilient to formatting while still checking the contract.
- Patched model/release-gate tests at the actual `safe_local_urlopen` boundary. The old tests patched `urllib.request.urlopen`, which the production safe opener bypasses; with Ollama online, those tests could contact the live local runtime. The corrected tests use deterministic response stubs.

## Warnings and unverified areas

- Five tests were skipped by their runtime conditions; the full run did not produce per-skip reasons in the retained summary.
- Distribution smoke tests passed against available artifacts, but those artifacts do not identify a fresh build of this dirty working tree: the wheel is dated 2026-11-24, the PCVR build 2026-11-27, and the available desktop installers 2026-11-07/19. These results verify those existing artifacts only; they do not prove the current source tree builds or installs cleanly.
- No physical Quest/controller session or contact-CMM measurement was available. Emulator/software results do not establish those hardware acceptance criteria.
- Pytest emitted one Starlette/httpx deprecation warning and two VTK `GetData()` deprecation warnings.

## Follow-up: Rust adaptive LOD (2026-11-28)

- Added a native Rust kernel that returns the first original point index for each lexicographically ordered voxel. Adaptive LOD still selects the same source points and normals; NumPy remains the fallback when the native DLL or symbol is unavailable.
- Rebuilt `crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll` and refreshed the packaged `scan2cad_recovery/scan2cad_geometry_core.dll`. Both files had matching SHA-256 `7A362356D5453093AAEBDC92E20FE810EE48A7DA31FE3A11DDBD05DB0F596DDD` after the copy.
- Full Python unit/integration coverage on this source revision, excluding only the 1M-point timing case: **2,139 passed, 5 skipped, 434 deselected, 44 subtests passed** in 33m 48s. Command wrote a separate artifact, `coverage_after_rust_lod.xml`, leaving the earlier `coverage.xml` intact.
- Current measured Python statement coverage: **30,100 / 37,414 = 80.45%**. Branch coverage remains disabled (`branches-valid=0`). `rust_geometry.py`: 65.37%; `adaptive/evidence_map.py`: 84.60%.
- Fresh Rust validation: `cargo test --manifest-path crates/scan2cad-geometry-core/Cargo.toml` — **12 passed**; release build succeeded; `cargo fmt -- --check` passed. Final targeted pytest after packaging — **25 passed**, including packaged-DLL ABI, NumPy fallback, int32 overflow rejection, 1M stress limit, and exact point/normal parity. `ruff check` passed.
- Deterministic 1M-point microbenchmark, five paired runs: current NumPy LOD median **1.166 s**; native Rust index LOD median **0.117 s**; **9.94×** speedup. Both returned the same 64,000 original point rows and matching normals. This measures the LOD decimation kernel on one Windows/Python 3.11.9 host, not full pipeline latency or a cross-machine guarantee.
- Not rerun: browser suite, full non-coverage suite, fresh wheel/desktop installer build, physical Quest/passthrough/controller, contact CMM, and real-scan acceptance. The separate full and browser runs above remain earlier evidence; this follow-up does not claim fresh desktop-release or physical-hardware acceptance.

## Follow-up: branched coverage and acceptance input gates (2026-11-28)

- Final Python unit/integration branch-coverage run after the malformed CMM guards: **2,158 passed, 5 skipped, 434 deselected, 44 subtests passed**, 3 warnings, 36m 36s. Overall line coverage **80.58%** (30,151/37,418); branch coverage **66.69%** (8,667/12,996); combined coverage **77%**. Only the 1M-point timing test was deselected for this instrumented run.
- Added fail-closed regressions for non-object CMM roots and scenario fields, non-list CMM scenarios, invalid physical scale factors, missing calibration certificates, missing scan files, and synthetic-data provenance. Red runs reproduced raw `TypeError`/`AttributeError` failures for malformed JSON structures; these now raise `AcceptanceValidationError`, including `EXACTLY_15_SCENARIOS_REQUIRED_FOUND_INVALID_TYPE` for a non-list scenario collection.
- Acceptance gate regressions plus existing spline, physical-dataset and holdout tests: **39 passed**. Targeted `acceptance_validator.py` coverage: **89.76% lines**, **81.25% branches** (205 statements, 64 branch arcs; 12 partial branches). Ruff and the changed-file diff whitespace check passed.
- Coverage artifacts: `coverage_final_unit_integration.xml` is the final aggregate; `coverage_acceptance_gates.xml` is focused; older `coverage_branch_after_rust_lod.xml` predates the malformed CMM guards.
- Remaining physical/device limits: no physical Quest/controller session, contact CMM, or independent real-scan acceptance; no fresh wheel or desktop installer build. Emulator coverage cannot prove those hardware and metrology gates.

## Follow-up: current PC host checks (2026-11-28)

- Current Tauri host unit tests: **8 passed**. Frontend `npm run typecheck` and `npm run build` both passed.
- Fresh Python wheel built in an isolated temp directory; the distribution asset test passed. The wheel includes the current native geometry DLL, SHA-256 `7A362356D5453093AAEBDC92E20FE810EE48A7DA31FE3A11DDBD05DB0F596DDD`, matching the packaged source DLL.
- Project-local `target\release` build failed in `tauri_build::build()` with Windows `Access is denied. (os error 5)`. A clean temp `CARGO_TARGET_DIR` built the release binary in 1m 41s, passed **8/8** release-profile Tauri tests, and produced a fresh NSIS installer. The installer's `--help` smoke command exited **0**. Project-local target state/permissions are implicated; exact denied OS operation remains unknown. Installer was not installed or GUI-driven.

## Follow-up: expanded direct worker, GPU and performance coverage (2026-11-28)

- Fresh full selected Python run: `uv run --locked --no-sync pytest -m "unit or integration" --no-testmon --deselect=tests/test_adaptive_reconstruction_e2e.py::test_spatial_lod_massive_cloud_a24 --cov=scan2cad_recovery --cov-branch --cov-report=xml:coverage_goal_full_2026-11-28.xml --cov-report=term-missing:skip-covered --tb=short -q` — **2,257 passed, 5 skipped, 407 deselected, 44 subtests passed**, 3 warnings, 27m 16s. Fresh coverage: **81.37% lines** (30,447/37,420), **67.42% branches** (8,763/12,998), 78% combined. XML: `coverage_goal_full_2026-11-28.xml`.
- Added direct tests for geometry design worker config/mesh guards and design worker CAD/STEP round trips. Targeted coverage: `design_geometry_worker.py` **97.92% lines / 91.67% branches**; `design_worker.py` **97.53% / 85.71%**.
- Added unit coverage for `gpu_implicit.py`: Fourier encoding, finite SDF gradients, one-step CPU training, chunked grid evaluation, and mesh hole repair. **5 passed; 100% line and branch coverage**.
- Expanded mesh acceleration validation: **63 tests passed** across unit/GPU markers, 1 warning; focused module coverage **96%**. The full selected aggregate sees **84.30% lines / 89.22% branches** because GPU-only tests are excluded from that aggregate.
- GPU point-cloud suite: **160 passed** across kNN, runtime, cleanup, sampling, precision, normals, world transforms, and Smart GPU engine. Focused `gpu_pointcloud.py` coverage **88% lines / 83.48% branches**; the unit/integration aggregate alone reports 63.31% / 51.34% because it excludes the GPU marker suite. Two regression test modules now carry the required `unit` marker.
- Standard benchmark harness, 3 measured runs per size after warmup, exactness passed for every case on Windows 10 / Python 3.11.9 / PyTorch 2.13.0+cu130 / RTX 5070 Ti: at 1k / 10k / 50k points, LOD median 0.00 / 0.04 / 0.19 s, cKDTree kNN median 0.00 / 0.02 / 0.10 s, cached kNN 0.00 / 0.02 / 0.09 s, tiled GPU kNN 0.00 / 0.01 / 0.06 s. Small values are rounded to 0.01 s; these are local reference measurements, not guarantees. Peak RSS was approximately 972 / 980 / 1,013 MB.
- Re-ran the 1M-point adaptive LOD stress test without coverage: **passed in 1.07 s** (test call duration), below its 3 s budget.
- Rust decision remains selective: the paired five-run 1M-point LOD kernel benchmark recorded earlier in this report showed **9.94×** speedup with exact point/normal parity. That supports retaining Rust for this measured index-selection kernel only; it does not justify rewriting unrelated Python/CAD, network/stdio, or device-bound paths. No additional Rust rewrite was benchmark-proven in this follow-up.
- Unity simulator and desktop host were not repeated in this follow-up; their earlier evidence remains historical. Physical Quest/controller/passthrough and contact-CMM acceptance remain unverified. Fresh browser and distribution suite results are recorded in the next addendum.

## Follow-up: current complete test matrix (2026-11-28)

- Full non-browser/non-distribution matrix on the current working tree: `uv run --locked --no-sync pytest -m "not browser and not distribution" --no-testmon --tb=short -q --durations=15` — **2,571 passed, 5 skipped, 93 deselected, 44 subtests passed**, 3 warnings, 26m 20s. This includes slow and GPU-marked tests and supersedes the older 2,475-test result above.
- Browser suite on the current tree: `uv run --locked --no-sync pytest -m browser --no-testmon --tb=short -q` — **89 passed**, 2,580 deselected, 1 warning, 12m 48s.
- Distribution smoke suite: `uv run --locked --no-sync pytest -m distribution --no-testmon --tb=short -q` — **4 passed**, 2,665 deselected, 1 warning, 20.35s. It exercises available release artifacts and installer `--help`; it does not install or drive the native GUI.
- The first uninstrumented full-matrix attempt emitted repeated setup errors after roughly 22% and was interrupted without a traceback. A clean immediate fail-fast rerun then completed the entire matrix with all tests passing; the transient cause is unknown and remains a flakiness risk.
- Native Windows GUI was not visually driven. The fresh NSIS package was built and its help smoke tested earlier, but not installed; Tauri host tests/build and web Playwright tests do not prove installer UX, native window input, XR runtime activation, or physical headset behavior.
- After that full matrix, added direct launcher/server unit cases for CLI routing, loopback binding, token secrecy, browser/desktop aliases, invalid ports, Uvicorn failure cleanup, and Ctrl-Break. Targeted server/launcher run: **20 passed**; focused line coverage is **95% for `launcher.py` and 98% for `server.py`**. These 19 new test cases are not included in the 2,571-test full-matrix count above. Remaining uncovered executable logic is limited to defensive/platform branches; module `__main__` guards are naturally excluded from import-based unit coverage.
- Added release-gate helper and CLI cases for contained hash evidence, Ed25519 trust-anchor verification and tampering, clean-install lifecycle requirements, explicit report overwrite, and fail-closed release status. Release gate + existing release suites: **47 passed**, focused `release_gate.py` coverage **79% lines / 72.95% branches / 77.32% combined**, up from 73% combined before the new cases. Coverage artifact: `coverage_release_gate.xml`. These latest tests are not included in the 2,571-test full-matrix run or 81.37% aggregate above.
- Final fresh full unit/integration branch-coverage run after those additions: **2,284 passed, 5 skipped, 407 deselected, 44 subtests passed**, 3 warnings, 29m 03s. Latest aggregate: **81.69% lines** (30,569/37,420), **67.71% branches** (8,801/12,998), **78.09% combined**, artifact `coverage_goal_latest_2026-11-28.xml`. The 1M-point timing test was excluded from instrumentation and passed separately in 1.07s.
- In that latest aggregate `launcher.py` is **95% line / 90% branch**, `server.py` **97.62% / 75%**; `release_gate.py` aggregate is **52.35% / 40.16%** because most existing release tests are marked slow and excluded from this unit/integration aggregate, and signed physical acceptance/runtime proof needs external evidence. Focused release-gate helper and CLI tests report **77.32% combined**; no synthetic data was treated as physical evidence.
- Rust geometry crate revalidated with native `cargo test` — **12 passed**, `cargo fmt --check` passed. `uv run cargo` failed because Cargo is not a Python tool; direct native Cargo succeeded.
