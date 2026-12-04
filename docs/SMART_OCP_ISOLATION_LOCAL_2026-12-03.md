# SMART OpenCASCADE isolation: local evidence

Source under test: changes based on `0c0cc5f987d184d45fc0b31c42d869260aa97a82` in the `scan2cad-ocp-isolation` worktree. Windows x64, Python 3.11.9, CPU forced, OMP and OpenBLAS limited to two threads. These results concern synthetic software tests, not physical measurements.

A synthetic closed torus with 500,000 vertices and 1,000,000 triangles (SHA-256 `ce1e3edf2761606fd956df4ee3fbd5384df452cfe95faf9e2801349d5f286a89`) previously produced independent `/health`, job status, and event timeouts on `0c0cc5f` while the SMART thread was in `sewing.Perform()`. The diagnostic receipt is `D:\CodexScratch\scan2cad-torus-independent-health-20261203-163435\receipt.json`.

An isolated experimental source run reached `solid_exported`; health and status remained responsive for roughly 25 seconds, after which connections were refused. The cause of the lost listener was not captured, and the original cleanup used `os.kill(pid, 0)`, which is not a valid Windows liveness probe. Receipt: `D:\CodexScratch\scan2cad-ocp-isolation-99960397ecee\receipt.json`.

A second run with process-exit monitoring continued for 35 seconds after the same stage began, with no request timeout. It recorded 73 successful `/health` calls (maximum 62 ms) and 55 successful status calls (maximum 31 ms). Repeated diagnostic stacks showed `sewing.Perform()` in the child process and the parent waiting for it. The run deliberately stopped while reconstruction was still running; it did not validate the final STEP output or a complete large-scan lifecycle. Receipt: `D:\CodexScratch\scan2cad-ocp-process-monitor-0c8fd71e6e02\receipt.json`. All owned processes were absent after cleanup; one cleanup attempt reported Windows access denied while the process was already exiting.

The focused suite `python -m pytest -q --no-testmon tests/test_run_cli_smart_worker.py tests/test_smart_solid_worker.py tests/test_smart_gpu_engine.py` passed 34 tests before the subsequent rollback-hardening change. After that change, `python -m pytest -q --no-testmon tests/test_run_cli_smart_worker.py tests/test_smart_solid_worker.py tests/test_smart_solid_publish_rollback.py` passed eight tests. The selected changed Python files also passed `python -m ruff check --select F821`. These do not replace a full local suite or a built desktop-sidecar test. Internal CLI dispatch is covered in Python; a real frozen PyInstaller sidecar remains unverified. Pause and cancel retain their stage-boundary semantics and do not interrupt an in-progress OpenCASCADE call.

The focused lifecycle and geometry run `python -m pytest -q --no-testmon tests/test_reconstruction_jobs.py tests/test_open_surface_draft.py tests/test_multi_closed_solids.py tests/test_nonmanifold_diagnostics.py` passed 56 tests after rollback hardening, with one Starlette/httpx deprecation warning. The whole-checkout `python -m ruff check . --output-format concise` also passed.

## Frozen-sidecar follow-up on `2e18acc`

A Windows one-file sidecar was built from this candidate and the project PyInstaller recipe in a dedicated `uv.lock` environment. Only the source and freshly compiled Rust DLL paths were overridden in the copied recipe. The standard PyInstaller header rewrite failed with `MemoryError` under a 2 GiB job limit while processing the 1.75 GiB EXE. An experimental build wrapper replaced the full-file PE timestamp and checksum rewrites with bounded header writes; it produced a byte-identical result to the standard functions on a small Windows EXE, and the cached build then completed under the same limit. This is an experimental wrapper, not a successful unmodified release build. Receipts: `D:\CodexScratch\scan2cad-release-2e18acc\pyinstaller-receipt.json` and `D:\CodexScratch\scan2cad-release-2e18acc\pyinstaller-bounded-receipt.json`.

The resulting real frozen EXE (SHA-256 `9dde6ebe5cc465aff06375ecf68561029cac7b41e84c58a453c8c153e372e65f`) ran its internal worker on a synthetic 2 × 4 × 6 box. STEP reopened as one valid solid with volume 48 mm³, and STL was produced. Receipt: `D:\CodexScratch\scan2cad-release-2e18acc\frozen-worker-receipt.json`.

An HTTP run through the frozen server completed Fandisk reconstruction and returned a STEP-roundtrip-valid candidate that still requires review. However, `/health` and job requests timed out during the subsequent metrology/validation stage. An independently instrumented source run reproduced the timeout and repeatedly captured the serving process inside `validate_step_roundtrip`, specifically CadQuery STEP import and volume evaluation. Receipts: `D:\CodexScratch\scan2cad-frozen-fandisk-b9376516162f\receipt.json` and `D:\CodexScratch\scan2cad-source-fandisk-stacks-c09ef6f66bfa\receipt.json`. A separate frozen 500,000-point torus run remained responsive but ended `FAILED_TERMINAL` in `solid_exported` under a 3 GiB test job limit; its worker exit reason was not captured, so the limit cannot be asserted as the cause. Receipt: `D:\CodexScratch\scan2cad-frozen-http-81bbe6a5ce03\receipt.json`.

After moving fresh STEP validation into the worker, the instrumented source Fandisk run completed with a valid STEP roundtrip and a candidate requiring review. All 59 post-start `/health` samples succeeded (maximum 63 ms), as did all 45 status samples (maximum 32 ms). It used CPU and a 3 GiB test process-tree limit. Receipt: `D:\CodexScratch\scan2cad-source-fandisk-validation-fix-c8867b396597\receipt.json`. This result predates a new frozen build of the validation change.

After the validation change, the following CPU-forced run passed 98 tests. A second run with the same options and `tests/test_smart_step_validation_parity.py` passed both legacy-versus-isolated multi-solid and loose-face cases. Each run reported one Starlette/httpx deprecation warning.

```text
uv run --locked --no-sync pytest -q --no-testmon tests/test_smart_step_validation_worker.py tests/test_smart_solid_worker.py tests/test_smart_solid_publish_rollback.py tests/test_run_cli_smart_worker.py tests/test_smart_gpu_engine.py tests/test_reconstruction_jobs.py tests/test_reconstruction_job_logging.py tests/test_open_surface_draft.py tests/test_multi_closed_solids.py tests/test_nonmanifold_diagnostics.py
```

## In-stage pause and cancel

On source based on `195b62f184f330f2ecb8d0a1e8f932d1e1f4c7f8` plus the in-stage interruption changes, live loopback Fandisk tests used CPU and a 3 GiB process-tree limit. Pause during the observed solid worker reached `PAUSED` in 0.453 seconds, retained the `mesh_prepared` checkpoint, stopped the worker, and resumed to a completed job with a valid STEP roundtrip and a candidate requiring review. Cancel during the observed STEP validation worker reached `CANCELLED` in 0.594 seconds, retained the `solid_exported` checkpoint, stopped the worker and published no result. Each test recorded exactly one corresponding terminal event and an unchanged source hash. Receipts: `D:\CodexScratch\scan2cad-live-pause-711a1f459bba\receipt.json` and `D:\CodexScratch\scan2cad-live-cancel-validation-e18f1839c79f\receipt.json`. These are software timing observations, not physical measurements; other processing stages still stop at their safe boundaries.

A separate live REST cancellation on the synthetic 500,000-point, 1,000,000-triangle torus reached `CANCELLED` in 0.453 seconds during the observed solid worker, retained `mesh_prepared`, stopped that worker, published no result and preserved the input hash. Receipt: `D:\CodexScratch\scan2cad-large-live-cancel-f2a29949ca0e\receipt.json`. It did not complete reconstruction of this large synthetic model.

On the same source with CPU forced, OMP and OpenBLAS limited to two threads, the following focused run passed 115 tests with one Starlette/httpx deprecation warning. The three Studio copy/catalog files also passed 44 Node tests via `node --test --test-reporter=dot tests/test_reconstruction_resume_copy.cjs tests/test_studio_copy.cjs tests/test_i18n.cjs`; `node --check web/app/locales/messages.js` passed.

```text
uv run --locked --no-sync pytest -q --no-testmon tests/test_smart_step_validation_worker.py tests/test_smart_step_validation_parity.py tests/test_smart_solid_worker.py tests/test_smart_solid_publish_rollback.py tests/test_smart_worker_interrupt.py tests/test_smart_interrupt_job_api.py tests/test_run_cli_smart_worker.py tests/test_smart_gpu_engine.py tests/test_reconstruction_jobs.py tests/test_reconstruction_job_logging.py tests/test_open_surface_draft.py tests/test_multi_closed_solids.py tests/test_nonmanifold_diagnostics.py tests/test_docs_and_product_polish.py
```

A forced-CPU attempt at the full non-browser suite was stopped after four CUDA-only tests failed because their skip condition checked hardware but ignored `SCAN2CAD_FORCE_CPU`. Those tests were corrected to skip when CPU is forced. On Windows/Python 3.11, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/regression/test_point_triangle_deviation.py` with CPU forced passed 15 CPU cases and skipped the four CUDA-only cases. With the CPU override removed, `uv run --locked --no-sync pytest -q --no-testmon tests/regression/test_point_triangle_deviation.py -k cuda` passed all four CUDA cases. The interrupted full run is not a full-suite pass.

The newer sidecar build from `8b1a3928f1749f08345b65cfb8fca55c7389c64c` did not complete: the 2 GiB attempt exhausted its job limit during dependency analysis while other work was running, and a subsequent 3 GiB attempt was deliberately terminated when host free RAM fell to approximately 1.1 GiB. These attempts do not validate the newer frozen executable. Receipts: `D:\CodexScratch\scan2cad-release-2e18acc\pyinstaller-8b1a392-receipt.json` and `D:\CodexScratch\scan2cad-release-2e18acc\pyinstaller-8b1a392-3g-receipt.json`.

## Candidate `2e5cd7b` follow-up

On Windows x64/Python 3.11, a later experimental sidecar build completed in 852.88 seconds with a 3 GiB job limit. It used the copied project PyInstaller specification with source and freshly compiled DLL paths overridden and the experimental bounded-memory PE header writer described above; it is not an unmodified release build. The 1,875,550,119-byte EXE SHA-256 is `29b19e449550650cd19939a68915ee818bd6708757a57fce75e53f8617e84a15`. Build receipt: `D:\CodexScratch\scan2cad-release-2e18acc\pyinstaller-2e5cd7b-3g-receipt.json`.

The frozen worker created a valid box STEP with one solid and volume 48 mm³; its validator accepted that STEP and rejected a truncated copy. Receipts: `D:\CodexScratch\scan2cad-release-2e18acc\frozen-worker-2e5cd7b-receipt.json` and `D:\CodexScratch\scan2cad-release-2e18acc\frozen-validation-2e5cd7b-receipt.json`. A frozen Fandisk loopback reconstruction completed with a valid STEP roundtrip and candidate requiring review, without request timeouts; 50 health requests had maximum latency 16 ms. A separate frozen pause/resume run stopped the solid worker in 0.547 seconds and completed after resuming from `mesh_prepared`. Receipts: `D:\CodexScratch\scan2cad-frozen-fandisk-final-535dc18b06e7\receipt.json` and `D:\CodexScratch\scan2cad-frozen-pause-final-873281a9fb0d\receipt.json`.

For the synthetic 500,000-point torus, the frozen job exceeded a 3 GiB test process-tree cap with an OpenCASCADE `Standard_OutOfMemory`; the server remained responsive. With a 6 GiB cap, the job completed in 180.265 seconds including startup, with peak process-tree memory 3,936,202,752 bytes, no request timeouts and a valid one-solid STEP roundtrip. The result remains a candidate requiring review. The 166,075,412-byte STEP hash matched its artifact record (`2480298b572ffe4a511a5377758cad57d392f4995c3c7b9b1b657cbfffdec9d9`); a separate process using the same frozen CAD validator reopened it successfully. Receipts: `D:\CodexScratch\scan2cad-frozen-large-final-179f2a28cb74\receipt.json`, `D:\CodexScratch\scan2cad-frozen-large-6g-33ce225061cc\receipt.json`, and `D:\CodexScratch\scan2cad-release-2e18acc\frozen-large-validation-2e5cd7b-receipt.json`. This is not independent CAD software or physical metrology validation.

The complete non-browser suite did not pass: a 6 GiB process-tree cap caused OpenBLAS allocation failure during concurrent MCP startup after 1,493 passes and 35 skips; the same MCP test passed separately without the cap. A second uncapped run was stopped by host-memory monitoring at 22%. A file-sharded run began on the same candidate: shard 1 passed 156 tests; shard 2 stopped after 131 passes when an adaptive workflow remained `RUNNING` beyond the test's 30-second limit. Receipts: `D:\CodexScratch\scan2cad-release-2e18acc\pytest-nonbrowser-2e5cd7b-receipt.json`, `D:\CodexScratch\scan2cad-release-2e18acc\pytest-nonbrowser-2e5cd7b-uncapped-receipt.json`, and `D:\CodexScratch\scan2cad-release-2e18acc\pytest-sharded-2e5cd7b-receipt.json`. The adaptive timeout remains under investigation.

The freshly compiled Rust DLL (`b71c94dcc02636f8e5622575b1ff33aeec59283dd72f1dfb2ca7ff05baddaa97`) was passed as `SCAN2CAD_TEST_PLY_DLL` to five PLY regression files: 41 and 23 tests passed in two runs. These focused results do not replace the complete suite.

## Sharded non-browser verification

On source revision `9787b56eeaa441110a75f38b185e3e8bd6c2b3f1`, Windows x64, Python 3.11.9, Node 22 and `uv` 0.11.30, the `not browser and not distribution` selection was run with `--no-testmon` in 34 sequential, file-preserving pytest processes. OMP and OpenBLAS were limited to two threads, the CPU override was absent, and ten native-test DLL variables pointed at the fresh Rust DLL named above. The first 30 parts passed; part 31 initially failed because one 206,966,373-byte Git LFS scan was only a pointer. Its locally cached object matched the manifest SHA-256 and was checked out for that single path. Parts 31–34 then passed. Across the 34 successful parts: 3,576 selected test cases, five skips due to unavailable symlink creation, and 47 additional subtest results; JUnit reports 3,623 results, zero failures and zero errors. This is a complete **sharded selection**, not a single uninterrupted pytest run or GitHub CI. Receipts: `D:\CodexScratch\scan2cad-release-2e18acc\pytest-sharded-9787b56-all-native-receipt.json` and `D:\CodexScratch\scan2cad-release-2e18acc\pytest-sharded-9787b56-continuation-receipt.json`; exact commands and per-part JUnit paths are in the receipts.

The earlier adaptive workflow timeout occurred twice in grouped runs. Three isolated reruns and a diagnostic rerun of the same file order passed; no worker stack was captured, so the cause remains unknown. The successful sharded run does not explain the earlier timeouts.

After the sharded run, interrupted STEP/STL publication was found to leave backups without an automatic recovery path when the parent died between file renames. A small journal and rename-only recovery were added. On Windows/Python 3.11 with CPU forced, focused worker, pause/cancel and rollback tests passed; the crash suite also terminates a separate process with `os._exit(73)` after the first publication rename and verifies restoration in a new process. No power-loss durability claim follows from this process-crash test. The complete sharded result above predates this source change.

Direct `smart_gpu_reconstruct_scan` MCP calls now fence the entire operation by approved output directory, including across processes; a second writer receives `OUTPUT_BUSY`. On Windows/Python 3.11, with OMP and OpenBLAS limited to two threads, the following focused run passed 125 tests with one Starlette/httpx deprecation warning. The crash-recovery, concurrent-output and checkpoint changes are later than the previously tested frozen binary and the complete sharded selection.

```text
uv run --locked --no-sync pytest -q --no-testmon tests/test_smart_gpu_output_lock.py tests/test_smart_solid_publish_crash_recovery.py tests/test_smart_solid_publish_rollback.py tests/test_smart_solid_worker.py tests/test_smart_worker_interrupt.py tests/test_smart_step_validation_worker.py tests/test_smart_interrupt_job_api.py tests/test_mcp_server.py tests/test_workflow_lifecycle_contract.py
```

After hardening confined directory creation and the shared workflow lock, the following focused Windows/Python 3.11 run passed 138 cases; three POSIX-only race tests were skipped. A separate WSL Ubuntu/Python 3.14 run, `python3 -m pytest -q -rs --noconftest tests/test_path_policy.py tests/test_path_policy_confined_directory.py tests/test_path_policy_windows_cleanup.py tests/test_workflow_attempt_lock_confined.py tests/test_workflow_attempt_lock_cleanup.py`, passed 21 cases and skipped nine Windows-specific cases. This WSL check is not a supported Linux distribution build. POSIX directory descriptors prevent traversal of swapped symlinks at open time but do not prevent an attacker from renaming an already-open directory after the last containment check; the engine's subsequent path-based operations do not eliminate that race.

```text
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workflow_attempt_lock_confined.py tests/test_workflow_attempt_lock_cleanup.py tests/test_path_policy_confined_directory.py tests/test_path_policy_windows_cleanup.py tests/test_smart_gpu_output_lock.py tests/test_path_policy.py tests/test_mcp_server.py tests/test_workflow_lifecycle_contract.py tests/test_smart_solid_publish_crash_recovery.py tests/test_smart_solid_publish_rollback.py
```

On the documentation-only successor `c4b135f`, the following focused Chromium multiscan run passed all five selected cases, with one Starlette/httpx deprecation warning. The command ran locally on Windows x64/Python 3.11.9 with OMP and OpenBLAS limited to two threads; it is not the complete browser suite.

```text
uv run --locked --no-sync pytest -q --no-testmon tests/test_browser_gui.py::test_multiscan_partial_adjustment_refreshes_saved_preview tests/test_browser_gui.py::test_first_multi_scan_upload_waits_for_scale_then_reviews_alignment tests/test_browser_gui.py::test_browser_multiscan_mesh_merge_reimports_and_preserves_inputs tests/test_browser_gui.py::test_browser_multiscan_mesh_import_limit_falls_back_to_reimportable_ply tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload
```

Headset use, physical measurements, and independent metrology acceptance remain outside these software checks.

## Adaptive validation profiling, 2026-12-04

On Windows x64/Python 3.11, a sharded non-browser run at `f17930b` stopped when the adaptive HTTP resume test remained `RUNNING` for 30 seconds. Two isolated repeats passed in 10.74 and 9.25 seconds. A stack captured during one repeat showed active point-to-triangle validation; it does not establish the cause of the original timeout. The earlier failure and its log remain in `D:\CodexScratch\scan2cad-release-2e18acc\pytest-shard-03-f17930b-all-native.log`.

A focused profile of the same test on the `7f3b11e` working tree recorded 35,367,464 paired distances across 2,293 native calls. Its Python sensitivity scan consumed approximately 2.11 seconds beyond the native call time; this is a profiling observation, not a physical measurement. The native adapter now obtains distances and the near-degenerate correction mask together; the reference correction remains in place. The acceleration requires a DLL built from the updated Rust source; older available DLLs continue through the existing correction path. On fixture-derived points and a synthetic triangulation, a same-process, alternating-order paired benchmark measured medians of 0.284 versus 0.112 ms for 1,770 pairs and 2.626 versus 0.734 ms for 16,384 pairs, with numerical parity checked for each sample. Whole-workflow timings were affected by concurrent load and do not establish end-to-end speedup. Profile and benchmark: `D:\CodexScratch\scan2cad-validation-profile-20261204T0\validation-profile.json` and `D:\CodexScratch\scan2cad-validation-profile-after2-20261204T0\paired_benchmark.log`.

On the candidate working tree based on `7f3b11e`, Windows/Python 3.11, the new native DLL passed 39 focused Python tests and 65 Rust tests; the adaptive resume test passed once in 12.30 seconds. The selected Python checks used `tests/test_triangle_distance_rust_sensitivity.py tests/test_closest_surface_precision.py tests/test_validation_surface_distance_precision.py tests/test_reviewed_mesh_reduction.py` with `SCAN2CAD_TEST_RUST_DLL` pointing to the newly built DLL. Rust formatting, focused Ruff, and standard `cargo clippy -- -D warnings` passed. An additional `cargo clippy --all-targets -- -D warnings` did not pass: two existing test-only `chunks_exact_to_as_chunks` warnings occur outside the changed kernel. A complete suite and frozen build for this candidate have not been verified.

The two test-only Clippy warnings were subsequently corrected without changing the production kernel. On the candidate based on `16efddd`, Windows, the following commands passed using the existing `D:\CodexScratch\scan2cad-rust-sensitivity-target-20261204T0` Cargo target; the crate reported 65 passed tests. These checks do not replace the complete application suite.

```text
cargo fmt --manifest-path crates/scan2cad-geometry-core/Cargo.toml -- --check
cargo clippy --offline --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml --all-targets -- -D warnings
cargo test --offline --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml
```

The checked-in Windows runtime DLL was subsequently replaced by the locally built library with SHA-256 `f1958f1f87ff2784a3bb893877409689bee61ab06af02368e8a99068876a4a5f`. On the `e94b6c6` working tree with this DLL staged at its normal package path, the same 39 focused Python tests passed without overriding the loader. Two existing tests were updated to exercise both the combined ABI and the previous fallback explicitly. These checks do not substitute for rebuilding or validating a release package.

## Focused checks on consolidated source

On commit `3b2d1cf27c014d5ec72ce1d1fe8fb07f0be0b9b3`, Windows x64/Python 3.11, with OMP and OpenBLAS limited to one thread, the following local checks passed. The checked-in DLL was loaded from its normal package path. Each run emitted the existing Starlette/httpx deprecation warning.

```text
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_triangle_distance_rust_sensitivity.py tests/test_closest_surface_precision.py tests/test_validation_surface_distance_precision.py tests/test_reviewed_mesh_reduction.py tests/test_guided_gui.py tests/test_mcp_tool_contract.py tests/test_studio_locale_packaging.py
# 42 passed; TypeScript build first used the checkout's compiler and the existing node type definitions from the master checkout.
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_scan_upload_concurrency.py::test_disk_full_during_upload_publication_preserves_previous_scan tests/test_workflow_lifecycle_contract.py
# 22 passed; disk-full errors are simulated.
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_multiscan_workflow.py tests/test_multiscan_registration.py
# 67 passed.
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_cross_symmetry_mcp.py
# 5 passed, including a real stdio MCP exchange.
```

These commands additionally used distinct `--basetemp` directories under `D:\CodexScratch`. They are focused checks, not a complete suite. A full non-browser run on the earlier `adb51e2` revision collected 3,609 selected tests but did not start: the process timed out after 15 minutes without the 10 GiB free-memory safety reserve. Its receipt is `D:\CodexScratch\scan2cad-release-2e18acc\pytest-sharded-adb51e2-all-native-receipt.json`. A complete run on `3b2d1cf` remains outstanding.

## Current goal: requirements and evidence map

| Requirement | Local test or evidence | Remaining gap |
| --- | --- | --- |
| Bounded Windows PCVR build and manifest | [Windows player evidence](QUEST_PCVR_ACCEPTANCE.md) records the actual `6f6879d` build and manifest verification. | That historical build is not a build of the current commit; headset, runtime and physical calibration remain separate checks. |
| Multiscan registration, recovery and cancellation | `tests/test_multiscan_workflow.py` covers partial reconstruction after restart, eight-scan MCP cancellation after restart, changed-revision publication and HTTP cancellation after reopening the store. Those four tests plus `test_mcp_stdio_lifecycle_survives_server_restart` passed on `9d9d486` on Windows/Python 3.11 (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`). | These are local software tests, not independent physical scan measurements or a complete large-scan acceptance run. |
| MCP cross symmetry | `tests/test_cross_symmetry_mcp.py` covers review, calibration changes, HTTP and real MCP stdio; five tests passed on `3b2d1cf`. | This focused result does not establish a complete browser suite or explain every earlier intermittent failure. |
| Full storage and interrupted publication | `test_disk_full_during_upload_publication_preserves_previous_scan` simulates publication failures; `tests/test_smart_solid_publish_crash_recovery.py` exercises process termination and recovery. | Simulated errors and process termination do not prove physical disk exhaustion, power-loss durability or hardware reliability. |
| REST/MCP/CLI lifecycle comparison | `tests/test_workflow_lifecycle_contract.py` covers REST workflow-family boundaries, pause/resume fencing and MCP stdio restart. `test_cli_reconstruct_help_does_not_claim_durable_lifecycle_controls` checks the single-shot reconstruction CLI. `tests/test_workflow_cli.py` covers the separate CLI client and targeted MCP delegation to the API, including project-scoped adaptive resume and cancellation of a paused SMART job. | The workflow CLI and targeted MCP SMART controls inherit REST semantics; MCP requires the API endpoint and session token in its environment. The standalone reconstruction CLI has no durable job controls. Generic REST pause/resume/cancel explicitly reject adaptive workflows, while adaptive resume has its own interface; do not report all workflow families as equivalent. |
| Rust geometry performance and accuracy | `tests/test_triangle_distance_rust_sensitivity.py` and the profiled paired benchmark above exercise near-degenerate parity and the native distance path. | The microbenchmark is not whole-workflow speedup or metrology acceptance. |

The current map names evidence and limitations; it is not a release or acceptance decision. The complete non-browser and browser selections remain unverified on a single current revision.

On the candidate based on `cf0a2f6`, the generic REST resume path was corrected to reject adaptive workflows without changing their state; previously it could set `RUNNING` without starting the adaptive worker. The separate workflow CLI calls the existing authenticated loopback routes, including project-scoped adaptive resume. On Windows/Python 3.11 with OMP and OpenBLAS limited to one thread, the following local checks passed:

```text
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workflow_lifecycle_contract.py tests/test_adaptive_workflow_integration.py
# 37 passed; includes real adaptive integration tests.
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workflow_cli.py tests/test_run_cli_smart_worker.py tests/test_docs_and_product_polish.py::test_readme_documentation_contract_and_links tests/test_docs_and_product_polish.py::test_mcp_documentation_inventory_matches_registered_tools
# 35 passed; the CLI network integration uses a real local API server with a simulated adaptive worker.
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workflow_orchestrator.py tests/test_reconstruction_jobs.py tests/test_smart_interrupt_job_api.py
# 17 passed.
uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workflow_cli.py tests/test_workflow_lifecycle_contract.py tests/test_workflow_orchestrator.py tests/test_run_cli_smart_worker.py tests/test_docs_and_product_polish.py::test_readme_documentation_contract_and_links tests/test_docs_and_product_polish.py::test_mcp_documentation_inventory_matches_registered_tools
# 64 passed after final CLI help updates; Ruff passed for the changed Python sources and tests.
```

Each run used a separate `--basetemp` directory on D: and emitted the existing Starlette/httpx warning. These focused results do not prove the frozen launcher, complete CI selection, physical metrology or headset behavior.

## Integrated master: focused checks

On `c21b3d5aa68abb2b452ca923a523b0c59dd0d04e`, in the `scan2cad-pr5-verification` worktree on Windows x64/Python 3.11, with `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1`, the following commands passed. Each emitted the existing Starlette/httpx deprecation warning. The worktree also contained unrelated untracked or modified viewer files while these backend and build-wrapper checks ran; those files are not included in the tested commit.

```powershell
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-multiscan-c21b3d5 tests/test_multiscan_workflow.py::test_partial_multiscan_adds_bridge_after_restart_and_confirms_original_sources tests/test_multiscan_workflow.py::test_multiscan_confirmation_discards_output_when_revision_changes_mid_build tests/test_multiscan_workflow.py::test_eight_scan_mcp_cancel_survives_server_restart tests/test_multiscan_workflow.py::test_multiscan_cancel_persists_across_store_reopen_over_http
# 4 passed.
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-mcp-symmetry-c21b3d5 tests/test_scan_cleaning_mcp.py::test_symmetry_clarification_and_answer_persist_on_workflow tests/test_scan_cleaning_mcp.py::test_symmetry_clarification_answer_roundtrips_over_mcp_stdio
# 2 passed; the geometry result is simulated, while one test uses a real stdio server.
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-storage-recovery-c21b3d5 tests/test_api_scan_upload_concurrency.py::test_interrupted_upload_does_not_publish_and_retry_works_after_restart tests/test_api_scan_upload_concurrency.py::test_disk_full_during_upload_publication_preserves_previous_scan tests/test_api_scan_upload_concurrency.py::test_restart_recovers_interrupted_upload_publication tests/test_smart_solid_publish_crash_recovery.py::test_solid_publication_process_exit_recovers_in_fresh_process
# 7 passed; disk-full errors are simulated, and the solid publication test exits a real child process.
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-adaptive-c21b3d5 'tests/test_adaptive_workflow_integration.py::test_f067_restart_recovery_and_no_duplicate_candidates[mcp_checkpoint-RESUME_FROM_CHECKPOINT]'
# 1 passed; the interruption and reported available RAM are simulated.
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-pcvr-wrapper-c21b3d5 tests/test_pcvr_build_process.py
# 11 passed; wrapper tests use substitute processes, not the Unity editor.
```

These are focused software checks, not a complete suite, physical disk exhaustion, a headset test or physical measurement. The last actual Windows PCVR build remains the `6f6879d` build documented above. `QuestPcvrBuild.cs` and `scripts/build_pcvr_windows.ps1` changed since then, so that build does not verify the current wrapper or editor code. A new build and manifest verification require a stable candidate, the coordinated Unity slot and sufficient memory.

On `9dbb13cfa0b4cacc41436f90d8ae873957d94727`, Windows x64/Python 3.11.9, with OMP and OpenBLAS limited to one thread, `uv run --locked --no-sync python -m scripts.benchmark_large_scan_http --points 500000 --runs 3` completed after one warm-up. For the synthetic 500,000-point PLY, median upload, concurrent health and preview times were 224.77 ms, 2.38 ms and 791.06 ms respectively; input and preview hashes were stable. The benchmark uses ASGI TestClient and a real preview subprocess, not a network transfer or physical scan. A direct `python scripts/benchmark_large_scan_http.py` invocation failed to import `scripts.benchmark_performance` in this environment; the development guide now uses the module entry point.

On integrated `1da099607c11d89fc8096c35906feb4980ed7b5a`, Windows x64/Python 3.11 with OMP and OpenBLAS limited to one thread, the following focused checks passed with one Starlette/httpx warning:

```powershell
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-intake-1da0996 tests/test_api_scan_upload_concurrency.py tests/test_api_upload_process_recovery.py
# 9 passed.
```

They cover concurrent 500,000-point synthetic uploads, simulated client disconnection and disk-full errors, and termination and restart of a real localhost server during upload. They verify recovery and the retried upload's hash; they do not simulate power loss or physical disk exhaustion. On the preceding `9dbb13c`, `tests/test_multiscan_sampling_limit.py` passed eight tests, including repeatable balanced sampling of seven synthetic 70,000-point scans, and `tests/test_cross_symmetry_mcp.py` passed five tests including real stdio and HTTP. These results do not replace a complete suite or real-scan measurement.

On `2c18b80f6cee74533edfa47f88ee4170193a8d08`, Windows x64/Python 3.11 with OMP and OpenBLAS limited to one thread, the following focused check passed with one Starlette/httpx warning:

```powershell
uv run --locked --no-sync pytest -q -rs --no-testmon --basetemp D:\CodexScratch\scan2cad-mcp-pause-resume-2c18b80 tests/test_workflow_cli.py::test_mcp_stdio_smart_pause_resume_reuses_checkpoint
# 1 passed.
```

The test uses real MCP stdio, Uvicorn, the API scheduler and checkpoint storage to pause, resume from `scan_loaded`, and pause again without publishing a candidate. Its reconstruction engine is a deterministic stub; this does not verify cancellation or resume of an actual OCP worker. The test was subsequently cherry-picked to master as `3bc2ea3c392d8bf16f6b1a76156e1cd632a7b1a6` and passed there as well.
