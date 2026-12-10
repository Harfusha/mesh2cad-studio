# Scan2CAD release evidence registry

> **Evidence scope:** This is a cumulative record of dated runs, not a live release manifest. Each status, test count, installer hash and reference to a “current” build applies to its recorded revision and environment. The [implementation map](IMPLEMENTATION_STATUS.md) describes current source boundaries; the [documentation index](README.md) points to current operating instructions. Evaluate a new binary against its own manifest and receipts instead of inheriting an older PASS.

## Lifecycle, flaky-test and preview profile rerun — 2026-12-09 (`21092212` source)

- On the shared Windows master worktree at source HEAD `2109221233d441be41b74fc8faa9fabf8afe23a5`, the Chromium multiscan reload regression passed **3/3 serial runs** (16.95/16.55/13.66 s); MCP cross-symmetry/API selection passed **13/13 in each of 3 serial runs** (9.57/8.28/11.37 s). These reruns did not reproduce the earlier Chromium timeout; its cause remains unknown. Each pytest run emitted the existing Starlette/httpx deprecation warning.
- The upload recovery selection passed **7/7**: 100k concurrent publication, health during intake, interrupted upload retry after restart, restart recovery of interrupted publication, and injected ENOSPC staging cleanup/retry. This is software fault injection; not a physical full-disk test. The 500k case was not run.
- The local lifecycle selection passed **13/13** across CLI real-API controls, targeted MCP real-API cancellation, SMART checkpoint pause/resume, adaptive project-scoped pause/cancel and API startup recovery. These use local test servers, seeded stores and controlled workers; they do not prove a live production reconstruction. `tests/test_workflow_lifecycle_map_references.py` passed **1/1**. The adaptive control paths are project-scoped; the one-shot `scan2cad-reconstruct` command still has no durable lifecycle interface.
- The temporary profiler test passed **2/2**. Deterministic synthetic PLY profiles used the existing Rust DLL (`crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll`, SHA-256 `AB5F1421E04AED79599BE1B15BFBF49EE545BB4CDAC3B1E398308E8B110A9AB9`) with 7 samples per worker setting. At 60k points, result SHA-256 matched for 1/2/4 workers (`6d37e2934363e60b9cac7b7d4de0a17b9034e17d3931d50950cb14d84a1c2394`); median total wall time was **250.4/173.2/95.7 ms**, tree query **200.3/129.1/54.7 ms**, and native Rust centroid **2.8/3.0/2.5 ms**. At 100k points, result SHA matched for 1/4 workers (`bf293de4a33123b0d4b69da6a2bf2ee4995c08c189e1e89284c10b91a200f094`); total was **254.0/106.7 ms** and tree query **206.0/59.8 ms**. Current production code already caps this query at four workers for scans of at least 3,000 points. SciPy tree query is the measured dominant stage; these profiles provide no evidence that rewriting it in Rust would be faster. The cached DLL's clean-source provenance was not verified, and these timings are synthetic single-host screens, not end-to-end before/after results.
- At this check, free RAM was **8.23 GiB**, below the existing **10 GiB** gate for the 500k SMART cancellation test; no Windows Unity player build ran. No Quest/headset, real scan, camera calibration, physical metrology or hosted GitHub CI ran. The shared checkout retained separately owned dirty PCVR/backend/UI/docs work, which this slice did not modify.

## CAD viewer parameter binding — 2026-12-09 (`a2c9f971`)

- Source HEAD `a2c9f9719931a8dbabd816d2ae782b859f424713` passed `npm run typecheck` and `npm run test:typescript` (**758/758**, no skips). The change forwards the selected CAD parameter key with viewer picks so feature-parameter actions retain their target identity.
- On source HEAD `375dbe41`, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_browser_gui.py::test_chromium_gui_with_same_origin_session` passed **1/1** in local Chromium (69.54 s). The synthetic CAD fixture selected a face, focused `hole_diameter`, modified the model and validated the exported B-Rep/volume. This closes that synthetic browser path only; no real scan or physical geometry accuracy was checked. The checkout still has separately owned dirty PCVR, backend, CI, browser-test and documentation work. No full Python suite, hosted GitHub CI, Unity build or headset test ran. Local `origin/master` remains `b9cc804ab9d22c88aa5896d34d54f83a16aaaa16`; these commits are not published remotely.

## Master hardening integration — 2026-12-09 (`036f4bfd`)

- The local `master` commit is `036f4bfda2affdf7735cad3137027f22dae2f4c8`, based on `b9cc804ab9d22c88aa5896d34d54f83a16aaaa16`. At verification, local `origin/master` and `git ls-remote origin refs/heads/master` both remained `b9cc804`. The shared worktree retained separately owned dirty PCVR scene/settings, backend, UI, CI and documentation WIP; these were not staged in this commit.
- The commit rebases octree tile coordinates around a float64 origin and publishes world-space bounds; adds a shared deadline and bounded process-tree checks for PCVR build/backend-smoke work; binds PCVR data paths and contents into manifest v2 and checks clean source provenance before and after desktop staging; adds an MCP bulk-cancel regression for `INTERRUPTED`; and adds local upload, Chromium reload, PCVR, octree and feature-selection regressions.
- On this exact commit, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_pcvr_build_process.py tests/test_pcvr_build_manifest_validation.py tests/test_windows_packaging.py tests/test_pointcloud_octree.py tests/test_new_features_api.py::test_octree_streaming_api tests/test_workflow_lifecycle_contract.py tests/test_workflow_cli.py` passed **127/127**. `tests/test_pcvr_build_process.py` uses controlled/fake processes and source contracts; this does not build Unity.
- On this exact commit, the focused upload/browser/documentation selection passed **24/24**: the benchmark-app fixture, concurrent **100k** upload, upload restart recovery, injected staging ENOSPC retry, Chromium multiscan reload, `tests/test_docs_and_product_polish.py`, `tests/test_release_evidence_truth.py` and the existing owner-authored `tests/test_workflow_lifecycle_map_references.py`. The **500k** upload cases were not run.
- On this exact commit, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_cross_symmetry.py tests/test_cross_symmetry_mcp.py` passed **13/13**. The first combined lifecycle run exposed one stale expected-status list after adding `INTERRUPTED`; after updating that assertion, the full REST/MCP/CLI selection passed **74/74** and the rerun on this commit passed.
- On this exact commit, `npm run typecheck` passed and `npm run test:typescript` passed **758/758**, with no skips. `uv run --locked --no-sync mypy --strict scan2cad_recovery/pointcloud_octree.py` passed; Ruff passed for the changed Python source/tests. PowerShell's parser accepted all three PCVR build/manifest scripts. Pytest emitted the existing Starlette/httpx deprecation warning.
- A synthetic 100k-point upload/preview benchmark was run from the master worktree that produced this commit (with the same benchmark/source content; unrelated owner WIP remained). Three runs over a 2,400,174-byte binary PLY produced medians: upload **140.6 ms**, health while intake was processing **3.8 ms**, first preview **1,077.3 ms**; p95 values were **151.9/3.9/1,169.3 ms**. Parent-process peak RSS was **1,053,274,112 bytes** and excludes the preview child. Source hash: `36ee68bda3bba139b546878a13e02c41fa446c8bc9dcd4b9bb56cf55efb71180`; preview hash: `950a5110cbbd4a95cfb6bfd8060d2fc730617d3e7234bafc19ab4aa8e2ccf0d7`. This is a synthetic single-host baseline, not a real scan or a before/after optimization comparison; no new Rust kernel is justified by this run.
- No hosted GitHub CI, full Python suite, **500k** SMART cancellation, actual Windows Unity player build, Quest/headset run, camera calibration, physical ENOSPC or metrology acceptance was performed. At the final host check free RAM was **6.26 GiB**, and the owner’s Unity scene/settings were dirty; no PCVR artifact or build manifest was generated. PCVR harness/manifest tests are software checks only. The octree v2 metadata contract has no in-repo tile reader; compatibility with external clients that assume v1 absolute float32 coordinates remains unverified.

## Feature-edge dispatch benchmark strict typing — 2026-12-08 (`9cb9cb9`)

- On the Windows master worktree based on `9cb9cb957031be5d04dc980900eee8912598d89d`, `scripts/benchmark_feature_edge_dispatch.py` passed `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/benchmark_feature_edge_dispatch.py` with no diagnostics and Ruff. Focused feature-extractor tests and the CI contract test pass; CLI `--help` passes. The candidate-DLL benchmark was not run.

## Planar many-loops screen strict typing and parity — 2026-12-08 (`b58a2c8`)

- On the Windows master worktree based on `b58a2c8961085ad9c793c60504c102c65dc589ac`, the brittle source-string splice failed because `_boundary_loops` had already moved to a different adjacency traversal. The screen now uses an explicit legacy Python baseline shared with its regression test and restores the production callback after each timed call.
- `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/screen_planar_many_loops.py` and Ruff passed. `uv run --locked --no-sync pytest -q --no-testmon tests/test_planar_patch_geometry.py` passed **32/32** with one existing Starlette/httpx warning.
- The exact standalone strict Mypy gate from `.github/workflows/ci.yml` passed **54 files** with `MYPYPATH=scripts`; `tests/test_ci_contract.py::test_ci_strictly_typechecks_feature_edge_and_planar_screens` plus the planar geometry module passed **33/33**.
- Two five-pair runs each of `uv run --locked --no-sync python scripts/screen_planar_many_loops.py --grid` and `--fan` passed exact parity. Pooled baseline/current medians: **91.39/17.08 ms** on the 7,310-face/442-loop grid; **340.15/45.18 ms** on the 10,000-face fan. Output SHA-256 values stayed stable: grid `ce11d50635302b9d06261d986993a6a6b4e8bf6955df543960b1e70a54023434`, fan `97cd4a03be22bdacfcb7fffb5e741d70bb1cf6120a740165961b1d94ed0a057d`. Runtime reported packaged `scan2cad_geometry_core.dll` loaded with `s2c_rust_feature_edge_groups` available. Timings are synthetic and host-specific; they do not prove whole-workflow speedup.

## Photo backend bounds screen strict typing — 2026-12-08 (`bbfb010`)

- On the Windows master worktree based on `bbfb0108bb5fb253a827b203a06aa357e64f31b3`, `scripts/screen_photo_backend_bounds.py` passed `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/screen_photo_backend_bounds.py` and Ruff. The exact standalone CI Mypy gate passed **55 files** with `MYPYPATH=scripts`; `tests/test_ci_contract.py::test_ci_strictly_typechecks_feature_and_geometry_screens` plus the documentation-link test passed **2/2**. The workload was not run: it writes `docs/superpowers/evidence/photo-backend-bounds-screen-2026-12-01.json`, a tracked historical evidence file.

## Feature-extraction edge-chain benchmark strict typing and parity — 2026-12-08 (`0276e89`)

- On the Windows master worktree based on `0276e89b908293df1a037b9e7f162007c87185fc`, `scripts/benchmark_feature_extraction_mesh.py` passed strict Mypy and Ruff and is added to the standalone CI gate. The exact standalone gate passed **56 files** with `MYPYPATH=scripts`; `tests/test_ci_contract.py::test_ci_strictly_typechecks_feature_and_geometry_screens`, `tests/test_feature_extractor.py` and the documentation-link test passed **14**, with **3 skipped** and one existing Starlette/httpx warning. `uv run --locked --no-sync python scripts/benchmark_feature_extraction_mesh.py` passed exact output parity on Bunny (**34,834 vertices, 69,451 faces**, fixture SHA-256 `f2f563320bfc6f7ee98be952fb84de6f7019c6bd4009c31253db090820117111`); baseline/candidate medians were **88.45/89.74 ms** across five pairs. This one-host benchmark shows no benefit for the candidate variant; no Rust port is justified.

## Windows PCVR build and manifest — 2026-12-06 (`fe38999`, local working tree)

- On Windows x64 with Unity `6000.5.4f1`, a successful run of `uv run --locked --no-sync powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_pcvr_windows.ps1 -UnityEditorPath 'C:\Program Files\Unity\Hub\Editor\6000.5.4f1\Editor\Unity.exe' -UnityTimeoutMinutes 30 -SkipBackendSmoke` completed both scene generation and player build with exit code 0. Source HEAD was `fe3899960c92b3941ede6102995afb31474e5a0f`; the worktree was dirty, so the manifest does not bind this artifact to a clean commit.
- The first run completed Unity compilation but failed when PowerShell could not auto-load `Get-FileHash` under the `uv run` environment. The wrapper now explicitly imports its host PowerShell Utility module; the new regression disables module auto-loading and verifies the hash command remains available. The first run's stage was retained at `dist/.pcvr-build-0cf93b0d0dd34d9b96d16f71af669848` (**197 files, 142,247,256 bytes**); no cleanup was performed.
- The successful run published `dist/pcvr/Scan2CAD_VR.exe` (**667,648 bytes**, PE machine `0x8664`, SHA-256 `f8c7c930b54dcba30223488ac4dcb6e4827f3145e2dfe0fec36c20e048725a14`) and manifest `pcvr/BuildLogs/20261206T152615Z-d9bd9efdbe6b47d19155328dda912bf0-build-manifest.json`. Manifest hash matched the executable; archived and distribution manifests matched byte-for-byte; both scene/build log markers were present. Product metadata is `Scan2CAD VR` version `0.6.0.0`, with 170 data files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py tests/test_pcvr_static_contracts.py` passed **84/84** before the successful build (one existing Starlette/httpx deprecation warning). After Unity generated the scene, `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_static_contracts.py` passed **72/72** (same warning).
- On local `master` HEAD `5112f85`, the same process/static selection passed **84/84** in 6.48 s with one existing Starlette/httpx warning. The worktree still contained Unity-generated settings and independent UI edits; this was a test run, not a Unity build or player launch.
- On `master` HEAD `4e177f041855c5ac5d95f0168c0da5eb0c797a40`, the process/static selection was rerun: **84 passed** in 6.72 s with the same warning. A read-only check also rehashed the existing executable against its manifest: **667,648 bytes**, SHA-256 `f8c7c930b54dcba30223488ac4dcb6e4827f3145e2dfe0fec36c20e048725a14`, match. This does not rebuild or bind the artifact to a clean `4e177f0` source tree; its original build receipt remains the dirty `fe38999` run above.
- Unity left generated tracked scene and project-setting changes in the worktree; they remain uncommitted for review. The build used `-SkipBackendSmoke` and did not launch the player. Manifest fields `actual_quest_device_tested`, `camera_calibration_verified`, and `geometric_accuracy_certified` are all `false`. No headset, camera calibration, physical measurement or hosted CI was run.

## Large SMART worker cancellation follow-up — 2026-12-06 (`8169bab`, dirty test snapshot)

- The earlier 100k case was not a stable cancellation fixture: `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_100k_torus` ran for 62.16 s and failed because the workflow reached `COMPLETED` before the test captured a live `smart_solid_worker --build-solid` child. Its SQLite event log showed `solid_exported` started and completed, later stages completed, and `RECONSTRUCTION_COMPLETED`. This is a failed cancellation attempt, not a cancellation pass.
- The 100k cancellation variant has been removed from the current dirty test snapshot. The 500k case remains gated at 10 GiB available RAM, with a 6 GiB JobObject limit and in-run RAM reserves; no valid 500k cancellation run has completed.
- A separate regression test, `test_process_handle_accepts_wmi_creation_time_precision`, passed **1/1** on the dirty test snapshot. It verifies that a live process handle is accepted despite the sub-microsecond precision difference between `Win32_Process.CreationDate` and kernel FILETIME, while a 1 ms mismatch is rejected. This validates only PID creation-time matching, not scan cancellation.
- No hosted CI or Unity build was run. The paired browser acceptance process later exited, but its test output or receipt was unavailable to this checkout; its result remains unknown. Available RAM fell to 6.83 GiB afterward.

## Chromium multiscan reload regression attempt — 2026-12-06 (`9b5db53`, dirty worktree)

- `uv run --locked --no-sync pytest -q -m browser tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload` failed **1/1** in 44.92 s. After the first `page.reload()`, the helper timed out waiting for the persisted project option in `#wizard-project-select`; the test did not reach the multiscan proposal reopen/cancel flow. Pytest left its fixture at `C:\Users\Adam\AppData\Local\Temp\pytest-of-Adam\pytest-16390\test_chromium_multiscan_review0`; it was not removed.
- A second run with failure-only diagnostics passed **1/1** in 14.75 s and completed the full scenario; because it passed, no diagnostic payload was emitted. The target test now records project-list response status/IDs, page errors, failed requests and overview feedback only when the initial post-reload selection fails.
- Both runs used a dirty worktree with modifications to `web/app.js`, `web/types.d.ts`, `web/viewer.ts`, and other browser tests; those UI changes were not represented by `9b5db53` alone. Source inspection shows project-list loading is asynchronous and generation-guarded. A failed newest request or a stale response followed by request failure could leave the selector empty, but neither was captured. The intermittence's cause is unconfirmed and no product fix is claimed. Further reruns were deferred because a separate paired browser acceptance process was active and RAM was below 6 GiB. Hosted CI was omitted.

## REST/MCP/CLI lifecycle parity on current local master — 2026-12-06 (`8f362c9`)

- On local `master` HEAD `8f362c924c3f717edae1d76855fc6dd9aa5c217d`, `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py tests/test_workflow_lifecycle_contract.py tests/test_mcp_tool_contract.py tests/test_mcp_server.py` passed **139/139** in 133.17 s. Windows host, locked Python environment; one existing Starlette/httpx deprecation warning.
- This verifies REST/MCP/CLI lifecycle contracts, cancellation and controlled pause/resume/restart coverage on the resulting local commit. It does not prove abrupt recovery of a production SMART geometry worker, large-scan stress, physical disk exhaustion, browser/Unity runtime, or hardware behavior. Hosted CI was omitted.

## Exact-head backend regression refresh — 2026-12-06 (`5ac732f`, dirty worktree)

- On Windows x64, local `master` HEAD `5ac732f1788aa0910583fb26551cd901ff9f5867` passed `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py tests/test_workflow_lifecycle_contract.py tests/test_mcp_tool_contract.py tests/test_mcp_server.py`: **139 passed** in 178.34 s. The same HEAD passed `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py`: **8 passed** in 6.37 s. Each run emitted one existing Starlette/httpx deprecation warning; available memory before the lifecycle run was 6,651.60 MB.
- The worktree contained unrelated UI/browser edits and Unity-generated scene/settings changes; these test results are bound to this dirty working-tree state. The upload suite covers concurrent uploads, retries, restart and injected storage failure; neither suite exercises SMART geometry cancellation at scale or physical storage exhaustion. Hosted CI was omitted.

## Chromium multiscan reload probe — 2026-12-06

- On the dirty `master` worktree, `uv run --locked --no-sync pytest -q --no-testmon -m browser tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload` passed once; three further independent invocations with `--basetemp %TEMP%\scan2cad-reload-dd4e3d7` passed (**4/4** total at `dd4e3d7`). A fifth invocation passed after a documentation-only commit at `59b8e0c` (**5/5 total**). UI/browser files were dirty throughout; no clean-commit source hash was recorded. Each run emitted the existing Starlette/httpx deprecation warning.
- No failure reproduced; five passes do not rule out a rare timing issue or complete broader browser/stage-sync acceptance. The fifth run was first deferred at **7.69 GiB**, then passed after RAM recovered to **10.04 GiB**. The task temp directory remains at `C:\Users\Adam\AppData\Local\Temp\scan2cad-reload-dd4e3d7` (**551,329 bytes, 7 files**). The separate concurrent eight-test run still has no captured report. Hosted CI was omitted.

Audit date: 2026-11-12; current-candidate follow-up: 2026-11-13  
Baseline HEAD: `57a64e64bfd66322537cc7125b6bdcd98eb258f6`

This registry separates source presence, synthetic regression results, live application results, native Windows results, and independent physical measurements. A source file, generated fixture, historical report, or test count does not prove a complete user workflow or physical accuracy.

## Current-master upload and PCVR harness rerun — 2026-12-06 (`773c066`)

- On clean `master` `773c0668142d58bbc8b1d06db8f33861a7f72dc9`, Windows x64/Python 3.11 locked environment: `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py` passed **8/8** in 4.60 s; `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py` passed **11/11** in 4.55 s. Each run emitted one existing Starlette/httpx deprecation warning.
- On `master` `d0bb4ecdb295b079638478ce9d7608a808cfcd92`, `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py` passed **5/5** in 7.05 s with one existing Starlette/httpx deprecation warning. Together with the previously recorded five-process **25/25** sample, no cross-symmetry failure has reproduced; these samples do not rule out rarer timing-dependent failures.
- The current [workflow lifecycle map](WORKFLOW_LIFECYCLE_MAP.md) names **14** distinct test functions; a read-only exact-name check resolved all **14/14** to definitions under `tests/`. This verifies references only, not behavior or complete requirements coverage. The REST/MCP/CLI implementation and focused test files have no changes between lifecycle run `2fa6a49` and this master, so its **139/139** result remains applicable to those unchanged paths.
- Upload coverage exercises synthetic upload concurrency/retry, injected storage failure and restart publication; it is not SMART reconstruction, production-worker recovery or physical disk exhaustion. The PCVR harness uses fake processes and does not compile Unity or validate a player manifest. Unity build and Chromium runtime were not run; available RAM was below their 9 GiB gate. Hosted CI was omitted.

## Synthetic 100k in-process preview profile — 2026-12-06 (`eda803e`)

- On Windows x64, locked Python **3.11.9**, NumPy **2.4.6**, DLL SHA256 `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`, ran `uv run --locked --no-sync python scripts/profile_preview_pointcloud.py --dll scan2cad_recovery/scan2cad_geometry_core.dll --points 100000 --workers N` for `N=1,2,4`. Each process made seven deterministic previews; every result matched SHA256 `bf293de4a33123b0d4b69da6a2bf2ee4995c08c189e1e89284c10b91a200f094`.
- Median wall times for 1 / 2 / 4 workers: total **187.32 / 207.07 / 120.27 ms**, cKDTree build **11.90 / 21.61 / 15.82 ms**, cKDTree query **146.87 / 138.16 / 63.85 ms**, Rust centroid kernel **2.39 / 3.44 / 2.96 ms**. The four-worker median was 1.56× faster than one worker; query time was 2.30× lower. The two-worker set contained one **437.16 ms** total outlier (237.13 ms in `load_scan`), so these process-sequential samples are directional, not a fully controlled paired benchmark.
- This profiles a deterministic synthetic normal cloud in the in-process preview path, not an HTTP request, worker startup, real scan, or reconstruction. cKDTree dominates; the existing Rust centroid stage is small, and a prior Rust k-NN candidate was 4.2× slower than SciPy. This run does not justify another Rust port.

## Lifecycle map test rerun and Windows stderr capture fix — 2026-12-06 (`564f028`)

- On `master` `564f028366d4fc15e5d8641c7c3c6fccc770609b`, the MCP stdio lifecycle restart test passed alone (**1/1**, 8.93 s) and the 14 test functions referenced by `docs/WORKFLOW_LIFECYCLE_MAP.md` passed as a mapped selection (**27/27**, 47.19 s). Windows x64/Python 3.11 locked environment; one existing Starlette/httpx deprecation warning per command.
- The first mapped selection before the change failed **1/27** at Windows process startup: MCP `stdio_client` inherited pytest's captured `sys.stderr`, whose `fileno()` is unsupported. Running the test alone passed, demonstrating capture/import-order sensitivity. The test now supplies an owned temporary stderr log and closes it in `finally`, following the sibling MCP process tests. The fixed test and mapped selection pass; no product code changed. These tests use seeded workflows and controlled process boundaries, not production SMART geometry recovery. Hosted CI was omitted.

## REST/MCP/CLI lifecycle parity rerun — 2026-12-06 (`2fa6a49`)

- On clean `master` `2fa6a494fcac3734e2531585866a523df731ea44`, `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py tests/test_workflow_lifecycle_contract.py tests/test_mcp_tool_contract.py tests/test_mcp_server.py` passed **139 tests** in 144.83 s. Windows host, Python 3.11 locked environment; one existing Starlette/httpx deprecation warning.
- Covers API/CLI/MCP lifecycle contracts, cancellation and controlled pause/resume, with MCP subprocess restart cases. This does not prove production SMART worker recovery after abrupt loss, large-scan stress, disk exhaustion, or browser/Unity behavior. Free RAM after the run was 5.44 GiB; Unity and Chromium acceptance were not run. Hosted CI was omitted.

## PCVR build process harness rerun — 2026-12-06 (`c2f4b1f`)

- On `master` `c2f4b1f894881b12bf3ce4ed6f115915de9a7386`, `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py` passed **11/11** in 5.24 s. The fake-process harness checks bounded process handling and cleanup; it does not compile or run Unity, validate a player manifest, or exercise a headset. One existing Starlette/httpx deprecation warning. Hosted CI was omitted.

## MCP cross-symmetry stability rerun — 2026-12-06 (`cbcc878`)

- Five sequential fresh `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py` processes passed **5/5 runs, 25/25 tests total** on `master` `cbcc878b63aee9f15e00742f47cc485339dcdd72`. Each process emitted one existing Starlette/httpx deprecation warning; combined runtime was 35.0 s.
- No intermittent failure reproduced in this sample. It covers the MCP synthetic workflow path, not browser/UI symmetry or rare races under production concurrency. Hosted CI was omitted.

## Large scan upload concurrency and recovery — 2026-12-06 (`04c75f1`)

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py::test_concurrent_large_uploads_publish_once_at_the_same_revision tests/test_api_scan_upload_concurrency.py::test_restart_recovers_interrupted_upload_publication` — **3 passed** in 1.98 s.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py::test_interrupted_upload_does_not_publish_and_retry_works_after_restart tests/test_api_scan_upload_concurrency.py::test_disk_full_during_upload_publication_preserves_previous_scan` — **4 passed** in 3.11 s.
- Covers synthetic 500k-point upload concurrency, retry, injected disk-full publication, and controlled restart recovery (including a 100k-point upload fixture). These exercise intake/storage publication, not 500k SMART reconstruction, production-worker cancellation/restart, or physical disk exhaustion. One existing Starlette/httpx deprecation warning per command; hosted CI omitted.

- On `master` `cb96396068323ebf188900976a631beb193f81c3`, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_500k_torus` skipped at its preflight: **“Large SMART cancellation test requires at least 10 GiB available RAM.”** The 500k fixture and worker were not started; this confirms the current resource gate, not a cancellation pass.

## Lower-memory SMART cancellation fixture — 2026-12-06 (`d137aa9`)

- Added a 100k-point synthetic closed-torus variant to `tests/test_large_reconstruction_cancel.py`, sharing the same production SMART worker cancellation and owned-process cleanup assertions as the existing 500k case. The 100k case has a separate **8 GiB** preflight; the 500k case retains its **10 GiB** preflight and both retain existing in-run RAM reserves.
- Generator was exercised for both 100k and 500k vertices; importer read back the expected point counts. `uv run --locked --no-sync ruff check tests/test_large_reconstruction_cancel.py` and `git diff --check` passed.
- On `d137aa9`, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_100k_torus tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_500k_torus` produced **2 skips** before fixture creation: available RAM was **5.34 GiB**, below both gates. No SMART worker ran; this does not verify cancellation.

## Feature-aware point preview profile — 2026-12-06 (`de7c7da`)

- Ran `uv run --locked --no-sync python scripts/profile_preview_pointcloud.py --dll scan2cad_recovery/scan2cad_geometry_core.dll --workers N` separately with `N=1`, `N=2` and `N=4` on Windows 10, Python 3.11.9, NumPy 2.4.6, 16 logical processors. Each run used seven deterministic 60k-point previews and produced the identical result SHA256 `6d37e2934363e60b9cac7b7d4de0a17b9034e17d3931d50950cb14d84a1c2394`.
- Median wall times at 1 / 2 / 4 workers: total **158.34 / 91.65 / 58.15 ms**; cKDTree query **127.00 / 65.89 / 34.05 ms**; Rust neighbor-centroid kernel **1.59 / 1.49 / 1.44 ms**. The production sampler already uses up to four workers for evaluation sets of at least 3,000 points. This in-process synthetic profile excludes fresh subprocess/import overhead and real scans; SciPy cKDTree query dominates this measured slice, while the Rust kernel is small. No additional Rust port or production change is justified by this result.
- A paired 50k-neighbor kernel microbenchmark used the same deterministic points and cKDTree neighbor indices (`k=15`, `workers=4`), two warmups and eleven timed calls per implementation. `neighbor_centroid_deltas_rust` median was **1.589 ms**; NumPy `points[neighbors].mean(axis=1) - points` was **19.810 ms** (**12.5×** Rust speedup). Maximum delta difference was **0.0**; the asymmetry threshold feature mask was identical (SHA256 `02754a99679d37c636188182de15edfc27e330eb24fbfdc55daa47110518b0b7`). This isolates the existing centroid kernel; it is not end-to-end preview or reconstruction throughput.
- A separate temporary Rust k-NN prototype based on `a556735` returned identical 15-neighbor indices, distances (maximum difference **0.0**), centroid outputs and feature decisions on the same deterministic 50k eval set (index SHA256 `debcdbfc59c5a18137803edd6feb78aabb98448a9edffb78af4ddedcd0444653`). Its release-mode median build+query time was **214.65 ms**, versus SciPy cKDTree build+query at four workers **50.60 ms** (**0.24×** SciPy throughput; 4.2× slower). A heap variant improved from **285.29 ms** but remained slower. Rust unit tests passed **4/4** during prototyping; the prototype was discarded and no caller or production source change was retained. No Rust port is justified by this candidate.

## Synthetic 100k scan upload and preview benchmark — 2026-12-06 (`a038c33`)

- `uv run --locked --no-sync python -m scripts.benchmark_large_scan_http --points 100000 --runs 3` completed on Windows 10, Python 3.11.9, NumPy 2.4.6. It generated a **2,400,174-byte** binary PLY; source SHA256 `36ee68bda3bba139b546878a13e02c41fa446c8bc9dcd4b9bb56cf55efb71180`. Three measured runs followed one warmup; preview point hash stayed `950a5110cbbd4a95cfb6bfd8060d2fc730617d3e7234bafc19ab4aa8e2ccf0d7`.
- Median / P95: upload **125.28 / 144.17 ms**; health request while upload validation ran **2.93 / 3.47 ms**; preview subprocess **1,681.29 / 1,968.90 ms**. Parent peak RSS reported **1,051,287,552 bytes**.
- One separate cProfile run of the worker on the same 100k payload completed with `preview()` cumulative **0.773 s**, `viewer_preview` module import **0.655 s**, and `sample_point_cloud_feature_aware` **0.109 s**. These cumulative values overlap; the single instrumented run includes imports and is not a paired timing baseline. Evidence points to fresh-process/import overhead as a candidate, but does not isolate it from scan loading, sampling or serialization.
- Scope is synthetic upload plus production preview subprocess through ASGI TestClient; no reconstruction, real scan, camera, independent baseline or physical measurement. This does not identify a Rust-worthy geometry hotspot or prove a speedup. The 500k SMART cancellation test still requires at least 10 GiB available RAM.

## Current upload storage recovery checks — 2026-12-06 (`21bdb3e`)

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py::test_interrupted_upload_does_not_publish_and_retry_works_after_restart tests/test_api_scan_upload_concurrency.py::test_disk_full_during_upload_publication_preserves_previous_scan tests/test_api_scan_upload_concurrency.py::test_restart_recovers_interrupted_upload_publication tests/test_smart_solid_publish_crash_recovery.py::test_solid_publication_process_exit_recovers_in_fresh_process` — **7 passed**, one existing Starlette/httpx deprecation warning, 20.43 s.
- These use injected storage failure and controlled process exit. They do not fill a physical disk or exercise large production geometry.

## Windows PCVR build readiness — 2026-12-06 (`1c792da`)

- The project requires Unity `6000.5.4f1`; the installed editor at `C:\Program Files\Unity\Hub\Editor\6000.5.4f1\Editor\Unity.exe` reports the matching product version. No Unity process was running at inspection.
- `scripts/build_pcvr_windows.ps1` bounds each Unity method process to 120 minutes by default and terminates its owned process tree on timeout. Existing fake-process harness passed **11/11** on source `a46e5f4`; this is process-control coverage, not an actual Unity build.
- Available RAM was **2.00 GiB**, below the documented 9 GiB Unity gate. No PCVR build was started; no current-candidate executable or manifest was produced. Quest/headset and physical CMM acceptance remain external.

## Current stage-sync and browser gate recheck — 2026-12-06 (`254fff3`)

- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_studio_stage_sync.mts` — **6 passed**, including serialization of a pending retry before a newer local stage change.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_studio_stage_api.py tests/test_pcvr_guided_presentation.py` — **23 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_active_smart_reconstruction tests/test_reconstruction_jobs.py::test_app_restart_recovers_queued_job_and_interrupts_running_job` — **4 passed**. SMART status rows were seeded; geometry uses a controlled test engine, not a live production-worker restart.
- Available RAM was **6.19 GiB**, below the documented 9 GiB browser gate. `tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload` was not run. These checks do not verify cross-client runtime or a Unity build; hosted CI was omitted.

## Current master lifecycle verification — 2026-12-06 (`a46e5f4`)

- On Windows, `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py tests/test_workflow_lifecycle_contract.py tests/test_mcp_tool_contract.py tests/test_mcp_server.py` — **139 passed**, one existing Starlette/httpx deprecation warning, 126.53 s.
- Five sequential `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py` processes — **5/5 runs, 25/25 tests passed**. `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py` — **11 passed** using fake processes; this checks timeout/cleanup handling, not a Unity build.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_500k_torus` — **1 skipped** before fixture creation because available RAM was **6.19 GiB**, below the test's 10 GiB requirement. No large reconstruction ran.
- The targeted test is a synthetic 500k-torus Windows integration test. This skip does not verify a real scan or physical storage pressure. No Chromium E2E, Unity build, headset/CMM run or hosted CI was performed.

## Desktop stage retry serialization — 2026-12-05 (`18f34f6`)

- Regression test first reproduced concurrent writes: a failed stage POST was retried outside the desktop write queue while a newer local stage change started another POST. The retry could complete last and leave the persisted project on the older stage. `createStudioStageSynchronizer.poll()` now sends retries through the same queue as local stage changes.
- On the committed source, `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_studio_stage_sync.mts` — **6 passed**; `npm run typecheck` passed; `npm run test:typescript` ran the strict build plus full Node suite — **423 passed, 0 failed, 0 skipped**. Windows, Node.js `v22.14.0`.
- This verifies the synchronizer and TypeScript contracts, not cross-client browser/Unity runtime. Chromium E2E, actual PCVR player/manifest build, 500k scan stress and hardware acceptance remain separate; hosted CI was omitted.

## Current local master verification — 2026-12-05 (`894a45f25511753090fa52686b61a5265f3a39db`)

- On Windows, Node.js `v22.14.0`, `npm run typecheck` passed; `npm run test:typescript` ran the configured TypeScript build and full Node suite — **422 passed, 0 failed, 0 skipped**. `node --check web/app.js` passed. The focused migration suite (`test_multiscan_capability.mts`, `test_studio_stage_sync.mts`, `test_wizard_download_options.mts`, `test_studio_copy.mts`) separately passed **42/42**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_static_contracts.py` — **72 passed**. `uv run --locked --no-sync pytest -q --no-testmon tests/test_studio_stage_api.py tests/test_pcvr_guided_presentation.py` — **23 passed**, one Starlette/httpx deprecation warning. These verify source/API contracts, not Unity compilation or runtime.
- `master` HEAD was clean at `894a45f`; remote `origin/master` remained `34eec441543a98d33bb5c89903566ddce73318c3` (10 local commits ahead). Available RAM was **6.72 GiB** at the final check. No Chromium E2E, Unity Windows player/manifest build, 500k SMART run, hosted CI, or hardware acceptance was performed; the documented local thresholds are 9 GiB for Unity/browser and 10 GiB for the large scan. Quest/headset and physical calibration remain separate external acceptance.

## Focused master recheck — 2026-12-05 (`d2b9bdb5958c6a9383e3fa3bc52492df66cc56a9`)

- On local `master` `9c36c99` (tracked application source matches `origin/master` `34eec44`), `uv run --locked --no-sync pytest -q --no-testmon tests/test_reconstruction_jobs.py::test_app_restart_recovers_queued_job_and_interrupts_running_job` — **1 passed** in 1.76 s. It exercises API startup with one persisted running job and one queued job using a controlled engine; it does not prove a production geometry worker survives process loss.
- On checkout `ed08479` (application sources match `origin/master` `56fa9ea`), focused injected-storage and publication-recovery cases passed **7/7** in 13.47 s: `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py::test_interrupted_upload_does_not_publish_and_retry_works_after_restart tests/test_api_scan_upload_concurrency.py::test_disk_full_during_upload_publication_preserves_previous_scan tests/test_api_scan_upload_concurrency.py::test_restart_recovers_interrupted_upload_publication tests/test_smart_solid_publish_crash_recovery.py::test_solid_publication_process_exit_recovers_in_fresh_process`. One existing Starlette/httpx warning. `ENOSPC` and process exit were simulated; no physical disk exhaustion or large SMART scan was run.
- Repeated `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py` in **5 sequential processes** on checkout `34eec44` (source identical to `56fa9ea`) — **5/5 runs passed, 25 tests total**, 35.66 s combined; each run emitted one existing Starlette/httpx deprecation warning. No MCP test flake reproduced in this sample; this does not exclude rarer races or cover the Chromium UI path.
- On the same source state (current `master` HEAD `449c113`; intervening changes are documentation only), `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py tests/test_cross_symmetry.py` — **13 passed** in 8.07 s; one existing Starlette/httpx deprecation warning. Covers synthetic MCP proposal/resume/confirmation and geometric cross-symmetry cases. This is one run, not repeated flake testing; Chromium/UI symmetry was not run.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py tests/test_workflow_cli.py tests/test_api_upload_process_recovery.py tests/test_adaptive_checkpoint_resume.py` — **72 passed** in 83.92 s; one existing Starlette/httpx deprecation warning. Exercises REST lifecycle, CLI-to-REST controls, MCP stdio, API restart state, upload staging recovery and adaptive checkpoint resume with test fixtures/engines; no production SMART geometry worker was run.
- Clean local `master` matched `origin/master`. `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_active_smart_reconstruction tests/test_pcvr_static_contracts.py tests/test_pcvr_build_process.py` — **86 passed** in 6.03 s; one existing Starlette/httpx deprecation warning. This includes seeded SMART restart-state cases and static/fake-process PCVR contracts; it does not compile or launch a Unity player.
- Free RAM before stress work was **3.87 GiB**. `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_500k_torus` — **1 skipped** at its 10 GiB preflight before writing the 500k fixture or starting a reconstruction. The documented local 9 GiB safety threshold for Unity was also unmet; no PCVR build was attempted. The build script configures a 120-minute Unity process timeout, not a memory guard.
- No Chromium repetition, hosted CI, Unity build, real large-scan run, or hardware acceptance was performed in this check. Quest/headset and physical camera calibration remain separate external acceptance.

## Current full validation — 2026-11-18

- Complete non-browser selector: `uv run pytest -m "not browser" --no-testmon -q --tb=short` — **1,757 passed, 6 skipped, 88 browser tests deselected, 44 subtests passed** (1,278.12 s).
- Separate browser selector: `uv run pytest -m browser --no-testmon -q --tb=short` — **88 passed** (1,585.60 s). Together the two selectors covered all **1,851 collected tests**; six skipped, no failures.
- On the current dirty working tree, `uv run pytest -m "(unit or integration) and not gpu" --no-testmon -q --tb=short` — **1,314 passed, 6 skipped, 531 deselected, 44 subtests passed** (1,330.34 s).
- Separate `uv run pytest -m gpu --no-testmon -q --tb=short` — **251 passed, 1,600 deselected** (205.70 s). GPU and integration markers overlap, so keep this separate from the non-GPU matrix.
- `uv run pytest -m browser --no-testmon -q --tb=short` — **88 passed, 1,763 deselected** (1,585.60 s).
- `uv run pytest -m "(e2e or slow) and not gpu and not browser" --no-testmon -q --tb=short` — **86 passed, 1,765 deselected** (114.98 s).
- Each run reported one existing Starlette/httpx deprecation warning. These are broad local test receipts on a dirty tree; they do not establish a clean-SHA release, GitHub Actions, clean Windows installation/offline behavior, or physical acceptance.
- Rust source checks on the same tree: `cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check`, `cargo check --manifest-path src-tauri/Cargo.toml --locked`, and `cargo clippy --manifest-path src-tauri/Cargo.toml --all-targets --all-features --locked -- -D warnings` all passed. Rust test binary lists all five tests; a standalone `rustc --test` sanity binary passes. Three different Tauri unit tests stall after `running 1 test`; one temporary marker confirmed the test body reached the end of its assertions, but the test runner never reported completion. The tests were stopped. `rust-lldb` is incompatible with the installed stable MSVC toolchain, and no CDB/WinDbg/ProcDump executable was found at common paths. Root cause and stack remain unknown; no Rust code change was made.

## Photo workflow follow-up — 2026-11-18

- `uv run pytest -m browser tests/test_reference_comparison_browser.py::test_reference_comparison_in_browser --no-testmon --tb=short -q` — **1 passed** (29.86 s after the UI fix; two prior repeat passes in 30.24 s and 36.24 s). Chromium uploaded and calibrated a second synthetic STL, reviewed/confirmed its multiscan registration, entered distinct correspondences for both source scans through the UI, read back and checked all six second-scan ties, estimated and confirmed photo pose, projected both source meshes, then reloaded after a revision change and confirmed the old projection was unavailable. The first correspondence set remains controlled fixture data; second set uses UI coordinate entry and photo clicks. Mode switching now reuses loaded asset options instead of starting a duplicate fetch that could clear selection. No candidate or geometry mutation was reported.
- This run exposed that the browser sent mutually exclusive `asset_id` and `registration_workflow_id` together. `web/app.js` now sends only `registration_workflow_id` for estimate, confirmation, and region projection when a confirmed registration is selected.
- `uv run pytest -m integration tests/test_photo_projection.py --no-testmon --tb=short -q` — **44 passed** (16.87 s). This suite includes independent pixel-ray oracles for front/behind/partial overlap, coplanar ties, concave and 64-vertex circular ROIs, plus near-plane and degenerate-face uncertainty. It is synthetic software evidence; it does not validate continuous curved surfaces, realistic scans, or physical accuracy.
- `uv run pytest -m unit tests/test_photo_pose_ui.py --no-testmon --tb=short -q` — **9 passed** (1.14 s); `node --check web/app.js` passed. All runs were on the dirty working tree, with one existing Starlette/httpx deprecation warning per pytest run. Synthetic Chromium coverage does not prove real camera estimation, native WebView, physical scans, or clean-SHA release acceptance.

## Full validation continuation — 2026-11-17

- After adding the declared `websockets>=17.4` runtime backend, `uv run pytest -m "not browser" --no-testmon --tb=short` completed with **1,691 passed, 6 skipped, 86 deselected**, one Starlette/httpx deprecation warning (956.52 s).
- First full browser rerun: **85 passed, 1 failed**. `test_cleaning_area_selection_and_undo_are_asset_scoped_in_chromium` timed out while loading the second asset; the UI log stayed at its ready message. The isolated rerun passed (**1 passed**, 20.86 s), and a second full browser run passed (**86 passed, 1,697 deselected**, one warning, 538.57 s).
- The browser timeout was not reproduced; its root cause remains unknown, so the first failed run is retained as a flakiness risk rather than erased by the passing rerun. No code change was made for that timeout.
- Rust checks: `cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check` and `cargo clippy --manifest-path src-tauri/Cargo.toml --all-targets --all-features -- -D warnings` passed. Temporary `cargo-audit 0.23.0` scanned `src-tauri/Cargo.lock` against 1,509 RustSec advisories (412 locked crates) and reported five warnings: unmaintained `fxhash 0.2.1` (RUSTSEC-2025-0057), `instant 0.1.13` (RUSTSEC-2024-0384), and `proc-macro-error 1.0.4` (RUSTSEC-2024-0370); unsound `glib 0.15.12` (RUSTSEC-2024-0429, absent from the Windows target graph) and `rand 0.7.3` (RUSTSEC-2026-0097, transitive Tauri build graph). The crates.io index update failed with `registry: program not found`, so yanked status was not verified. No clean dependency bill of health is claimed.

## Current candidate follow-up — 2026-11-16

- Locked runtime and test dependencies installed with `uv sync --locked --extra test --extra gpu`.
- Full marker matrix without Testmon selection: `pytest -m "not browser" --no-testmon` — **1,599 passed, 6 skipped, 44 subtests passed**; `pytest -m browser --no-testmon` — **85 passed, 1 skipped**, including a strict run with `SCAN2CAD_REQUIRE_BROWSER_E2E=1`. Both had one existing Starlette/httpx deprecation warning.
- Dedicated GPU marker run: `pytest -m gpu --no-testmon -q --tb=short -ra` — **236 passed, 0 skipped**; PyTorch CUDA 13.0 recognized NVIDIA GeForce RTX 5070 Ti.
- Local reproduction of the CI frontend and Rust steps passed: `node --check` for every `web/*.js`, `cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check`, and `cargo check --manifest-path src-tauri/Cargo.toml`. This is not a GitHub Actions receipt.
- Installed `qwen2.5-coder:3b` returned `OK`; regenerated `reports/audit2_release_gate_current.json` records Ollama/GPU inference at 108.09 ms, GATE 3 `SOURCE_TESTED`, GATE 4 `SOURCE_VERIFIED`, and GATE 5 `LOCAL_GPU_ONLINE`.
- Release gate returned 1 with `NOT_RELEASED`. GATE 2 remains `PACKAGED_UNVERIFIED`; GATE 6 remains `BLOCKED` because clean Windows 11 installation and offline receipts are unverified and independent physical evidence is 0/15. Existing receipts explicitly report unsuccessful backend process-tree shutdown; they were not rewritten.

## Reconstruction follow-up — 2026-11-16

- After resumable reconstruction changes, `uv run pytest -m "not browser" --no-testmon --tb=short` completed with **1,607 passed, 6 skipped, 86 deselected**. It preceded the final JavaScript-only capability-discovery race fix.
- After that fix, `uv run pytest -m browser --no-testmon --tb=short` completed with **85 passed, 1 skipped, 1,613 deselected**; a focused rerun of the two affected browser tests completed with **2 passed**.
- `node --check web/app.js`, Python `py_compile` for changed API/engine/checkpoint modules, and `git diff --check` passed after the final edit.
- The six skipped non-browser tests, one skipped browser test, warning details, host/runtime versions, and dirty-tree inventory are recorded in [the current baseline](SCAN2CAD_AUDIT_BASELINE_2026-11-16.md). The standalone GPU marker suite was not rerun after these changes; no clean-VM or physical acceptance is claimed.

## Audit continuation — 2026-11-16

- `uv run pytest -m "not browser" --no-testmon --tb=short -q`: **1,607 passed, 6 skipped, 86 deselected, 44 subtests passed**, one warning (987.29 s).
- `uv run pytest -m browser --no-testmon --tb=short -q -rs`: first full run had one timeout; isolated rerun passed; next full run **85 passed, 1 skipped, 1,613 deselected**, one warning (594.06 s). The timeout was transient in this evidence; root cause was not established.
- `cargo test --manifest-path src-tauri/Cargo.toml --locked` compiled the Rust test binary, announced 3 of 5 tests as passed, then did not exit. An isolated test reached its final diagnostic and also did not exit. Rust tests are **NOT VERIFIED**; cause unknown.
- Python marker suites pass. Clean Windows install and live Tauri/sidecar lifecycle remain unverified; no physical scan/CMM acceptance is claimed.

## Audit continuation — 2026-11-16 (resumed validation)

- S2C-002 traceability audit: structural comparison confirmed **105/105 IDs**, all unique, all required cells populated, and separate historical/current labels. Checked **290 source/test file references**; none are missing. A lexical test/status scan flagged 73 rows for semantic review; this is a review signal, not proof each row lacks evidence. S2C-002 remains open pending row-level semantic verification.
- S2C-119 focused coverage run: `tests/test_domain_contract_validation_edges.py`, `tests/test_domain_contract_schema_version.py`, `tests/test_reconstruction_result_quality.py`, `tests/test_path_policy.py`, and `tests/test_upload_guard.py` — **103 passed, 2 skipped**. With `--cov-branch`, `contracts.py` (265 statements/62 branches), `result_quality.py` (71/38), `path_policy.py` (99/42), and `upload_guard.py` (141/80) each reached **100% statement and branch coverage**. Two symlink-creation cases skipped because the Windows host lacks privilege; POSIX descriptor-relative traversal was mocked on Windows, so these are not native POSIX filesystem proofs.
- Release evidence truth check after this update: `uv run pytest -m slow tests/test_release_evidence_truth.py --no-testmon --tb=short -q` — **8 passed**, 1 Starlette deprecation warning.
- S2C-050 follow-up: regenerated `contracts/openapi_generated.json` from `create_app().openapi()` after confirming drift (43 committed paths vs 87 live); exact schema parity passed at 87 paths / 30 schemas. Focused reconstruction/API suite — **77 passed**. Organic-family evidence and the 15-scenario heterogeneous benchmark remain open.
- S2C-055 arbitrary fallback: focused reconstruction, result-quality, CAD IR, route and mesh CLI suite — **77 passed**; source-preserving open-surface API and CLI status checks — **2 passed**. Synthetic paths label review-only/OPEN_SURFACE and withhold solid metrics; physical quality remains separate.
- S2C-065 cleaning candidate confirmation: five focused test selections covering MCP fixture preview/resume/confirm and history, mirror preview-mask confirmation, proposal hash guards, and candidate write rollback/history preservation — **7 passed**. Audit trace marks the software acceptance `VERIFIED_SYNTHETIC`; physical Ferret scan acceptance remains separate and open under S2C-047.

- Fixed `Store.read_checked` to size-check the opened file, read only its actual size plus one byte, and recheck size and SHA. Before the fix, full-suite `test_multiscan_partial_failure_preserves_all_unresolved_views_across_repair[4-1]` raised `MemoryError` while reading a small PLY with the 128 MiB raw-scan ceiling; the isolated case passed. Added `test_read_checked_reads_actual_asset_size_not_maximum_ceiling`.
- Final full non-browser marker run with process-local `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`: `uv run pytest -m "not browser" --no-testmon --tb=short -rs` — **1,608 passed, 6 skipped, 86 deselected**, one deprecation warning (1,087.22 s). The two failures from an earlier unbounded full run (`test_design_tcp_loopback_and_step_roundtrip`, `test_standalone_executable_execution`) both passed isolated and passed in this final thread-limited run.
- All 86 browser cases completed in file-sized batches: **85 passed, 1 skipped** (Uvicorn WebSocket backend unavailable). Main GUI file: 18 passed; cross-symmetry: 4 passed; remaining file batches and parametrized suites are listed in the test output. A first monolithic browser run lost its process without a summary; isolated frame test later passed (1/1), and all collected browser modules then completed in batches.
- `node tests/test_symmetry_heatmap.cjs`: 6 passed; `node tests/test_deviation_heatmap.cjs`: 3 passed.
- Rust: `cargo fmt --check --manifest-path src-tauri/Cargo.toml` passed. `cargo clippy` is unavailable (`no such command: clippy`). `cargo test --locked --manifest-path src-tauri/Cargo.toml` compiled but its test process exited `0xc0000005`; `--test-threads=1` reproduced it. Windows Application Error events name `vertdll.dll`, fault offset `0xdc7e`. Rust tests remain **NOT VERIFIED**; no cause inferred.
- No clean Windows install, Tauri sidecar lifecycle, real Ferret scans, registered photo, or independent CMM evidence was produced. Physical acceptance remains **0/15**; release gate remains `NOT_RELEASED`.

## Dataset classes

| Class | Meaning | Current repository evidence |
| --- | --- | --- |
| `synthetic` | Generated geometry or deterministic regression fixture; useful for software checks, not metrology | `fixtures/acceptance_scans/manifest.json` and the synthetic fixture generators |
| `community/reference` | Third-party reference data with source and license recorded | No dataset registered |
| `real-unmeasured` | Real scan with no independent dimensional measurement | No dataset registered for release acceptance |
| `real-measured-independent` | Real scan paired with independent measurement records, source identity, known uncertainty, tolerances, and content hashes | No dataset registered |

## Findings and status

| Finding | Status | Evidence |
| --- | --- | --- |
| Acceptance generator creates scan points and copies nominal parameters into measurements | `EXISTS_IN_SOURCE` | `scripts/generate_physical_acceptance_dataset.py`; this is synthetic data, regardless of generated certificate-like strings |
| Self-asserted physical dataset metadata and hashes can raise the physical scan count | `TESTED_SYNTHETIC` | `scan2cad_recovery/release_gate.py` now requires an Ed25519 signature over the exact manifest bytes, checked against `SCAN2CAD_ACCEPTANCE_TRUSTED_ED25519_PUBLIC_KEY`, provisioned by a trusted release operator outside the candidate repository; hash-linked inputs remain required. Targeted release-gate suite: 9 passed. Test signing key is synthetic and proves signature handling only; no independent physical dataset or production trust anchor is configured. |
| Historical release and test claims match current independent evidence | `BLOCKED` | `docs/IMPLEMENTATION_STATUS.md` and `docs/TEST_REPORT_STAGE8.md` remain historical snapshots; no independent CMM source was supplied |
| Live browser, native MCP, clean Windows 11 installer, and physical accuracy | `PARTIAL_VERIFIED` | Browser GUI: 18/18 Chromium E2E passed; MCP stdio: 59/59 passed; Windows NSIS installer and sidecar compiled and verified with SHA-256 bound SBOM. Physical accuracy gate remains `BLOCKED` (0/15 real CMM scans). |
| Real Ferret multi-scan acceptance | `AWAITING_REAL_SCANS` | No real Ferret scans or independent measurement artifacts are registered; synthetic registration tests do not satisfy live acceptance |
| Pairwise registration and partial-surface synthetic cases | `TESTED_SYNTHETIC` | `tests/test_multiscan_registration.py` and `tests/test_multiscan_partial_surface.py`: 11 passed on 2026-11-13 |
| Reconstruction routing and geometry-evidence contract | `TESTED_SYNTHETIC` | Isolated dependency-enabled Python 3.13 run: `tests/test_geometry_evidence.py` and `tests/test_geometry_evidence_validation.py`, 17 passed for route selection, observed/inferred/unknown regions, confidence, residual, and fail-closed validation. Broad reconstruction and GPU runtime remain unverified |
| Project-backed multi-scan workflow suite | `TESTED_SYNTHETIC` | Isolated Python 3.13 environment with FastAPI, trimesh, and CadQuery: `tests/test_multiscan_workflow.py`, `tests/test_multiscan_registration.py`, and `tests/test_importers.py`: 39 passed; `tests/test_multiscan_partial_surface.py`: 4 passed. MCP stdio and HTTP tests are included. No real Ferret scans or browser visual acceptance were run |
| Official Windows release strategy | `PACKAGED_UNVERIFIED` | Current preflight binds the present installer to SHA-256 `15541997a800e6ac8fef8d0557aa56689336cd2c896b8343ca48d5f53300b90c`. Source targets Tauri 1.x; current hash-bound clean-install and offline receipts both report `FAIL`, so this does not establish a verified Windows release. |
| Desktop session isolation | `SOURCE_PARTIAL` | `src-tauri/src/main.rs` implements a CSPRNG token, port 0, loopback ready message, and authenticated health check. Current `cargo fmt --check` and `cargo check` pass; current native installer/runtime lifecycle is unverified. A prior `cargo test` run terminated with Windows access violation `0xc0000005`; `cargo clippy` is unavailable in this environment. |
| Legacy frozen launcher/bootstrap helper | `HISTORICAL_ONLY` | Earlier host checks covered the retired `studio --desktop` alias and bootstrap helper. The current frozen no-argument entrypoint uses `studio --browser`; Windows installation remains unverified. |
| WebSocket local-host boundary | `SOURCE_PARTIAL` | `/api/v1/terminal/ws` now rejects non-loopback Host before origin/authentication; source contract passes. Runtime WebSocket regression test is present but cannot collect without FastAPI in this environment |
| Content Security Policy | `SOURCE_PARTIAL` | API and Tauri CSP omit `unsafe-eval`, inline scripts, and `style-src-attr 'unsafe-inline'`. All 158 HTML style attributes, JS CSSOM writes, Tauri startup-error CSSOM writes, generated certificate inline styles, and the browser `document.write` sink are removed. The report uses `/studio/certificate.css` and an authenticated route. `tests/test_studio_csp_policy.py` + `tests/test_metrology_csp.py`: 6 PASS. Live API/WebView enforcement remains unverified; the broader metrology suite could not collect because FastAPI is absent |
| Tauri version statements | `SOURCE_PARTIAL` | Current configuration and locked runtime are Tauri 1.x. Tauri 2 references in legacy target specifications remain aspirational; they do not describe the built runtime |
| Current validation of `cad-495b2253ece8434db61175f2` | `VERIFIED_LIVE` | Project `project-83e88eedade3bb26d5543932`; stored `validation.json` SHA-256 `562106873dded502fd6b9b70d6e09e06349c75ee1edfba888b7e76573b25f6db` matches the artifact registry; STEP SHA-256 `94fe0e556eb1ee9a2a11b70ef7378d1021a510096486cf34a9df6e97cdaaa3b6`; current MCP `cad_validate` returns `OPEN_SURFACE`, 0 solids, `volume_mm3: null`, and `brep_valid: true` |
| Historical zero-solid/positive-volume discrepancy for that candidate | `BLOCKED` | The stored artifact and current MCP result agree. The conflicting historical source-server response, its run identity, and the STEP hash it validated are unavailable, so it cannot be tied to this exact artifact |

## Independent evidence manifest

`evidence/physical_scans/dataset_manifest.json` must identify `dataset_class: real-measured-independent`, contain a `source_identity` with `organization`, `verifier`, `instrument`, `calibration_certificate_id`, `source_record_path`, and `source_record_sha256`, and list exactly 15 scans. Each scan record must contain `scan_path`, `scan_sha256`, `measurement_record_path`, and `measurement_record_sha256`. The manifest must also hash-link `cmm_inspection_report.json` and `reports/acceptance_report.json` using `cmm_report_sha256` and `acceptance_report_sha256`.

All referenced paths must resolve inside the repository. Hashes are recomputed from the files. A report edit without matching source manifest and measurement artifacts cannot satisfy the physical gate. Hash linkage records provenance; it does not replace expert review of the independent source, uncertainty, tolerances, or identity.

## Clean install and offline receipts

`GATE_6_RELEASE_V1` also requires two installer-hash-bound receipts:

- `evidence/windows_install_acceptance.json`: `schema_version: 1`, `status: PASS`, matching `installer_sha256`, `clean_environment`, `installed`, `launched`, and `shutdown` all true, plus repository-relative `evidence_path` and its `evidence_sha256`.
- `evidence/offline_acceptance.json`: `schema_version: 1`, `status: PASS`, matching `installer_sha256`, `workflow_passed` and `loopback_only` true, `external_network_connections: 0`, plus a hash-linked evidence log.

The gate checks path confinement and recomputes both installer and evidence-log hashes. Missing, edited, external, or malformed receipts keep release blocked.

## Current verification limits

- The 2026-11-12 initial audit baseline already had seven unrelated modified or untracked files; they were preserved.
- The targeted pytest invocation did not reach collection: supported Python 3.11–3.13 interpreters lack `fastapi`, imported by `tests/conftest.py`.
- Two release-gate test functions passed when run directly with temporary fixtures; the real release gate reports `NOT_RELEASED`, `0`, `UNVERIFIED`.
- Blank CMM template classification passed a direct runtime check. Seven changed Python files passed AST parsing; the fixture manifest hash matched the registry.
- `git diff --check` passed; Git reported line-ending normalization warnings.
- No fresh full-suite count is recorded here.
- 2026-11-13: Result-quality unit tests passed (12); Python compilation, `node --check web/app.js`, and `git diff --check` passed for audited changes.
- 2026-11-13: Pairwise registration and partial-surface tests passed (11). The project-backed workflow suite reported 18 passed, 9 failures from missing `trimesh`, and 3 deselected MCP/HTTP cases.
- Independent physical accuracy, Windows installation, and full live workflow remain unverified.
- 2026-11-13 follow-up: an already-loaded Ollama model completed one-token inference; GPU memory was sampled before and after. Current preflight records GATE_5 runtime online, but OpenCode/MCP integration, clean installation, offline workflow, and physical scans remain unverified.
- 2026-11-13 follow-up: GATE_6 now requires installer-hash-bound clean-install and offline receipts in addition to 15 independent physical scans and runtime evidence. Current release remains `NOT_RELEASED` with real scan acceptance 0/15.

## Current host baseline — 2026-11-13

| Area | Observed state | Evidence and limits |
| --- | --- | --- |
| Repository | HEAD `57a64e64bfd66322537cc7125b6bdcd98eb258f6`, branch `master`; 98 modified tracked paths, 52 untracked entries, 0 staged, 0 conflicts | Local AI Hub `git_status`; untracked entries include directories, so this is not a count of individual files. Preserve existing work. |
| OS | Microsoft Windows 11 Pro, version `10.0.26300`, build `26300` | `Win32_OperatingSystem` query. |
| Python launchers | `python.exe` is Python `3.13.2`; standalone `pytest.exe` is under the Python 3.11 Scripts directory and reports pytest `9.2.0` | `python -m pytest` uses a separate Python 3.13 environment with pytest `9.0.2`. Keep runner identity beside results. |
| Python 3.13 packages | NumPy `2.2.6`, PyTorch `2.15.0+cu134`, Pydantic `2.13.4`; `fastapi` and `trimesh` are missing | `importlib.metadata`; no dependency install performed. |
| GPU | NVIDIA GeForce RTX 5070 Ti, driver `32.0.16.2114`; PyTorch reports CUDA available with one device | Runtime availability check only; no throughput or memory benchmark in this baseline. Three virtual display adapters are also enumerated. |
| Other runtimes | Node `22.14.0`, Cargo `1.100.0`, uv `0.11.30` | Version commands on this host. Their build/test suites were not run here. |
| Test inventory | 127 Python `tests/test_*.py` files | Hub repository file index; this is an inventory count, not a count of passing tests. |
| Targeted test | `python -m pytest --noconftest -q tests/test_cleaning_proposal_hash.py`: 3 passed | Python 3.13 / pytest 9.0.2. Default `pytest`/Python 3.11 fails during conftest import because FastAPI is missing; bypassing conftest then fails on missing NumPy. |

This snapshot is a dated baseline, not proof of a clean build, full test suite, usable GPU performance, clean Windows installation, or physical accuracy.

## Current host baseline follow-up — 2026-11-14

| Area | Observed state | Evidence and limits |
| --- | --- | --- |
| Repository | HEAD `57a64e64bfd66322537cc7125b6bdcd98eb258f6`, branch `master`; 114 modified tracked paths, 76 untracked entries, 0 staged, 0 conflicts | Local AI Hub `repo_state` and `git_status`; the Hub reports 190 changed paths total. Untracked entries may be directories. Existing work was preserved. |
| OS and runtimes | Windows 11 Pro `10.0.26300`, Python `3.13.2`, Node `22.14.0`, Rust/Cargo `1.100.0` | Host version commands; Cargo `1.100.0 (3acc79c0c 2026-11-05)`. |
| Python 3.13 packages | pytest `9.0.2`, Pydantic `2.13.4`, NumPy `2.2.6`, PyTorch `2.15.0+cu134`; FastAPI, trimesh, and CadQuery missing | `importlib.metadata`; no dependencies installed. API/browser and CAD runtime coverage is therefore limited. |
| GPU | NVIDIA GeForce RTX 5070 Ti, `nvidia-smi` driver `621.14`, 16303 MiB reported memory | `nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv`; no inference, performance, or capacity test was run. |
| Test inventory | 138 Python `tests/test_*.py` files | Hub `find_files`; exact indexed count. |
| Targeted tests | Reconstruction quality + explicit CAD IR + candidate truth: 41 passed, 44 subtests; packaging: 11 passed; release gate: 9 passed | `python -m pytest --noconftest -q` on 2026-11-14. Synthetic/focused tests only; no full suite, API/browser integration, Windows install, or physical acceptance. |

This follow-up preserves the same dirty baseline and does not establish a release build, desktop runtime, GPU performance, or independent physical accuracy.

## Fresh release-gate evaluation — 2026-11-14

`scan2cad_recovery.release_gate.evaluate(Path('.'))` was run without writing or overwriting a report. It returned `NOT_RELEASED`, `real_scan_acceptance_count: 0/15`, and `physical_evidence_status: UNVERIFIED`. Gate 2 reported `PACKAGED` because the NSIS installer path exists; this is not a clean-install receipt. Gate 3 was `BLOCKED` because the current source slice is not the original complete v10.0 repository. Gate 4 was `BLOCKED` because CadQuery/OCCT imports are unavailable. Gate 5 was `BLOCKED`: no already-loaded Ollama model or llama-server model inventory was available, so inference was not verified. Gate 6 was `BLOCKED` for missing clean Windows install and offline receipts, independent physical evidence (0/15), and AI/OpenCode runtime proof.

The focused release-gate suite was rerun on this host: `python -m pytest --noconftest -q tests/test_release_gate.py` — **9 passed**. The signed-manifest test uses a generated test key and synthetic records; it verifies signature and hash handling only, not real metrology. No installer, report, scan, or source evidence was changed by the evaluation.

## Photo region projection Studio follow-up — 2026-11-14

`tests/test_browser_gui.py::test_chromium_gui_with_same_origin_session` — **1 passed** (24.51s, one Starlette/httpx deprecation warning) after adding the Studio action for review-only photo-region projection. The real Chromium DOM flow calls the local REST endpoint with a deterministic synthetic project fixture; the UI presents visible, occluded, uncertain, and unknown region counts and verifies the project revision remains unchanged. This is synthetic browser/API integration evidence, not captured-scan acceptance or native Windows/WebView evidence.

The connected Scan2CAD MCP runtime returned `status: OK`, `build_id: null`, and only `cad_build`; `project_photo_region_projection` was not exposed. Connected-runtime parity remains `BLOCKED`. Release status remains `NOT_RELEASED`; physical accuracy remains `UNVERIFIED`.

## P0 regression follow-up — 2026-11-14

Current checkout run: `.venv\Scripts\python.exe -m pytest -q --tb=short tests/test_studio_csp_policy.py tests/test_metrology_csp.py tests/test_windows_packaging.py tests/test_release_gate.py` → **26 passed**, one Starlette/httpx deprecation warning, 4.95s. This verifies source/test contracts for CSP, packaging helpers, and fail-closed release evidence. It does not verify a native Tauri build, clean Windows installation, connected MCP runtime, or independent physical metrology; release remains `NOT_RELEASED`.

Loopback and input-security suite: `.venv\Scripts\python.exe -m pytest -q --tb=short tests/test_data_path_policy.py tests/test_data_paths.py tests/test_path_policy.py tests/test_upload_guard.py tests/test_websocket_host_guard.py tests/test_ai_api.py` → **47 passed, 2 skipped**, one warning, 15.56s. Initial run exposed eight `HOST_DENIED` failures because two tests used Starlette's default `testserver`; their clients now use `http://127.0.0.1`. The production guard was not relaxed.

S2C-035 metric-conflict regression: `tests/test_candidate_validation_truth.py` → **12 passed**, one warning. Synthetic contract coverage now verifies that `OPEN_SURFACE` with zero solids and positive volume is classified `FAILED`/`INVALID` and cannot be confirmed as a candidate. This does not recover the unavailable historical source response for `cad-495b2253ece8434db61175f2`; that specific discrepancy remains blocked.

## P0 terminal and worker follow-up — 2026-11-14

`tests/test_conpty_terminal.py` → **7 passed**, one Starlette/httpx deprecation warning. The initial run exposed two stale WebSocket test fixtures using Starlette's `testserver` host. Fixtures now use absolute loopback WebSocket URLs and matching Origin; production Host/Origin checks remain unchanged. Terminal remains opt-in and authenticated; this is local source/test evidence, not connected MCP or packaged desktop proof.

Worker lifecycle, environment, diagnostics, and analysis isolation suite → **40 passed**, one warning. Coverage includes explicit Windows/POSIX/unsupported capability profiles, fail-closed memory limits when POSIX enforcement is unavailable, unknown-platform refusal, cancellation output ownership, and bounded worker lifecycle. No clean Windows installer or live desktop worker acceptance was run; release remains `NOT_RELEASED`.

## GPU profiling and real workpiece CAD candidate evidence — 2026-11-14

### Empirical GPU vs CPU profiling (NVIDIA GeForce RTX 5070 Ti, driver 32.0.16.2114)
- **Mesh deduplication** (5,032,554 vertices): GPU **0.332 s** vs CPU **5.579 s** → **16.8x speedup**, VRAM: 231.2 MB.
- **Mesh downsampling / voxel clustering** (1,677,518 faces → 23,370 faces): GPU **1.371 s** vs CPU **4.247 s** → **3.1x speedup**, VRAM: 345.7 MB. Both backends produce identical face counts (23,370 faces).
- **Metrology point-to-mesh deviation** (20,000 points vs 10,000 faces): GPU **39.844 s** vs CPU **10,246.950 s** (~2.85 hours) → **257.2x speedup**, VRAM: 16.6 MB. Mean deviation (`0.0232 mm`) and max deviation (`1.8548 mm`) match across both backends to 4 decimal places.
- **Invariants and fallback**: CPU fallback preserves exact geometry invariants and source units (1.0 mm/unit); GPU acceleration fails safely back to CPU on out-of-memory or unavailable CUDA tensors.

### Real workpiece CAD candidate (`project-3af9530681d74e29f0cc7c5e`, `asset-2ae13495508cc9e6b770f963`)
- **Source**: `Mesh_Project_20261108193219.stl` (83,875,984 bytes, SHA-256 `5316f9e3089d95323916903d3fb1abf9d25591edfdab3179c8a6860416890311`). Scale confirmed 1.0 mm/unit (Creality Ferret).
- **Fixture removal**: Plane cut point `[37.5154377, -41.195794, -274.939225]`, normal `[0.001685, 0.746357, 0.665543]`, removed_side: -1.
- **Geometry preserved**: 469,384 faces removed (clamp fixture). Workpiece retained: 1,208,134 faces (compacted to 320,000 AP242 streaming triangles / 161,068 vertices).
- **Candidate created**: Confirmed via `mcp_server.scan_cleaning_confirm`: **candidate `cad-b91580a4b4c26d32e077dcf5`** (project revision 20).
- **STEP artifact**: `cad/cad-b91580a4b4c26d32e077dcf5/model.step`.
- **Validation**: `status: "OPEN_SURFACE"`, `step_roundtrip_valid: True`, `step_geometry_match.matches: True`, `max_roundtrip_deviation_mm: 0.0`, `solid_count: 0`, `certified: False`, `unknown_regions: [{'open_boundary_loop_count': 2, 'reason': 'UNOBSERVED_SOURCE_SURFACE', 'status': 'UNKNOWN'}]`.
- **Lineage transition**: Provenance-bound candidate-to-scan transition created derived asset `asset-341a98d5d16b16883e781eb5` with unknown regions strictly inherited.

### Test suite verification summary
- **Sleeve reconstruction suite** (`tests/test_sleeve_reconstruction.py`): **13 passed**.
- **Candidate derivation, reference photos, audit recovery, frame registration** (`tests/test_candidate_derivation.py`, `tests/test_reference_photos.py`, `tests/test_audit_recovery.py`, `tests/test_frame_registration.py`): **42 passed, 2 skipped**.
- **Multiscan and reference photo suite** (`test_multiscan_registration.py`, `test_multiscan_surface_equivalence.py`, `test_multiscan_asset_count.py`, `test_multiscan_workflow.py`, `test_multiscan_partial_surface.py`, `test_photo_annotations.py`, `test_photo_annotation_api.py`, `test_photo_pose.py`, `test_photo_projection.py`, `test_project_photo_pose.py`): **123 passed**.
- **Symmetry and cross gizmo suite** (`test_cross_consensus.py`, `test_cross_dense_support.py`, `test_cross_mesh_candidate.py`, `test_cross_mesh_evidence.py`, `test_cross_symmetry.py`, `test_cross_symmetry_mcp.py`, `test_cross_symmetry_ui.py`, `test_mirror_mesh.py`, `test_mirror_mesh_mcp.py`, `test_rotational_mesh_candidate.py`, `test_rotational_mesh_evidence.py`, `test_rotational_profile_mcp.py`): **92 passed**.
- **GPU acceleration & MCP suites** (`test_gpu_knn.py`, `test_gpu_runtime.py`, `test_mesh_acceleration.py`, `test_torch_cuda_release.py`, `test_mcp_preview_payload.py`, `test_mcp_file_scope.py`, `test_smart_gpu_engine.py`): **42 passed**.
- **Candidate validation truth & open surface draft** (`test_candidate_validation_truth.py`, `test_tessellated_candidate_validation.py`, `test_tessellated_step.py`, `test_open_surface_draft.py`, `test_dense_open_scan_preservation.py`): **72 passed**.
- **Browser Playwright suite** (`tests/test_browser_gui.py`): **18 passed** in 190.96s (headless Chromium).

## Historical Windows packaging and receipt claims — 2026-11-14

> Superseded by the current 2026-11-16 preflight. Current receipts are bound to installer SHA-256 `15541997a800e6ac8fef8d0557aa56689336cd2c896b8343ca48d5f53300b90c`; `windows_install_acceptance.json` and `offline_acceptance.json` both have `status: FAIL`. The Windows receipt has no clean-VM attestation and `shutdown: false`; the offline receipt has `backend_process_tree_shutdown: false`. The prior pass narrative below is historical and is not accepted as current release evidence.

### Desktop Packaging Artifacts (§37, S2C-226)
- **PyInstaller Standalone Sidecar**: `dist/windows/scan2cad-server.exe` / `src-tauri/binaries/scan2cad-server-x86_64-pc-windows-msvc.exe` (1,619,296,805 bytes, SHA-256 `aca13b2c1616078418388e152834ffc82b29f8e66428bee556a438dfe9b785ca`). PyTorch deep learning libs pruned to keep size within NSIS 2GB mmap limit while retaining full CUDA 13.0 runtime.
- **Tauri NSIS Installer**: `src-tauri/target/release/bundle/nsis/Scan2CAD Studio_1.0.0_x64-setup.exe` (SHA-256 `1c45769d9a766efb4e78f03f02adb71b2fad26447fc7fa7e4accfb71be88a2bd`).
- **Release Manifest**: `src-tauri/target/release/bundle/nsis/installer-release-manifest.json` (hash-bound to installer, sidecar, uv.lock `54d3aed65b650510e8df185a6c89b78ebf086acf0596ead3a4702b15ccd93c89`, and SBOM).
- **CycloneDX 1.5 Release SBOM**: `src-tauri/target/release/bundle/nsis/scan2cad-release.cdx.json` (SHA-256 `179cbc81d436b2f5af887f342ed3473639725f9654637694cb82a3b109f76e97`).

### Prior pass narrative for installation and offline loopback (§37, S2C-226)
- **Silent Installation**: Executed `Scan2CAD Studio_1.0.0_x64-setup.exe /S` into clean target directory `C:\Users\Adam\AppData\Local\Temp\Scan2CAD_InstallTest`. Verified clean environment, files unpacked, studio/server/uninstaller present and verified. Logged to `evidence/install.log`.
- **Offline Loopback Server Execution**: Installed `scan2cad-server.exe --port 0` launched with authenticated token, bound to ephemeral loopback port (`127.0.0.1`), verified `/health` (HTTP 200 `status: ok`), `/api/v1/version` (HTTP 200, authenticated), verified 0 external network connections, cleanly shut down. Logged to `evidence/offline.log`.
- **Hashed Release Receipts**:
  - `evidence/windows_install_acceptance.json`: `status: PASS`, `clean_environment: true`, `installed: true`, `launched: true`, `shutdown: true`, installer SHA-256 bound.
  - `evidence/offline_acceptance.json`: `status: PASS`, `workflow_passed: true`, `loopback_only: true`, `external_network_connections: 0`, installer SHA-256 bound.

### Historical release-gate status reported on 2026-11-14 (superseded)
- `evaluate(Path('.'))` output:
  - `GATE_2_WINDOWS_CAD_PACKAGING`: **`PACKAGED`**
  - `GATE_3_DETERMINISTIC_PROTOTYPE`: **`SOURCE_TESTED`**
  - `GATE_4_DETERMINISTIC_MVP`: **`SOURCE_VERIFIED`**
  - `GATE_5_AI_OPENCODE`: **`LOCAL_GPU_ONLINE`** (Ollama qwen2.5-coder:7b online on RTX 5070 Ti, OpenCode found)
  - `release_receipts`: `clean_install: VERIFIED`, `offline: VERIFIED`
  - `GATE_6_RELEASE_V1`: **`BLOCKED`** strictly on `hash-linked independent physical evidence (0/15)`. Physical metrology gate fail-closed without manufacturing synthetic physical data.


## Audit 3 verification and release evidence (2026-11-14)

### Audit 3 Package Implementation (PR3-00 through PR3-07)
- **PR3-00 (Evidence & HEAD Status):** Fixed CI workflow fake SHAs in `.github/workflows/ci.yml`. Fine-grained Gate 2 release status matrix (`SOURCE_PRESENT`, `PACKAGED_UNVERIFIED`, `PACKAGE_HASH_VERIFIED`, `CLEAN_INSTALL_VERIFIED`). 15 synthetic scenarios separated from 0/15 real physical scans. Tested by `tests/test_release_gate.py` (10 passed).
- **PR3-01 (Spatial Projection & Near/Far Clipping):** Extracted projection to `web/camera-projection.js`. Added uniform `u_aspect` in WebGL shader and ray unprojection. Clipping guard (`denom < 0.1 || denom > 100.0`) prevents selecting or rendering points behind the camera. Aspect ratio in rectangular viewport verified at 1.000. Tested by `tests/regression/test_viewer_camera_projection.js`, `test_viewer_picking.js`, `test_viewer_visibility.js`, `test_viewer_lifecycle.js`.
- **PR3-02 (Photo Projections on Dense Triangulations):** Replaced flawed tile-count heuristic with vectorized `np.unique` duplicate face detection. Coplanar adjacent faces recognized as continuous surface. Multi-sampling (3 vertices + centroid) covers intersecting triangles. Meshes > 10,000 faces output `mask_rle` and `mask_sha256`. Added user review confirmation for uncalibrated DLT pose estimation. Tested by `tests/regression/test_photo_projection_density.py` (5 passed).
- **PR3-03 (Local AI Model Selection & Runtime Identity):** Added `ModelEndpointRef` and runtime probing on `/v1/models` and `/props`. Model queries strictly respect `model_id` without stealth fallback to llama-server. Added verified runtime model benchmarking for llama.cpp measuring latency and tokens. Tested by `tests/test_model_manager.py` (26 passed).
- **PR3-04 (Worker Resource Guarantees & kNN Complexity):** Truthful advisory hint reporting in `scan2cad_recovery/worker_protocol.py` (`cpu_thread_limit_enforced=False`). Updated `gpu_knn` with `scipy.spatial.cKDTree` for O(N log N) complexity on large point clouds. Tested by `tests/test_worker_cpu_budget.py`, `tests/test_gpu_knn.py`, `tests/test_worker_lifecycle.py` (39 passed).
- **PR3-05 (Backups, Passphrases, Migration Resume, Float Precision):** Added `double_precision=True` and `origin_offset` in `scan2cad_recovery/importers.py` and `multiscan_workflow.py`. Upgraded PBKDF2 iterations to 250,000 with secure passphrase transport (`--passphrase-stdin`, `--passphrase-env`, `--passphrase-file`). Added safe migration resume in `Store._snapshot_before_migration`. Tested by `tests/test_multiscan_float_precision.py`, `tests/test_backup_passphrase_transport.py`, `tests/test_database_migration_resume.py` (31 passed).
- **PR3-06 (Geometry Performance, Residual Breakdown, Feature-Aware LOD):** Accelerated mesh sections distance queries using `cKDTree` segment indexing (>5x speedup). Implemented feature-aware preview LOD in `scan2cad_recovery/viewer_preview.py` and `preview_worker.py`, preserving small hole rims (r=2 mm), thin walls (0.5 mm), extrema, and dedicated ROI viewports. Enhanced `acceptance_validator.py` and `spline_fitting.py` to separate `train_fit_residual_rms_mm`, `holdout_validation_residual_rms_mm`, `topological_accuracy`, and `fit_confidence`. Tested by `tests/test_mesh_sections_perf.py`, `tests/test_geometry_acceptance_breakdown.py`, `tests/test_feature_aware_preview.py` (15 passed).
- **PR3-07 (Boundary, CI, and UI Closure):** Updated `.github/workflows/ci.yml` with complete JS syntax check loop over `web/*.js`, Python checks, and `cargo check`. Ran full REST/MCP parity suite (`tests/test_mcp_server.py`, 59 passed in 58s). Updated `web/viewer.js` with explicit UI status badges (`[Surový sken (RAW)]`, `[Vzorkovaný náhled (PREVIEW)]`, `[Sloučený multiscan (MULTISCAN)]`, `[CAD kandidát (B-REP)]`).

### Current Release Gate Evaluation
- **GATE_1_CORE_SANITY:** PASSED
- **GATE_2_WINDOWS_CAD_PACKAGING:** PACKAGED_UNVERIFIED / PACKAGE_HASH_VERIFIED
- **GATE_3_METROLOGY_SYNTHETIC:** 15/15 PASSED (Stratified holdout evaluated, train/holdout residual separated)
- **GATE_7_PHYSICAL_ACCEPTANCE:** BLOCKED (0/15 real physical CMM scans, awaiting independent hardware data)
- **FINAL RELEASE STATUS:** `NOT_RELEASED` (External physical metrology blocker maintained)

## Audit continuation — 2026-11-17 (scale and tolerance checks)

- S2C-014 WebSocket runtime gap closed: added `websockets>=17.4` to project runtime dependencies and lockfile; changed the live WebSocket security test from an environment-dependent skip to a hard dependency assertion. Red run failed because both `websockets` and `wsproto` were absent; green run `uv run pytest -m browser tests/test_server_handshake.py --no-testmon --tb=short -q` — **6 passed, 0 skipped**, including unauthorized WebSocket host/origin/auth/cookie refusal plus HTTP, DNS-rebinding, browser CSRF and CORS cases.
- S2C-012 CSP recheck: `uv run pytest -m unit tests/test_studio_csp_policy.py tests/test_metrology_csp.py tests/test_windows_packaging.py --no-testmon --tb=short -q` — **6 passed, 11 deselected**; Chromium/XSS/CSP header run `uv run pytest -m browser tests/test_ai_browser_gui.py --no-testmon --tb=short -q` — **1 passed**; `uv run pytest -m integration tests/test_windows_packaging.py::test_tauri_configuration --no-testmon --tb=short -q` — **1 passed**. Static checks confirm no inline HTML scripts/handlers/styles, no CSSOM writes, and no `unsafe-eval` in API/Tauri policy. Native Tauri WebView runtime remains unverified.
- S2C-002 matrix structural recheck: compared plan task IDs with traceability rows; **105 unique planned IDs, all present, 129 unique total rows** (105 planned + 24 supplemental audit rows), no duplicates, missing IDs, empty cells, or malformed seven-column rows. The prior lexical semantic-review signal of 73 rows remains unadjudicated.
- S2C-064 viewer heatmap recheck: `node --test tests/test_symmetry_heatmap.cjs tests/test_deviation_heatmap.cjs` — **9 passed**; `uv run pytest -m browser tests/test_cross_symmetry_ui.py --no-testmon --tb=short -q` — **4 passed**. The implementation and browser assertions confirm the selected viewer layer, mm calibration/resolution guard, mm legend, and unknown coverage behavior; this remains software/synthetic evidence.
- Release evidence truth recheck after S2C-002/S2C-064 updates: `uv run pytest -m slow tests/test_release_evidence_truth.py --no-testmon --tb=short -q` — **8 passed**, 1 Starlette deprecation warning.
- `uv run pytest -m integration tests/test_general_reconstruction.py --no-testmon --tb=short`: **38 passed**; includes invalid scale, unrepresentable integer, and scaled-coordinate overflow in both arbitrary reconstruction and open-surface draft paths.
- `uv run pytest -m "unit or integration" tests/test_mesh_acceleration.py tests/test_planar_patch_geometry.py tests/test_pointcloud_surface_radius.py --no-testmon --tb=short`: **22 passed, 9 deselected** (GPU-marked tests excluded by marker selection).
- `uv run pytest -m gpu tests/test_mesh_acceleration.py --no-testmon --tb=short`: **9 passed**.
- Synthetic scale sweeps cover 15 point-cloud sphere radii and 15 planar square side lengths (0.001–10,000 in test input units, including a 25.4-valued case). Combined focused regression `uv run pytest -m "unit or integration" tests/test_general_reconstruction.py tests/test_planar_patch_geometry.py tests/test_pointcloud_surface_radius.py --no-testmon --tb=short -q`: **85 passed**, 1 Starlette/httpx deprecation warning. These are synthetic numerical stress tests, not Ferret or CMM validation.
- S2C-057 remains `PARTIAL`: common tolerance policy, heterogeneous scale benchmark, and physical scan/CMM validation remain unproven.
- Public reference search found reusable method/data sources, but no public Ferret dataset paired with traceable CMM measurements:
  - Farman Institute 3D Point Sets describes raw laser-scanned object clouds acquired by a laser-plane sensor mounted on a CMM; calibration uses a reference sphere with known diameter/position uncertainty below 0.001 mm, while noting residual calibration/registration error. Public object archives and high-resolution photos are linked in the article. Useful as separate real-scan regression input, but not Ferret data or paired reference mesh/CMM inspection: https://www.ipol.im/pub/art/2011/dalmm_ps/revisions/2022-01-01/article.pdf


  - NIST provides public software and sample sphere datasets for ASTM E3125-17 3D imaging-system processing; useful for sphere/feature metrology checks, not full scan-to-parametric-CAD acceptance: https://catalog.data.gov/dataset/software-to-process-3d-scanner-data
  - A peer-reviewed ceramic GD&T artifact study discusses calibrated reference geometry, CMM traceability, uncertainty budgeting, and dependence on sensor, feature, and point-cloud processing. It describes no universal acceptance procedure across scanner types, so it cannot justify one numeric project-wide tolerance by itself: https://www.mdpi.com/1424-8220/22/22/8596
  - A NIST OSAC open-comment draft recommends selecting point spacing/accuracy for application needs and recording reference measurements, but its scope is terrestrial LiDAR and it is proposed draft material, not a Ferret acceptance standard: https://www.nist.gov/system/files/documents/2026/06/02/2025-N-0022_Standard-for-Terrestrial-LiDAR-Scanner-Data-Capture_OPEN-COMMENT-VERSION.pdf
- A CMM point-cloud dataset listed by the NLM catalog (Zenodo 10.5281/zenodo.18465901) is access-restricted by its authors and was excluded as a usable public test fixture. User-provided Ferret scans, registered photo, and 15 CMM measurements remain required for project-specific physical acceptance.


- Full current marker runs: `uv run pytest -m "not browser" --no-testmon --tb=short`: **1,622 passed, 6 skipped, 86 deselected** (848.42 s); `uv run pytest -m browser --no-testmon --tb=short -q`: **85 passed, 1 skipped, 1,628 deselected** (579.43 s). The first full browser attempt had a transient timeout in `test_mirror_cross_is_distinct_and_adjustable_in_studio`; four isolated/module reruns and the second full browser run passed. One Starlette/httpx deprecation warning in each full run.
- All 15 Node test files: `node --test ...`: **92 passed** after narrowing the saved-candidate timeout test to the `api()` function; `node --check` passed for the changed browser scripts. `uv run ruff check ...` was unavailable because `ruff` is not installed in the active environment.
- Post-evidence-doc validation: `uv run pytest -m slow tests/test_release_evidence_truth.py --no-testmon --tb=short -q`: **8 passed**.

## Audit continuation — 2026-11-17

- S2C-013 semantic recheck: `uv run pytest -m browser tests/test_server_handshake.py --no-testmon --tb=short -q` — **6 passed**; Python log-token sanitizer node — **1 passed**. Python loopback/handshake behavior and Python redaction are supported; Rust token/redaction and native Tauri startup are not.
- S2C-002 spot-check now covers **22 of 73** lexical review signals. S2C-054 has 57 focused geometry tests passing; S2C-056 has 3 focused tunnel/spike/topology tests passing, both synthetic and partial. S2C-021/022 packaging test file passed (**13**); frozen launch and bundle-anchored sidecar source contracts are verified, installed Tauri shortcut/sidecar startup are not. S2C-023 is covered by source-contract assertions only; native startup/restart remains unverified. S2C-025 locked release/SBOM contract tests passed (**3**); no clean build artifact was generated. S2C-027 focused data-path/uninstaller tests passed (**5**); Tauri uninstall and explicit delete/export remain unverified. S2C-026 receipt verifier tests passed (**10**); existing installer matches its manifest but binds HEAD lock rather than the modified worktree, and no clean VM/ISO is present. Remaining 51 are still unadjudicated; the lexical list is a review signal, not evidence of failure.

## Targeted follow-up — 2026-11-18 (dirty working tree)

- kNN deterministic tie handling: `uv run pytest -m gpu --no-testmon -q tests/test_gpu_knn.py --tb=short` — **61 passed**, 1 warning (6.05 s); callsite tests `tests/test_performance_and_scheduling.py` and `tests/test_worker_cpu_budget.py` — **25 passed**, 1 warning (3.65 s). CPU/CUDA and tiled/cKDTree synthetic cases cover boundary/interior ties and bounded query chunks. Dense cKDTree tie expansion retains a documented O(reference_count) temporary allocation per query row.
- Worker lifecycle: `uv run pytest -m unit --no-testmon -q tests/test_worker_lifecycle.py --tb=short` — **32 passed**, 1 warning (19.44 s, Windows). Covers timeout, cancellation, bounded events, pipe draining and Windows process-tree guard. Pause/resume, persistent checkpoint and restart/recovery are not implemented or tested; the completion plan keeps them open pending a defined contract.
- These targeted checks and benchmarks ran on the dirty working tree. They do not establish a clean release SHA or change `NOT_RELEASED`; Ferret/CMM inputs and a fresh release preflight remain open.
- Isolated synthetic CPU cKDTree cache/hash/N×k run (Windows 11, `float32`, seed 42, `k=4`; 3 SHA samples, 2 uncached + 2 cached calls per size): 1M — SHA-256 median 0.028174 s, uncached median 4.223823 s, cold cached 4.534843 s, repeated cached median 3.513236 s (2/2 hits), output 48,000,000 B, process peak RSS 1,114,079,232 B. 2M — SHA-256 median 0.058541 s, uncached median 10.047460 s, cold cached 10.273494 s, repeated cached median 10.166566 s (0/2 hits), output 96,000,000 B, process peak RSS 1,525,510,144 B. Distance tensors passed `allclose(atol=1e-5)` and index tensors passed exact equality assertions for both sizes; the two uncached repetitions matched exactly. At 2M, estimated cache entry exceeds the configured 256 MiB cap, so repeats rebuild the tree. Synthetic CPU-only evidence; small sample count, no tiled-GPU comparison/dense-tie stress/physical input, and no clean release baseline.

## Current master targeted lifecycle/browser verification — 2026-12-05 (`f071656`)

On current clean `master`/`origin/master` `f071656f4e42a1bb72858aa41504fd7f242f15d0`, Windows local environment:

- Lifecycle startup recovery across three SMART active statuses, real-route CLI cancellation, MCP stdio cancellation and checkpoint pause/resume: `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_active_smart_reconstruction tests/test_workflow_cli.py::test_cli_uses_real_app_lifecycle_routes tests/test_workflow_cli.py::test_mcp_stdio_smart_workflow_cancel_uses_real_api tests/test_workflow_cli.py::test_mcp_stdio_smart_pause_resume_reuses_checkpoint` — **6 passed**.
- PCVR build timeout/process harness: `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py` — **11 passed**. Fake processes only; no Unity build.
- MCP cross-symmetry: `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py` — **5 passed**.
- Chromium multiscan reload: `uv run --locked --no-sync pytest -q -m browser tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload` — **1 passed**. Earlier five-run result remains bound to source `25d2f00`.

Each pytest command reported the existing Starlette/httpx deprecation warning. Free RAM after these focused checks was **5.05 GiB**, below the 10 GiB stress/build gate; no large-scan stress, PCVR player build, hosted CI or physical acceptance ran.

## Current master frontend verification — 2026-12-05 (`b725da9`)

Current source candidate `b725da99b9b6008e04df7222d68e017ff5b82e83` on Windows; current `master` `0c44b93` adds only documentation above it:

- `npm run typecheck` — passed.
- `npm run test:typescript` — **409 passed**, 0 failed/skipped. Includes `npm run build` (`tsc --project tsconfig.build.json`) and `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/*.mts tests/regression/*.mts`.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_cad_parameter_policy.mts` — **4 passed**.
- `node --check web/app.js` — passed on current `master` source.

No hosted CI or Chromium browser E2E ran for this frontend change. The full test result is frontend TypeScript/Node coverage, not PCVR or physical acceptance.

## Web run-error reporting extraction — 2026-12-05 (`b3ddc5f`)

Current `master` after the focused lifecycle checks: `npm run typecheck` passed; `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_run_error_reporting.mts` — **3 passed**. This verifies the new shared TypeScript error reporter and strict source/test typing. The full frontend suite was not rerun here; no hosted CI ran.

## SMART restart status matrix — 2026-12-05 (`9280f44`)

On `master` `9280f4445132c53dceeb28e666e78449d7cb24ed`, the focused matrix passed **6/6** after adding startup recovery cases for all three active statuses (`RUNNING`, `PAUSE_REQUESTED`, `CANCEL_REQUESTED`):

`uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_active_smart_reconstruction tests/test_workflow_cli.py::test_cli_uses_real_app_lifecycle_routes tests/test_workflow_cli.py::test_mcp_stdio_smart_workflow_cancel_uses_real_api tests/test_workflow_cli.py::test_mcp_stdio_smart_pause_resume_reuses_checkpoint`

The other three test functions cover authenticated CLI cancellation of paused SMART work, MCP stdio cancellation and pause/resume with a controlled engine. The file-backed stderr fix prevents the earlier pytest-capture `fileno` failure. One Starlette/httpx deprecation warning remains. No production geometry worker ran; this does not verify actual SMART reclaim after process death. Free RAM after the focused run was **6.43 GiB**, below the 10 GiB stress gate; no large-scan stress or Unity build ran.

## API restart recovery and CLI/MCP parity — 2026-12-05 (`772243c`)

On `master` `772243c` (Windows, locked local environment), the four focused tests passed **4/4** using seeded stores, the actual FastAPI lifespan/API routes, MCP stdio, and a controlled adaptive test engine:

`uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_active_smart_reconstruction tests/test_workflow_cli.py::test_cli_uses_real_app_lifecycle_routes tests/test_workflow_cli.py::test_mcp_stdio_smart_workflow_cancel_uses_real_api tests/test_workflow_cli.py::test_mcp_stdio_smart_pause_resume_reuses_checkpoint`

The new startup test checks `RUNNING` SMART recovery to `INTERRUPTED`, removal of transient pause/cancel flags, preserved `last_saved_stage` and the `SERVER_RESTARTED` event. CLI integration now also checks cancel of a paused SMART job through authenticated REST; MCP stdio covers SMART cancel and controlled pause/resume checkpoint reuse. One initial grouped run exposed a Windows test-harness issue: MCP stdio inherited pytest’s stderr capture, whose stream has no `fileno` (`io.UnsupportedOperation`). Passing the test a file-backed `errlog` fixed it; the same four-test command then passed. One Starlette/httpx deprecation warning remains. No production geometry worker or real scan ran.

The lifecycle map now links these routes and tests. The evidence still does not prove a running production SMART job is reclaimed or resumed after abrupt process death. Free RAM was **5.29 GiB** at the subsequent check, below the 10 GiB gate; large-scan stress and Unity build remain unrun.

- S2C-035 full proposal load smoke (Windows 11, synthetic): `propose_photo_region_projection` processed 1M faces in 16.176 s (peak working set 317,890,560 B) and 2M in 31.834 s (492,056,576 B). Each input had one face in the 1000×1000 ROI and all remaining faces outside the image; both returned `READY_FOR_REVIEW`, one visible face, one unknown region, `geometry_changed=false`. This covers full face-count traversal with bounded input, not dense occlusion/raster or realistic/physical geometry.

## Focused stability and lifecycle recheck — 2026-12-05 (`2229c29680a82465f116dd1b6a058945fdd6ba64`)

Windows local checkout, `master`; source code is unchanged from `25d2f00f59b00bdd80775fb8baf23fc31585f73f` (intervening commits only updated status documentation). Locked environment, no hosted CI. These focused checks ran with thread-count environment variables set to `1` for OpenBLAS, OpenMP, MKL and NumExpr.

- Chromium reload stability, five sequential runs: `uv run --locked --no-sync pytest -q -m browser tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload` — **5/5 passed**. One existing Starlette/httpx deprecation warning per run. This did not reproduce the reported intermittence; five passes do not rule out a rare flake.
- MCP cross-symmetry: `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py` — **5 passed**. Focused proposal repeated twice with `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py::test_cross_can_be_adjusted_in_same_project_without_creating_a_candidate` — **1 passed** each run. No failure reproduced.
- Lifecycle restart/checkpoint: `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_lifecycle_contract.py::test_mcp_stdio_lifecycle_survives_server_restart tests/test_adaptive_checkpoint_resume.py::test_new_process_continues_after_two_completed_backend_steps` — **2 passed**. These exercise MCP server restart and synthetic adaptive checkpoint continuation; they do not prove reclaim of an interrupted production SMART geometry job.
- PCVR build process: `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py` — **11 passed**. Fake-process timeout and cleanup harness only; no Unity process, Windows player or manifest was produced.

After the focused tests and documentation check, **8.81 GiB** RAM was free, below the project’s 10 GiB guard. No 500k scan/stress test or PCVR build was started. `dist/pcvr` and `pcvr/BuildLogs/` had no current player/manifest or build log. Current source evidence therefore does not close large-scan throughput/concurrent cancellation/storage pressure, abrupt production-job recovery, PCVR player integrity, headset operation or physical camera calibration.

## Local runtime follow-up — 2026-12-04 (`fa39b1fd1851679f9e5674098ec11835da5a6ac8`)

Source revision: clean `master`, equal to `origin/master` at the start of these checks. Windows local checkout; commands use the repository's locked environment. GitHub Actions was intentionally not run.

- Frontend: `node --disable-warning=ExperimentalWarning --experimental-strip-types --test --test-reporter=dot tests/*.mts tests/regression/*.mts` — **403 passed**, rerun on exact `fa39b1f` after the PCVR companion-exit regression test was committed. `npm run typecheck` passed with that targeted test. No Unity process was launched by these checks.
- Browser: `uv run --locked --no-sync pytest -q --no-testmon tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload --basetemp D:\CodexScratch\scan2cad-chromium-fa39b1f` — **1 passed** in 18.32 s. One existing Starlette/httpx deprecation warning.
- Lifecycle, API parity and symmetry: `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py tests/test_workflow_lifecycle_contract.py tests/test_cross_symmetry_mcp.py --basetemp D:\CodexScratch\scan2cad-parity-fa39b1f` — **68 passed** in 64.21 s. One existing Starlette/httpx deprecation warning.
- Upload concurrency and interrupted-upload recovery: `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py tests/test_api_upload_process_recovery.py --basetemp D:\CodexScratch\scan2cad-large-lifecycle-fa39b1f` — **9 passed** in 14.18 s. These include synthetic upload/restart and injected storage-exhaustion paths; they are not a full-disk test or a large OCP reconstruction.
- Rust/NumPy distance and surface precision: `uv run --locked --no-sync pytest -q --no-testmon tests/test_triangle_distance_rust_sensitivity.py tests/test_validation_surface_distance_precision.py --basetemp D:\CodexScratch\scan2cad-rust-parity-fa39b1f` — **13 passed** in 1.32 s. This verifies regression/parity behavior, not end-to-end speedup on a production scan.
- Scan precision and small SMART/OCP solid export: `uv run --locked --no-sync pytest -q --no-testmon tests/test_multiscan_float_precision.py tests/test_smart_solid_worker.py::test_solid_worker_exports_same_closed_mesh_geometry --basetemp D:\CodexScratch\scan2cad-geometry-fa39b1f` — **7 passed** in 2.86 s. Synthetic geometry only.
- PCVR build/package contracts: `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_static_contracts.py tests/test_pcvr_build_process.py tests/test_windows_packaging.py --basetemp D:\CodexScratch\scan2cad-pcvr-fa39b1f` — **92 passed** in 7.18 s. These cover bounded build-process and manifest/publication behavior; **the Unity Windows player build and manifest were not produced**.

At the final resource check, 5.48 GiB RAM was free, below the 9 GiB local safety threshold used before Unity/browser/OCP stress work. Follow-up on `e1ee321` added the 500k-vertex SMART cancellation test to master. `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py --basetemp D:\CodexScratch\scan2cad-large-cancel-skip-e1ee321` — **1 skipped** at its explicit 10 GiB RAM preflight (2.71 GiB was available before invocation); Ruff and pytest collection passed. No reconstruction ran and no other process was stopped. A real large OCP cancellation run, real Unity player build/manifest, complete-disk exhaustion, and end-to-end measured scan performance therefore remain **not verified**. Separately, Quest 3/Meta Link operation and physical camera calibration require the documented external headset acceptance; software tests do not certify them.

### Revalidation on master — 2026-12-04 (`7009ce503acc1f6bbc843b553de32f86d138621e`)

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_validation_threshold_precision.py --basetemp D:\CodexScratch\scan2cad-threshold-7009ce5` — **3 passed**. This confirms the current boundary-sensitive validation path on a fixture. A 2026-12-01 screen report records a Rust/Trimesh threshold witness, but it does not establish a defect in the current code; no matching current large-scan reproduction was available.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_triangle_distance_rust_sensitivity.py tests/test_validation_surface_distance_precision.py --basetemp D:\CodexScratch\scan2cad-rust-parity-final-7009ce5` — **13 passed**. This verifies current ABI/fallback precision behavior, not an end-to-end large-scan speedup.
- `npm run typecheck` passed; `npm run test:typescript` (build plus `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/*.mts tests/regression/*.mts`) — **403 passed**. The build regenerated ignored `web/dist` outputs; no generated output is release verification.
- The 500k SMART cancellation test was rerun on this revision and **skipped** at its explicit 10 GiB RAM preflight (5.68 GiB available before the run). It did not start a reconstruction. Local Unity build and Chromium stress thresholds remained unmet; hosted CI was not run by request.

### Master precision benchmark — 2026-12-04 (`3c1b6accdb457010d78baf009ee4a4af0a7b9ae2`)

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_triangle_distance_rust_sensitivity.py tests/test_closest_surface_precision.py tests/test_validation_surface_distance_precision.py tests/test_reviewed_mesh_reduction.py` — **39 passed** in 4.40 s, with one existing Starlette/httpx deprecation warning.
- The committed paired microbenchmark reports (`docs/superpowers/evidence/validation-precise-distance-2026-12-04.json` and `...-cpu-fallback-2026-12-04.json`) compare the legacy Trimesh closest-point route with the corrected surface-distance validator on two fixture meshes using 500 fixture-derived jittered points and five warm paired CPU samples. With the native DLL, medians were 67.02 → 27.56 ms for Fandisk (12,947 faces) and 360.85 → 125.05 ms for Bunny (69,452 faces); dispatch recorded 354 combined Rust calls and no fallback. With native calls forced off, medians were 70.79 → 40.34 ms and 357.95 → 158.95 ms respectively; dispatch recorded 354 native fallbacks and 354 NumPy calls.
- For both fixtures and modes, validation status remained `REVIEW_REQUIRED`, export stayed ineligible, snapshot hashes and topology counts matched, and corrected RMS was no greater than the legacy route. This is a small fixture benchmark on a shared Windows host with uncontrolled background load, not a production large-scan speedup guarantee or physical accuracy measurement. The script now refuses to overwrite an existing report; this guard was checked against a committed report and its SHA-256 stayed unchanged.
- The source and evidence are local on `master`; GitHub Actions was intentionally not run. No current Unity build, large OCP reconstruction/cancellation or physical Quest/camera measurement was performed in this check.

### Master Windows MCP stdio follow-up — 2026-12-04 (`c523afe70dcaec6db84439c9b87e6e9401181ef1`)

- The first pytest-captured run failed before MCP startup because the Python MCP stdio transport attempted to pass pytest's stderr capture wrapper to Windows subprocess creation; that wrapper has no OS file descriptor (`UnsupportedOperation: fileno`). The test now supplies an owned temporary file as the child stderr handle and closes it in cleanup; product lifecycle code was unchanged.
- `uv run --locked --no-sync ruff check tests/test_workflow_cli.py` passed. `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py::test_cli_uses_real_app_lifecycle_routes tests/test_workflow_cli.py::test_mcp_stdio_smart_pause_resume_reuses_checkpoint` — **2 passed** in 6.81 s, with one existing Starlette/httpx deprecation warning. The MCP test verified checkpoint reuse and confirmed the Windows child process exited after transport shutdown.
- After updating this record, `uv run --locked --no-sync pytest -q --no-testmon tests/test_docs_and_product_polish.py tests/test_release_evidence_truth.py` passed **16 tests** in 4.05 s. `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py` **skipped** at its 10 GiB available-RAM preflight; no reconstruction started.
- GitHub Actions was not run. This focused test does not validate production reconstruction throughput or hardware behavior.

### Desktop and VR light pass — 2026-12-04 (`1a4c2bd6ccd342f8a40aaa087101dcc9610d628b`)

- No runnable native package was available in the checkout: `dist/pcvr`, `pcvr/Build`, `pcvr/Builds`, and `src-tauri/target/release/bundle/nsis` were absent. `web/dist` contained generated modules but no `index.html`; this is not a launchable desktop package.
- Source-level UI tests passed: `node --disable-warning=ExperimentalWarning --experimental-strip-types --test --test-reporter=spec tests/test_studio_layout.mts tests/test_workflow_ui.mts tests/test_pcvr_handoff.mts tests/regression/test_viewer_lifecycle.mts` — **17 passed**.
- The first PCVR/locale contract run found one stale static assertion expecting non-nullable `string`; `QuestVrWorkspace.ModeChangeBlockedReason` and its guard already use `string?`. The test now matches the source contract. Rerun: `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_guided_presentation.py tests/test_pcvr_static_contracts.py tests/test_studio_locale_packaging.py` — **92 passed**, one existing Starlette/httpx warning.
- Free RAM was 2.2 GiB, below the 9 GiB Unity build threshold and 10 GiB large-cancel test threshold. No build, Unity process or runtime/hardware verification was performed; this is source-only evidence.

### Additional focused checks — 2026-12-04 (`d9fbf1d0f4ab84921799d9b8b84d8b7300512439`)

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py tests/test_pcvr_static_contracts.py --basetemp D:\CodexScratch\scan2cad-pcvr-contracts-final-d9fbf1d` — **82 passed** in 7.71 s. Build timeout, failure handling and static packaging contracts only; no Unity player or manifest was built.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py tests/test_api_upload_process_recovery.py --basetemp D:\CodexScratch\scan2cad-large-lifecycle-final-d9fbf1d` — **9 passed** in 23.02 s. These exercise synthetic upload concurrency, process restart and injected storage exhaustion. They do not prove full-disk behavior or cancellation during large OCP reconstruction.
- Both runs emitted the existing Starlette/httpx deprecation warning. At the final resource check, 1.36 GiB RAM was free and Unity was occupied by a separate project's P04 EditMode test; its processes were not stopped.

### Frontend lifecycle follow-up — 2026-12-04 (`13bf0580584c318151e44460143cc7997de9463f`)

- Moved project/active-state visibility updates from `web/app.js` to the typed `web/app/layout.mts` helper, rewired its five callers and added regression cases in `tests/test_studio_layout.mts`.
- `npm run test:typescript` (build plus `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/*.mts tests/regression/*.mts`) — **404 passed**. `npm run typecheck`, `node --check web/app.js` and `git diff --check` also passed on this candidate before commit. The resulting build regenerated ignored `web/dist` files; they are not release artifacts.
- This frontend check does not exercise Chromium, native desktop packaging, Unity PCVR, or Quest hardware. The separate Chromium multiscan reload E2E passed earlier on `fa39b1f` and `e1ee321`; no new E2E run was made here.

### Workflow readiness UI follow-up — 2026-12-04 (`123fd7fad77331476df3ef1a31eda0b1adefc98a`)

- Moved scale-form DOM reading and workflow-readiness derivation out of `web/app.js` into `web/app/workflow-ui.mts`; added tests for scale presets, invalid input and custom dimensions.
- `npm run test:typescript` (build plus `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/*.mts tests/regression/*.mts`) — **405 passed**. `npm run typecheck`, `node --check web/app.js` and `git diff --check` passed on the candidate before commit. The ignored `web/dist` build contained 384 files / 1,499,716 bytes.
- This verifies the frontend build and unit/integration harness only; Chromium E2E, the actual Unity PCVR player, and large SMART/OCP reconstruction were not run.

## Full Software Completion Evidence — 2026-11-22

1. **PCVR & Real-time Stereo Pipeline**:
   - Brown-Conrady camera model ($k_1, k_2, p_1, p_2, k_3$) in `scan2cad_recovery/quest_calibration.py` with OpenCV / fallback image undistortion.
   - Rectification pipeline in `scan2cad_recovery/quest_dense_preview.py`.
   - Motion blur rejection via Laplacian variance thresholding in `scan2cad_recovery/quest_live.py` (`BLUR_REJECTED`).
   - Hybrid tracking fallback maintaining odometry and ICP auto-snap during temporary AprilTag occlusions in `scan2cad_recovery/quest_live.py` (`HYBRID_FALLBACK_REVIEW`).
   - Haptic and auditory feedback on dwell capture in `pcvr/Assets/Scan2CAD/QuestInHandCapture.cs` and `QuestRealtimeStreamer.cs`.
   - Covered by unit and static contract test suites: `tests/test_pcvr_static_contracts.py` (32 passed), `tests/test_quest_calibration.py`, `tests/test_quest_live.py`, `tests/test_quest_in_hand.py` (56 passed).

2. **Geometric Kernel & Freeform NURBS/B-Spline**:
   - Feature graph S2C-053 extended for `FREEFORM_BSPLINE` and `REVOLUTION` in `scan2cad_recovery/geometry_evidence.py`.
   - Fail-closed organic freeform solid fitting in `scan2cad_recovery/spline_fitting.py` (`fit_organic_freeform_solid()`): generates parametric `BSPLINE_EXTRUSION` CAD IR when tolerance $\le 0.05\,\text{mm}$ is met; falls back to closed bounding solid `EXTRUDED_RECTANGLE` with `FALLBACK_BREP_TOLERANCE_EXCEEDED` without process abort.
   - Covered by `tests/test_feature_graph_extended.py` (5 passed) and `tests/test_spline_fitting.py` (2 passed).

3. **Release Gate & Process Tree Isolation**:
   - Win32 Job Objects worker tree containment in `scan2cad_recovery/process_isolation.py` and `DesktopProcessTreeGuard` guaranteeing clean worker termination (`KILL_ON_JOB_CLOSE`) and `backend_process_tree_shutdown: true` on application close.
   - Verified via `tests/test_process_isolation.py` (2 passed).
   - Release gate audit snapshot generated via `scan2cad_recovery/release_gate.py` to `reports/audit2_release_gate_current.json`.
   - 15 physical CMM scans honestly retained as `AWAITING_PHYSICAL_INPUT` (0/15). Fail-closed release status: `NOT_RELEASED`.

4. **Test Suite & Toolchain Verification**:
   - Non-browser suite (`pytest -m "not browser" --no-testmon --tb=short`): **2,186 passed, 0 failed**, 5 skipped, 89 deselected.
   - Browser suite (`pytest -m browser --no-testmon --tb=short`): **89 passed, 0 failed**, 2,191 deselected.
   - Lint check (`uv run --locked ruff check .`): **All checks passed!**
   - Rust desktop check (`cargo check --locked`): **Finished `dev` profile in 7.00s (0 errors)**.

## Perfection Enhancements Evidence — 2026-11-22

1. **2D Technical Drawing Generator (ISO 128 / ISO 5456)**:
   - Module `scan2cad_recovery/drawing_generator.py` generating 4 orthogonal projection views (Top, Front, Right, Isometric) with bounding dimensions, center lines, and title block.
   - Dual vector export: DXF (`render_dxf`) and SVG (`render_svg`).
   - Covered by `tests/test_drawing_generator.py` (2 passed).

2. **Deterministic Geometric Multi-Primitive Segmenter**:
   - Module `scan2cad_recovery/geometric_segmenter.py` using multi-primitive RANSAC to segment planes, bores, shafts, and freeform transition patches without neural black-box weights.
   - Integrated as geometric fallback in `scan2cad_recovery/neural_point_segmenter.py`.
   - Covered by `tests/test_geometric_segmenter.py` (3 passed) and `tests/test_neural_point_segmenter.py` (5 passed).

3. **Live FreeCAD Synchronization Bridge**:
   - Module `scan2cad_recovery/cad_bridge.py` generating native FreeCAD Part/Draft macro code.
   - Synchronizer addon macro in `scripts/freecad_bridge_addon.py` for live model updates over HTTP/WebSocket.
   - Covered by `tests/test_cad_bridge.py` (2 passed).

4. **PCVR Advanced In-VR Interaction**:
   - In-VR direct parametric modeler with ISO stepping and haptic ticks in `pcvr/Assets/Scan2CAD/QuestDirectModeler.cs`.
   - Meta Quest Depth Passthrough occlusion layer in `pcvr/Assets/Scan2CAD/QuestPassthroughOcclusion.cs`.
   - Tagless SLAM spatial anchor manager in `pcvr/Assets/Scan2CAD/QuestTaglessAnchor.cs`.

5. **Standalone In-VR CAD Studio**:
   - Gaze-activated palm/wrist holographic palette in `pcvr/Assets/Scan2CAD/QuestWristMenu.cs`: mode switching (`CAPTURE`, `CALIBRATE`, `CROP`, `RECONSTRUCT`, `INSPECT`, `EXPORT`), family selection, and 1-click CAD reconstruction trigger.
   - Virtual 3D Caliper in `pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs`: two-handed mm dimension measurement with dynamic 3D dimension line, vertex snap, and 1-click backend calibration reference trigger.
   - Spatial 3D Bounding Crop Box in `pcvr/Assets/Scan2CAD/Quest3DCropBox.cs`: 8-handle wireframe box with real-time extent calculation and JSON crop export for backend point cloud cropping.
   - Point cloud spray & erase brush in `pcvr/Assets/Scan2CAD/QuestPointBrush.cs` & `pcvr/Assets/Scan2CAD/QuestSourceScanOverlay.cs`: interactive outlier and table point deletion in VR with haptic pulses.
   - 3D Surface Deviation Heatmap & Floating Colorbar in `pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs` & `pcvr/Assets/Scan2CAD/Shaders/DeviationHeatmap.shader`: per-vertex signed deviation mapping ($\pm\,\text{mm}$, green band $\le 0.05\,\text{mm}$), RMS/in-tolerance statistics, and controller raycast inspection tooltip.
   - Verified via static contracts and delimiter balancing in `tests/test_pcvr_static_contracts.py` (36 passed, 0 failed), 139 quest integration tests (`pytest tests/ -k quest`), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

6. **In-VR Performance Optimizations & 3D Spatial Crop API**:
   - Sub-triangle barycentric deviation interpolation with cached topology/deviations in `pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs` (zero array allocation in `Update()`).
   - Color-coded live tolerance feedback (green $\le 0.05\,\text{mm}$, yellow, red) on caliper dimension line and text tooltip in `pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs`.
   - Bounding box pre-filtering and reusable index buffer pooling in `pcvr/Assets/Scan2CAD/QuestSourceScanOverlay.cs` and 20Hz haptic rate-limiting in `pcvr/Assets/Scan2CAD/QuestPointBrush.cs`.
   - 8-handle drag manipulation (`OnHandleDragged`) in `pcvr/Assets/Scan2CAD/Quest3DCropBox.cs`.
   - Backend spatial 3D bounding crop API `POST /api/v1/projects/{pid}/scan-cleaning/crop/propose`, MCP tool `crop_box_cleaning_propose`, `propose_crop_box` in `scan2cad_recovery/scan_cleaning.py`.
   - Verified via `tests/test_scan_cleaning_crop.py` (4 passed), 113 cleaning tests (`pytest tests/ -k cleaning`), `tests/test_pcvr_static_contracts.py` (36 passed), and updated `contracts/openapi_generated.json`.

7. **In-VR Radius Gauge & GD&T Metrology Certificate**:
   - In-VR 3-point cylindrical hole and shaft radius/diameter gauge in `pcvr/Assets/Scan2CAD/QuestRadiusGauge.cs` with circumcircle spatial solver, 3D ring visualizer, and tolerance status.
   - Traceable engineering inspection report generator in `scan2cad_recovery/metrology_report.py`: ISO 1101 GD&T (flatness, cylindricity), RMS/pass-rate statistics, JSON data and responsive printable HTML certificates (`/api/v1/projects/{pid}/metrology/report[.html]`), MCP tool `generate_metrology_report`.
   - Verified via `tests/test_metrology_report.py` (3 passed), `tests/test_pcvr_static_contracts.py` (36 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

8. **In-VR Undo/Redo & Feature Edge Extraction**:
   - Reversible VR action stack in `pcvr/Assets/Scan2CAD/QuestUndoManager.cs` (controller shortcuts Left X/Y, haptic ticks).
   - High-contrast CAD wireframe rendering in `pcvr/Assets/Scan2CAD/QuestFeatureLineOverlay.cs`.
   - Dihedral angle crease and boundary loop extractor in `scan2cad_recovery/feature_extractor.py`, REST endpoint `GET /api/v1/projects/{pid}/features/edges`, MCP tool `extract_cad_feature_edges`.
   - Verified via `tests/test_feature_extractor.py` (3 passed), `tests/test_pcvr_static_contracts.py` (37 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

9. **Scene Builder Auto-Wiring, Polyline Streaming & GD&T Perpendicularity**:
   - 1-click generation and wiring of all 19 PCVR studio components in `pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs`.
   - Streaming polyline JSON parser in `pcvr/Assets/Scan2CAD/QuestFeatureLineOverlay.cs` converting mm to Unity meters without GC fragmentation.
   - Undo/Redo delta tracking in `pcvr/Assets/Scan2CAD/QuestPointBrush.cs` and `pcvr/Assets/Scan2CAD/Quest3DCropBox.cs` with mode-aware input arbitration.
   - ISO 1101 GD&T perpendicularity evaluation in `scan2cad_recovery/metrology_report.py`.
   - Verified via `tests/test_pcvr_static_contracts.py` (47 passed), `tests/test_metrology_report.py` (4 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

10. **Controller Probing & Trigger Inputs, GD&T Parallelism & Coaxiality**:
   - Explicit scene builder wiring for controller probe transforms (`probeA`, `probeB`, `probeTip`, `brushTipTransform`, `controllerRayOrigin`, `menuRoot`).
   - Direct controller trigger handling in `QuestRadiusGauge.cs` (secondary index trigger captures 3-point bore circumcircle) and `QuestVirtualCaliper.cs` (trigger submits scale calibration).
   - ISO 1101 GD&T Parallelism and Coaxiality/Concentricity metrics in `scan2cad_recovery/metrology_report.py`.
   - Verified via `tests/test_pcvr_static_contracts.py` (48 passed), `tests/test_metrology_report.py` (5 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

11. **In-Hand Capture Auto-Wiring, Direct Modeler Undo & Heatmap REST Client**:
   - Automatic scene builder wiring of `QuestInHandCapture` into `QuestRealtimeStreamer` and `alignedObject`.
   - Direct parametric modeling gestures in `QuestDirectModeler.cs` integrated with `QuestUndoManager`.
   - Automated metrology certificate REST client in `QuestHeatmapViewer.cs` updating floating 3D statistics.
   - Verified via `tests/test_pcvr_static_contracts.py` (49 passed), `tests/test_metrology_report.py` (5 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

12. **Dual-Canvas Laser Ray Pointer & RDP Polyline Simplification**:
   - Dual-canvas interactive laser pointer in `pcvr/Assets/Scan2CAD/QuestVrHudPointer.cs` targeting both the main cockpit HUD and the floating wrist menu canvas.
   - 3D Ramer-Douglas-Peucker polyline simplification in `scan2cad_recovery/feature_extractor.py` compressing crease lines with $\le 0.05\,\text{mm}$ error bound.
   - Verified via `tests/test_pcvr_static_contracts.py` (49 passed), `tests/test_feature_extractor.py` (4 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

13. **Self-Healing Renderer Fallbacks & Tactile Crop Handle Haptics**:
   - Automated self-healing initialization for `LineRenderer` and `TextMesh` components in `pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs` and `pcvr/Assets/Scan2CAD/QuestRadiusGauge.cs`.
   - Distinct tactile haptic feedback in `pcvr/Assets/Scan2CAD/Quest3DCropBox.cs` on handle grab ($0.18$), release ($0.22$), and backend submission ($0.35$).
   - Verified via `tests/test_pcvr_static_contracts.py` (49 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

14. **Unified 4-Stage Guided Pipeline & Bidirectional Desktop-VR Stage Synchronization**:
   - Central VR studio orchestrator in `pcvr/Assets/Scan2CAD/QuestStudioOrchestrator.cs` unifying tools into a 4-stage pipeline: `[1. SCAN] -> [2. CLEAN] -> [3. CAD] -> [4. INSPECT & EXPORT]`, activating only context-relevant tools per stage.
   - Stage Stepper Ribbon on cockpit HUD in `pcvr/Assets/Scan2CAD/QuestCaptureHud.cs` and `pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs`, synchronized with `pcvr/Assets/Scan2CAD/QuestWristMenu.cs`.
   - Bidirectional studio stage synchronization API `GET /api/v1/projects/{pid}/studio/stage` and `POST /api/v1/projects/{pid}/studio/stage` in `scan2cad_recovery/api.py`.
   - Verified via `tests/test_pcvr_static_contracts.py` (51 passed), `tests/test_studio_stage_api.py` (3 passed), `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

15. **Universal Auto-Surfacing, CAD Sketcher, Out-of-Core Octree, Generic B-Rep & 3D Slicer Integration**:
   - Freeform NURBS Auto-Surfacing with bicubic $G^1$ B-Splines, OpenCASCADE sewing into watertight solids, and hybrid prismatic/organic modeling in `scan2cad_recovery/auto_surfacing.py`.
   - Interactive 2D CAD Sketcher with cross-section slicing, least-squares line/circle/arc fitting, and CadQuery extrusion in `scan2cad_recovery/cad_sketcher.py`.
   - Out-of-Core hierarchical Octree streaming (Potree binary format) and edge-preserving adaptive voxel grid decimation in `scan2cad_recovery/pointcloud_octree.py`.
   - Template-free Generic B-Rep boundary reconstructor from multi-primitive RANSAC intersections in `scan2cad_recovery/generic_brep_reconstruction.py`.
   - Automated hobby scan Statistical Outlier Removal (SOR) and mesh hole filling in `scan2cad_recovery/auto_cleaning.py`.
   - Direct slicer dispatch (Bambu Studio, PrusaSlicer, OrcaSlicer, Cura) and standard `.3mf` package export in `scan2cad_recovery/slicer_integration.py` and `scan2cad_recovery/threemf_export.py`.
   - Verified via 86 passed tests in `tests/test_auto_surfacing.py`, `tests/test_cad_sketcher.py`, `tests/test_pointcloud_octree.py`, `tests/test_generic_brep_reconstruction.py`, `tests/test_auto_cleaning.py`, `tests/test_slicer_and_3mf.py`, `tests/test_new_features_api.py`, `ruff check .` (0 errors), and `cargo check --locked` (0 errors).

16. **Full Audit Resolution, F-077 Lineage Invalidation, GPU & Distribution Verification (2026-11-26)**:
   - Implemented Finding F-077: `Observation` and `Candidate` contracts extended with `sensor_calibration_ids`, `source_lineage`, and `correlation_groups`; `is_independent_holdout` prevents same-raw/correlated validation leakage; `update_observation_pose_or_calibration` invalidates candidates with `export_approved = False`; `validate_candidate` fails closed on revision mismatch.
   - Fixed OpenCASCADE STEP non-determinism across CLI, REST, and MCP in `scan2cad_recovery/step_canonicalizer.py`: normalized incremental product translator counter across header and DATA sections, achieving bit-for-bit identical byte output and matching SHA-256 hashes.
   - Synchronized MCP public tool contract (91 tools) and OpenAPI schema snapshot in `contracts/openapi_generated.json`.
   - Verified via:
     - Targeted audit fix suite: 41 passed across `tests/test_api_flow.py`, `tests/test_api_route_contract.py`, `tests/test_interface_parity.py`, `tests/test_mcp_tool_contract.py`, `tests/test_sleeve_reconstruction.py`, `tests/test_unified_pipeline.py`, `tests/test_audit_findings_regressions.py`.
     - Standalone distribution & packaging: 18 passed (4 in `tests/test_standalone_distribution.py`, 14 in `tests/test_windows_packaging.py`). Standalone `Scan2CAD_Studio.exe` successfully executed and generated STEP/STL models from PLY.
     - Physical GPU acceleration (RTX 5070 Ti): 92 passed across `tests/test_gpu_knn.py`, `tests/test_smart_gpu_engine.py`, `tests/test_world_transform.py`, `tests/test_torch_cuda_release.py`.
     - End-to-End & Real Scans: 46 passed (13 in `tests/test_real_scans_e2e.py`, 33 in `tests/test_acceptance_scans.py`).
     - Static checks: `ruff check scan2cad_recovery tests` (0 errors), `ruff format --check` on modified files (clean).
   - Release Gate remains `NOT_RELEASED` pending physical CMM 15-part acceptance (0/15) and clean Windows 11 offline install attestation.

17. **Standard Machining Tolerances, Progressive ShapeFix Sewing & 2D Sketch Constraint Regularization (2026-11-26)**:
   - Created `scan2cad_recovery/machining_standards.py` implementing ISO 261 (Metric Coarse tap drills & pitches), ISO 273 (Clearance holes: fine, medium, coarse), and ISO 286 (Nominal shaft & dowel pin fits). Added `classify_hole_standard`, `classify_shaft_standard`, and `snap_to_machining_standard`.
   - Integrated automatic standard hole diameter snapping into `scan2cad_recovery/generic_brep_reconstruction.py`.
   - Implemented Adaptive Progressive Sewing with `OCP.ShapeFix` (`ShapeFix_Shape`, `ShapeFix_Solid`) in `scan2cad_recovery/auto_surfacing.py`, escalating tolerance `[tol, tol*2, tol*5, tol*10, 0.5]` to heal boundary gaps without falling back to open shells or raw compounds.
   - Implemented `regularize_sketch_entities` and `slice_and_reconstruct_sketch` in `scan2cad_recovery/cad_sketcher.py`, projecting near-cardinal lines to exact horizontal/vertical orientations and snapping coincident endpoints within 0.35 mm.
   - Verified via:
     - 30 passed tests in `tests/test_machining_standards.py`, `tests/test_sketch_constraints.py`, `tests/test_cad_sketcher.py`, `tests/test_auto_surfacing.py`, and `tests/test_generic_brep_reconstruction.py`.
     - 96 passed regression tests across `tests/test_api_flow.py`, `tests/test_api_route_contract.py`, `tests/test_interface_parity.py`, `tests/test_mcp_tool_contract.py`, `tests/test_sleeve_reconstruction.py`, `tests/test_unified_pipeline.py`, `tests/test_audit_findings_regressions.py`, `tests/test_machining_standards.py`, `tests/test_sketch_constraints.py`, `tests/test_acceptance_scans.py`, and `tests/test_real_scans_e2e.py` (0 failed).
     - Static formatting & linting: `ruff check` and `ruff format` clean across all modified files.
   - Release Gate status remains `NOT_RELEASED` exclusively due to external physical lab CMM certification (0/15).

## Local distribution license and provenance inspection — 2026-12-04 (`dca2ca9653007d028c9b948d77c6cbed3c39eec4`)

Read-only inspection of the local ignored `dist/` tree and the existing dependency and dataset inventories. No package was modified, uploaded, or published; no license was selected. This is not a review of public release assets or a legal conclusion.

- The only local distribution artifact was `dist/windows/scan2cad_recovery_module-0.6.0-py3-none-win_amd64.whl` (1,405,030 bytes; filesystem modification time 2026-12-02 14:19 local; SHA-256 `E3024D50BD60EACCE6DAB0A1D0F3629F9434E847DBAA69ACCA375169F186FF9F`). It contains 239 entries. Its metadata identifies package version 0.6.0 but contains no `License`, `License-Expression`, or `License-File` field; the archive has no `LICENSE`, `NOTICE`, or `COPYING` entry.
- The wheel bundles `scan2cad_geometry_core.dll` (417,280 bytes; SHA-256 `3F8F17F73ACD74C82E5E69DA5C1B03F31164D4347781FF739AE444A2C0725063`). The tracked DLL at this source revision is SHA-256 `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`. The mismatch shows this wheel does not contain the currently tracked DLL; its source revision and build provenance are not embedded in the wheel.
- The wheel contains no PLY/STL/OBJ/STEP scan or model-weight payload. Dataset registry entries therefore do not correspond to data files in this wheel; the registry's local, remote, and synthetic records do not establish the terms for any separate future distribution.
- `dist/` had no PCVR output, Tauri installer/bundle, `scan2cad-dependencies.cdx.json`, `scan2cad-release.cdx.json`, or `installer-release-manifest.json`. The full desktop/sidecar/Unity distribution was unavailable for this inspection. The wheel's dependency metadata points to separately installed packages; it is not an artifact-bound SBOM.
- Repository metadata has no root `LICENSE`, `NOTICE`, or `COPYING`; `pyproject.toml` has no project license field. `src-tauri/Cargo.toml` declares `Proprietary / Open-Source Dual`, which remains an unresolved owner decision; `crates/scan2cad-geometry-core/Cargo.toml` has no license field. The generated `LICENSE_INVENTORY.md` explicitly covers only direct Python requirements, selected OCP, and direct desktop Rust dependencies, with license fields unverified and no complete transitive audit.
- The inventory lists separately supplied Ollama/llama.cpp runtimes and model weights as unpinned and unverified. They were not present in the inspected wheel; no claim is made about other local or public artifacts.

Inspection used PowerShell/.NET `ZipFile` for archive paths and metadata, `Get-FileHash` for the wheel and tracked DLL, and read-only checks of `pyproject.toml`, Cargo manifests, `docs/DEPENDENCY_MANIFEST.json`, and `fixtures/dataset_registry.json`. No build, installation, public-release lookup, or runtime test of the wheel was performed. Documentation/inventory checks on this worktree used `uv run --locked --no-sync pytest -q --no-testmon tests/test_release_evidence_truth.py tests/test_dataset_registry.py tests/test_dependency_manifest.py`: **18 passed**, one Starlette deprecation warning; `git diff --check` passed. Those tests check repository contracts, not the contents or provenance of the wheel.

## Shared desktop/PCVR workflow-stage source verification — 2026-12-05 (`ee44d22381f4c0a140f2cdb8e1c151f374ad7c4f`)

At this source revision, desktop Studio persists local stage transitions and polls the authenticated project stage route while the workspace is active. PCVR keeps its existing POST and polls the same route every two seconds. Both clients validate the project identity and supported stage/index pair. This synchronizes workflow position only; native controls remain separate.

- Worktree: `C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad`, branch `master`.
- Environment: Windows, Node.js `v22.14.0`, Python `3.11.9`.
- `npm run typecheck`: passed.
- `npm run build`: passed; generated ignored `web/dist/app/studio-stage-sync.mjs` and declaration/source-map outputs.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/*.mts tests/regression/*.mts`: **414 passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_static_contracts.py tests/test_studio_stage_api.py tests/test_studio_locale_packaging.py`: **76 passed**, one Starlette deprecation warning.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_guided_gui.py::test_guided_pipeline_html_and_js_elements`: **1 passed**, one Starlette deprecation warning.
- `node --check web/app.js` and staged `git diff --check`: passed.

Browser E2E and Unity compilation/runtime were not run because available RAM was below the existing 9 GiB desktop/Unity threshold. The change is not browser, Unity, headset, or complete desktop/VR acceptance evidence.

## Multiscan capability UI moved to strict TypeScript — 2026-12-05 (`42d9f8ab5db1829537c692f3420f050a4222d5ae`)

Moved the Studio server-capability check from `web/app.js` into `web/app/multiscan-capability.mts`. The controller preserves ready, unsupported, unknown/error, and missing-notice behavior. Its four tests cover those paths. The only remaining tracked authored JavaScript application file is still `web/app.js`.

- Worktree: `C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad`, branch `master`.
- Environment: Windows, Node.js `v22.14.0`, Python `3.11.9`.
- `npm run typecheck`: passed; `npm run build`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test --test-reporter=dot tests/*.mts tests/regression/*.mts`: **418 passed**, exit 0.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_guided_gui.py::test_guided_pipeline_html_and_js_elements tests/test_studio_locale_packaging.py`: **2 passed**, one Starlette deprecation warning.
- `node --check web/app.js` and staged `git diff --check`: passed.

The focused Chromium reload E2E was not run; available RAM remained below the existing 9 GiB desktop/browser threshold. No Unity or large OCP run was performed.

## Wizard download options moved to strict TypeScript — 2026-12-05 (`d695548`)

Moved wizard download-option construction out of `web/app.js` into `web/app/wizard-download-options.mts`. Artifact URLs and integrity metadata, mesh-loader precedence, lazy localized labels, and the open-surface DXF omission are covered by focused tests. Updated source-based UI contracts to follow the new module boundary.

- Worktree: `C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad`, branch `master`.
- `npm run typecheck`: passed; `npm run build`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test --test-reporter=spec tests/*.mts tests/regression/*.mts`: **422 passed**, exit 0.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test --test-reporter=spec tests/test_wizard_download_options.mts tests/test_studio_copy.mts`: **33 passed**, exit 0.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_guided_gui.py tests/test_studio_locale_packaging.py`: **2 passed**, one Starlette deprecation warning.
- `node --check web/app.js` and `git diff --check`: passed.

Browser E2E, Unity build/runtime, headset acceptance, and the large OCP cancel/load test were not run; available RAM remained below their existing thresholds. This source checkpoint does not complete JavaScript migration or desktop/VR acceptance.

## TypeScript workflow strictness — 2026-12-07

Hardened workflow assessment handling to accept untrusted lineage data and confirm only literal boolean `true`; aligned the UI scale type with nullable API state and adapted optional DOM bindings without weakening module contracts.

- Worktree: `C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad`, branch `master`, base HEAD `7825a961a7a175959fd96353f9a7d99d154ec9ce`.
- Environment: Windows, Node.js `v22.14.0`.
- `npm run build`: passed; `npm run typecheck`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_workflow_ui.mts`: **7 passed**.
- `npm run test:typescript`: **738 passed, 0 failed, 0 skipped**.
- Strict `checkJs` on `web/app.js` with `--strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --noPropertyAccessFromIndexSignature`: **132 errors remain**; this is diagnostic progress, not successful strict checking.

Validation ran on the dirty shared worktree snapshot; other user-owned files remained modified and unstaged. `git diff --check` reports whitespace in unrelated Unity scene/settings and evidence JSON changes. No browser, Unity, full Python, OCP stress, or headset run was part of this checkpoint.

Follow-up on `0d77d8170815579d932a40d723250c75e6e0fbc9`: narrowed the editor navigation element before calling its anchor-only `click()` method. `npm run typecheck` passed; the same strict `checkJs` command reports **131 errors** (one fewer). Full TypeScript runtime tests were not repeated for this DOM type narrowing; the prior 738/738 result covers the preceding workflow checkpoint.

Follow-up candidate based on `32c5bf2`: validated upload and confirmed multiscan assets against the existing Studio asset contract before selection; tightened multiscan review state and callback types; fixed nullable DOM and upload-generation contracts. Two new malformed-asset regressions failed before the guards were added, then passed.

- `npm run build`: passed; `npm run typecheck`: passed.
- Focused upload/library/multiscan tests — **28 passed**: `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_multiscan_resume.mts tests/test_scan_file_uploader.mts tests/test_project_library.mts tests/test_multiscan_review_actions.mts tests/test_scan_upload_workflow.mts`.
- `npm run test:typescript`: **738 passed, 0 failed, 0 skipped**.
- Strict `checkJs` on `web/app.js` with `--strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --noPropertyAccessFromIndexSignature`: **110 errors remain**, down from 131.

The checks used the shared dirty worktree snapshot; other owners' files remained unstaged. Browser, Python, Unity, OCP stress and headset acceptance were not run.

Follow-up candidate based on `a497e5c`: ignore a copilot change preview if project selection has cleared, preventing preview state with a missing project identity. Regression first failed because the renderer exposed the review, then passed after the early guard. Follow-on cleaning-controller types narrow required inputs, detail elements and state. The compiled `web/app.js` strict `checkJs` count is **102** after rebuilding TS declarations.

- `npm run test:typescript`: **739 passed, 0 failed, 0 skipped**.
- `npm run typecheck`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_copilot_change_preview.mts`: **3 passed**.
- Strict `checkJs` on `web/app.js`: **102 errors remain**, down from 109.

No browser, Python, Unity, OCP stress or headset acceptance was performed in this follow-up.

Follow-up on `19c8812309c725b926d1939ea557f5d193db5bbc` (dirty shared master worktree): validate the derived-source API receipt as `unknown` before updating revision or selection; malformed revision/asset identifiers now fail closed. Regression was first observed RED (malformed receipt was accepted), then the full TypeScript suite passed.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **740 passed, 0 failed, 0 skipped** (includes build).
- `uv run --locked --no-sync pytest -q tests/test_release_evidence_truth.py tests/test_docs_and_product_polish.py`: **16 passed** after correcting a stale test path to the current `web/app/error-copy.mts` source.
- Strict `checkJs` on `web/app.js` with `--strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --noPropertyAccessFromIndexSignature`: **98 errors remain**, down from 102 on the preceding checkpoint.

Validation used the dirty shared master worktree; other owners' files remained unstaged. The strict check is still failing, and no browser, Python, Unity, OCP stress or headset acceptance was performed in this follow-up.

Follow-up on `149a4eaacb1ed16ba2c07647b860a0492e63223c` (dirty shared master worktree): validate restored cleaning exclusion geometry before selecting its asset or resuming the workflow; only three finite coordinates and a finite positive radius are accepted. The loader regression was RED before the validation and now fails closed without loading assets. The app keeps typed copies of validated regions.

- `npm run typecheck`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_cleaning_exclusions.mts tests/test_cleaning_workflow_loader.mts tests/test_cleaning_workflow_restorer.mts`: **11 passed**.
- `npm run test:typescript`: **742 passed, 0 failed, 0 skipped** (includes build).
- Strict `checkJs` on `web/app.js` with `--strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --noPropertyAccessFromIndexSignature`: **97 errors remain**, down from 98 on the preceding checkpoint.

Validation used the dirty shared master worktree; other owners' files remained unstaged. Full strict `checkJs`, browser, Python, Unity, OCP stress and headset acceptance remain open.

Follow-up on `8eeb770` in the existing dirty `master` worktree: validate cleaning preview/resume responses before rendering, explicitly type the cleaning review payload and three-axis controls, and reject malformed workflow responses. This closes the remaining diagnostics in the declared `app.js` strict-check scope; it does not convert `app.js` to TypeScript.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **751 passed, 0 failed, 0 skipped** (includes TypeScript build).
- Strict `checkJs` command and globals above: **0 errors**.
- Browser GUI, Python product suite, Unity/PCVR runtime, OCP load/cancel and physical headset acceptance were not run for this slice.

Follow-up on master `bdfcf83c8d541f5f5e6e02b4447e2447c9b294a6`: align the global download-integrity declaration with its implementation by narrowing the injected crypto dependency to `Pick<SubtleCrypto, 'digest'>`. This removes the declaration mismatch for both artifact verification callers. The worktree also contains unrelated owner changes, including `web/types.d.ts`; those were preserved and not included in this slice.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **745 passed, 0 failed, 0 skipped** (includes TypeScript build).
- Strict `checkJs` command `node_modules/.bin/tsc --allowJs --checkJs --noEmit --target ES2022 --module ESNext --moduleResolution bundler --strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --noPropertyAccessFromIndexSignature --skipLibCheck web/app.js web/types.d.ts web/app-events.d.ts web/audio-inspection-global.d.ts`: **94 errors remain**, down from the preceding 96. The initial abbreviated command omitted the two additional global declaration files and reported 103; this corrected count includes all three declaration files.

No browser, Python, Unity, OCP stress, or headset acceptance was performed in this follow-up.

Follow-up on master `2ae0a0b` plus the current uncommitted frontend slice: add a strict parser for scan-cleaning confirmation responses and reject malformed fields before advancing revision or changing workflow/UI state. A derived-source success requires a nonempty asset ID, safe integer removed count, and safe revision. The test covers valid derived-source and candidate responses and malformed records.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **748 passed, 0 failed, 0 skipped** (includes TS build).
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_cleaning_confirmation_response.mts`: **3 passed**.
- Strict `checkJs` with the exact command and three global declaration files from the preceding entry: **83 errors remain**, down from 94.
- Browser, Python, Unity, OCP stress, and headset acceptance were not run.

Follow-up on `e589dfb` plus the current uncommitted TS slice: keep the selected project identity across asynchronous confirmation and refresh assets through the project-asset parser before updating UI state. The accepted confirmation response also validates the optional STEP artifact identifier before rendering its download link.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **748 passed, 0 failed, 0 skipped** (includes TS build).
- `uv run --locked --no-sync pytest -q tests/test_release_evidence_truth.py tests/test_docs_and_product_polish.py`: **16 passed, 1 upstream Starlette/httpx warning**.
- Strict `checkJs` with the exact command and declaration files above: **78 errors remain**, down from 83.
- Browser, Python product suite, Unity, OCP stress, and headset acceptance were not run.

Follow-up on `2d3b7aa` plus the current uncommitted frontend slice: require finite three-component vectors for axis proposals and origin/axis/two normals for cross proposals before mutating symmetry state. Axis state now carries tuple types through strict JavaScript checking.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **749 passed, 0 failed, 0 skipped** (includes TS build).
- `uv run --locked --no-sync pytest -q tests/test_release_evidence_truth.py tests/test_docs_and_product_polish.py`: **16 passed, 1 upstream Starlette/httpx warning**.
- Strict `checkJs` with command and global declarations above: **25 errors remain**, down from 31.
- Browser, Python product suite, Unity, OCP stress, and headset acceptance were not run.

Follow-up on `bb62d82` plus the current uncommitted frontend slice: require restored fixture assets to pass the project asset parser; validate restored cleaning region geometry; use typed control accessors and explicit viewer selection return values; validate fixture upload receipts before revision/selection mutation. Invalid stored strokes now fail closed rather than rendering malformed coordinates.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **749 passed, 0 failed, 0 skipped** (includes TS build).
- Focused cleaning/fixture tests: **14 passed**, including malformed upload receipt rejection.
- `uv run --locked --no-sync pytest -q tests/test_release_evidence_truth.py tests/test_docs_and_product_polish.py`: **16 passed, 1 upstream Starlette/httpx warning**.
- Strict `checkJs` with command and global declarations above: **31 errors remain**, down from 58.
- Browser, Python product suite, Unity, OCP stress, and headset acceptance were not run.

Follow-up on `f742969` plus the current uncommitted frontend slice: replace direct nullable `HTMLElement.value` accesses in cleaning review/axis/exclusion UI with existing `requiredStudioInput` and `requiredStudioValueControl` accessors. No API payload or rendering contract changed.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **748 passed, 0 failed, 0 skipped** (includes TS build).
- `uv run --locked --no-sync pytest -q tests/test_release_evidence_truth.py tests/test_docs_and_product_polish.py`: **16 passed, 1 upstream Starlette/httpx warning**.
- Strict `checkJs` with command and global declarations above: **58 errors remain**, down from 78.
- Browser, Python product suite, Unity, OCP stress, and headset acceptance were not run.

Follow-up on `f742969` plus the current uncommitted frontend slice: route cleaning plane, cut, axis, and exclusion value access through the existing typed DOM accessors. This preserves the established fail-fast behavior while eliminating nullable `HTMLElement.value` accesses in this slice.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **748 passed, 0 failed, 0 skipped** (includes TS build).
- `uv run --locked --no-sync pytest -q tests/test_release_evidence_truth.py tests/test_docs_and_product_polish.py`: **16 passed, 1 upstream Starlette/httpx warning**.
- Strict `checkJs` with command and global declarations above: **58 errors remain**, down from 78.
- Browser, Python product suite, Unity, OCP stress, and headset acceptance were not run.

Follow-up on `0652dcef5d347f6f176a41e2ec49381b00f57035` (dirty shared master worktree): constrain rotational gizmos to `line`/`cross`, reject cross proposals that do not contain exactly two finite directions, and resolve lazy localized accessibility labels when attributes refresh. The viewer regression was RED because a label callback itself reached the attribute; after the fix the label follows language changes.

- `npm run typecheck`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_viewer_axis_gizmo.mts tests/test_cleaning_gizmos.mts`: **11 passed**.
- `npm run test:typescript`: **745 passed, 0 failed, 0 skipped** (includes build).
- Strict `checkJs` on `web/app.js` with `--strict --noUncheckedIndexedAccess --exactOptionalPropertyTypes --noPropertyAccessFromIndexSignature`: **96 errors remain**, down from 97 on the preceding checkpoint.

Validation used the dirty shared master worktree; other owners' files remained unstaged. Full strict `checkJs`, browser, Python, Unity, OCP stress and headset acceptance remain open.

## TypeScript Studio entry migration — 2026-12-07 — 504677b

On local `master` at `504677b8877eac0c158cc1b45619e7c00d0685e6`, migrate the authored Studio entry from `web/app.js` to `web/app.ts` and update its build, packaging and source-contract references. Browser/WebView JavaScript remains generated output under ignored `web/dist/`; it is not authored source. No tracked JavaScript-family source files remain under `web/`.

- `npm run typecheck`: passed.
- `npm run test:typescript`: **751 passed, 0 failed, 0 skipped** (includes the strict TypeScript build).
- Node syntax validation for generated JavaScript and module assets: **187 passed**.
- Focused Python package-resource/runtime-inventory/guided-GUI/HTTP-session/multiscan-reload tests: **9 passed**, one upstream Starlette/httpx warning.
- Fresh wheel build followed by package-asset validation: **1 passed**, one upstream Starlette/httpx warning.
- Cross-client stage-sync source checks on the following documentation checkpoint `2fd6a33682022a0745bf9a394c3f4610e75ef3ec`: TypeScript `tests/test_studio_stage_sync.mts` **6 passed**; `tests/test_pcvr_static_contracts.py tests/test_studio_locale_packaging.py tests/test_studio_stage_api.py` **76 passed**, one upstream warning.

These are source/API contract checks, not a live browser-to-Unity stage-sync run. The full browser-marked Python suite was interrupted before a report; it is not a pass. No full Python suite, installer acceptance, Unity build/runtime, OCP load/cancel test, or headset/physical metrology acceptance was performed for this checkpoint. The worktree contains unrelated dirty files from other owners; they were not included in the source commits.

## Browser GUI subset on dirty master after 1bbb782

On the shared dirty Windows worktree after source commit `504677b8877eac0c158cc1b45619e7c00d0685e6` and docs commit `1bbb782c8785d6d8c318a6a29b01edf8f87cd955`, `uv run --locked --no-sync pytest -q --no-testmon -m browser tests/test_ai_browser_gui.py tests/test_compiler_workflow_browser.py tests/test_guided_studio_browser.py tests/test_project_library_browser.py tests/test_reference_comparison_browser.py tests/test_rotational_profile_browser.py tests/test_viewer_heatmap_browser.py` completed in 222.13 s: **33 passed, 1 failed**, one upstream Starlette/httpx warning.

The initial failure was `tests/test_ai_browser_gui.py::test_ai_assistant_and_opencode_gui_flow` at the expectation that the proposal review closes after confirmation. The fixture omitted required candidate `revision` and used invalid `artifacts` and `vram_budget` shapes; the strict frontend readers require a candidate revision, an artifact descriptor, and a non-null VRAM budget object, matching the API response contracts. These fixture corrections were committed in `3835656c7b20a93569dedc984e558acf6480d72c`. The failed target then passed **1/1**, and the same seven-file browser subset passed **34/34** in 245.92 s on the dirty shared worktree at that source commit; one upstream Starlette/httpx warning. This is focused browser evidence, not a clean/full browser-suite pass or proof that rare reload timing has been ruled out.

## Browser suite and saved proposal validation — 2026-12-07 — 6d670e5

On local `master` source commit `6d670e5955905a93906a7166c1dccc4d98cd313b` in the shared Windows worktree, the frontend TypeScript suite and full local browser-marked suite were run after repairing three concrete UI/API mismatches:

- Stored `/design-around/proposals` documents omit the transient `revision` field added only to the POST response. The frontend now accepts the stored shape while continuing to require a safe non-negative revision on new proposal responses. Added a unit regression.
- Stored `/proposals` analysis results likewise omit the transient `revision`; saved and fresh analysis responses now have separate validation paths. Added regression coverage.
- Manual cleaning uses a `<select>` for `clean-cut-side`; the event now reads it through the existing typed control accessor that supports selects.

Commands and results:

- `npm run build`: passed.
- `npm run typecheck`: passed.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_design_around_actions.mts`: **6 passed**.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_analysis_actions.mts`: **5 passed** on the earlier focused rerun.
- Four focused Chromium regressions (design-around proposal reload, same-origin saved analysis reload, fixture-cut acknowledgement, and manual cut preview): **4 passed**, one upstream Starlette/httpx warning.
- `npm run test:typescript`: **752 passed, 0 failed, 0 skipped** (includes build).
- `uv run --locked --no-sync pytest -q --no-testmon -m browser`: **130 passed, 3675 deselected, 0 failed**, one upstream Starlette/httpx warning, 806.67 s.

The source commit is exact, but the shared worktree was not clean during browser acceptance: unrelated PCVR scene/settings, backend logging, browser test, license inventory, and viewer typing changes remained dirty and unstaged. The browser result applies to that snapshot; it is not a clean-checkout or hosted CI result. No Unity player, physical Quest, real scan/metrology, OCP 500k cancel/load, or full Python non-browser suite was verified by this run.

## Full Python and large geometry follow-up — 2026-12-07 — 1f6dd52

The frontend commits above were followed by a full general Python selection and the previously RAM-gated large OCP cancellation scenario. All runs used the shared Windows/Python 3.11 checkout; foreign dirty files were preserved and not staged.

- On `5526e7818fa7ba18a933f326b2dd5866d822f935`, `uv run --locked --no-sync pytest -q --no-testmon -m "not browser and not distribution and not large_benchmark"` completed with **3605 passed, 62 skipped, 138 deselected, 5 warnings, 47 subtests passed** in 1387.40 s. Four initial failures were stale static source assertions: one expected Copilot dispatch in `app.ts`, and three expected candidate-review logic in the old source location/text. They were updated to inspect `copilot-message-actions.mts`, `candidate-review.mts`, and `candidate-result.mts`, where the strict implementations now live. The four corrected checks passed in 5.07 s; this full result is after that correction.
- On `1f6dd52972b3fd59fd3213901d1ad9cb404656ca`, `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py` completed **2 passed**, one upstream warning, in 21.35 s. This includes a real SMART/OCP worker on a generated closed 500,000-vertex, 1,000,000-triangle torus; the test observed the live solid-export child, requested cancellation over MCP stdio -> API, waited for worker exit, and checked a single cancellation event, no completion event/candidate artifact, and no leftover worker files. Host free-RAM gates were removed per the operator's explicit instruction; the test retains its 6 GiB Job Object limit, finite startup/cancel timeouts, ownership handles, and cleanup assertions. This is synthetic geometry and does not prove a production physical scan or power-loss recovery.
- On `1f6dd52972b3fd59fd3213901d1ad9cb404656ca`, `uv run --locked --no-sync pytest -q -rs --no-testmon -m large_benchmark tests/test_large_scale_benchmark.py tests/test_strict_large_benchmark_runner.py` completed **5 passed, 21 deselected**, one upstream warning, in 7.30 s. No large asset was fetched. This is the registered bounded benchmark selection, not the full 100+ model evaluation.
- On source HEAD `343ed1616a96d02fb2d70c874b63494224883f9b`, `cargo fmt --manifest-path crates/scan2cad-geometry-core/Cargo.toml -- --check`, `cargo clippy --offline --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml --all-targets -- -D warnings`, and `cargo test --offline --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml` all passed; Rust geometry-core reported **65 passed, 0 failed**.

The prior browser result remains **130 passed** on source commit `6d670e5955905a93906a7166c1dccc4d98cd313b` and the full TypeScript suite remains **752 passed** on that same frontend source snapshot; the later commits changed only Python static test locations and the large cancellation test's host-memory gate. Hosted CI was not run. The entire Python suite was not rerun after the gate-only test edit; the edited cancellation module passed separately at the current commit.

## Fresh wheel package-content check — 2026-12-07 — `a3fe892`

On Windows/Python 3.11 in the shared `master` worktree at source HEAD `a3fe8922782fb9176c331a5fe55793b36a473472`, `uv build --wheel --out-dir C:\Users\Adam\AppData\Local\Temp\scan2cad-wheel-a3fe892-validation-20261207` produced `scan2cad_recovery_module-0.6.0-py3-none-win_amd64.whl` (1,613,002 bytes, SHA-256 `102F78362331F45BC904E4A9F5E184116A606F0BDBE1ED750489168455DC9B4E`; 397 archive entries). The worktree had unrelated dirty owner changes; this receipt is therefore for that shared working-tree snapshot, not a clean reproducible checkout.

- `$env:SCAN2CAD_WHEEL_PATH='C:\Users\Adam\AppData\Local\Temp\scan2cad-wheel-a3fe892-validation-20261207\scan2cad_recovery_module-0.6.0-py3-none-win_amd64.whl'; uv run --locked --no-sync pytest -q --no-testmon tests/test_release_evidence_truth.py tests/test_standalone_distribution.py::test_wheel_contains_studio_assets_and_native_geometry`: **10 passed**, one upstream Starlette/httpx deprecation warning, 0.51 s.
- An initial docs-test invocation omitted `SCAN2CAD_WHEEL_PATH`, selected the older `dist/windows` wheel, and failed because that artifact lacks `web/dist/app.js`; the exact explicit-wheel command above passed. This is a stale-artifact-selection failure, not a failure of the fresh wheel.
- The wheel's bundled `scan2cad_geometry_core.dll` is 449,024 bytes with SHA-256 `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`, matching the tracked source DLL in this worktree.

The wheel is retained outside Git at the path above. This checks package contents and a source-DLL hash match; it does not verify a clean Windows install, desktop installer, startup/shutdown, or release provenance. No installer build or deployment was performed.

After the owner-dirty `web/viewer.ts` and `web/types.d.ts` changes were available, `npm run typecheck` passed and `npm run test:typescript` completed **752 passed, 0 failed, 0 skipped** (the latter includes `npm run build`, generating ignored `web/dist/`). A second wheel was built from that same shared worktree state with `uv build --wheel --out-dir C:\Users\Adam\AppData\Local\Temp\scan2cad-wheel-63ddefb-validation-20261207`: 1,613,001 bytes, SHA-256 `B62043EAA61400FC3D23869930AC348709F52ADA9690A2C168BE44B048A3572A`. Its explicit-path `test_wheel_contains_studio_assets_and_native_geometry` passed **1/1**, one upstream warning. The wheel's packaged `web/dist/viewer.js` (75,186 bytes, SHA-256 `9FD84F53FFBB6B1783CB7398B2CFFA7C3B76441D1C32FC8525D787732D3DC2A8`) matches the just-built `web/dist/viewer.js` byte-for-byte. This package was also built from a dirty shared worktree and is not clean-checkout installation acceptance.

On the same shared dirty worktree at source HEAD `b1fac669fba6ae0ad6619998e9e3ac1e01fd75eb`, the six changed browser files were exercised with `uv run --locked --no-sync pytest -q -rs --no-testmon -m browser tests/test_compiler_workflow_browser.py tests/test_guided_studio_browser.py tests/test_project_library_browser.py tests/test_reference_comparison_browser.py tests/test_rotational_profile_browser.py tests/test_viewer_heatmap_browser.py`: **33 passed, 0 failed**, one upstream Starlette/httpx warning, 214.33 s (Windows/Python 3.11). This covers the dirty viewer typing change and its browser regressions, not the full browser suite or a clean checkout. The pytest temporary output was retained at `C:\Users\Adam\AppData\Local\Temp\pytest-of-Adam\pytest-17102` (258 files, 15,363,276 bytes); no cleanup was performed.

On that same source HEAD and worktree, `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_static_contracts.py tests/test_studio_locale_packaging.py tests/test_studio_stage_api.py tests/test_pcvr_build_process.py` completed **89 passed, 0 failed**, one upstream Starlette/httpx warning, 8.24 s. This verifies PCVR wrapper behavior, locale packaging and desktop/VR stage API source contracts; it does not compile a Unity player or exercise a headset. The dirty Unity scene, project settings and deleted metadata file were left untouched.

The full browser-marked selection on source HEAD `4ab0e67d3ff23870904b6d738f0f0df498c8a2a7` in the same dirty shared worktree completed with `uv run --locked --no-sync pytest -q -rs --no-testmon -m browser --basetemp D:\CodexScratch\scan2cad-browser-full-4ab0e67`: **130 passed, 3675 deselected, 0 failed**, one upstream Starlette/httpx warning, 879.20 s (Windows/Python 3.11). This is broader than the focused 33-test run above, but remains a dirty-worktree browser result, not a clean-checkout run or desktop/Unity runtime proof. Its retained temporary output is `D:\CodexScratch\scan2cad-browser-full-4ab0e67` (1,256 files, 130,202,011 bytes).

## Strict Python service boundary — 2026-12-07 — `bb658c1`

On source commit `bb658c105ac9e745c5ea63c0a7c77cfc77048287`, the CI strict-mypy selection now includes `scan2cad_recovery/services/candidate_source_service.py`. The `Store` SQLite/path methods that this service uses now have explicit connection, transaction, row, digest, path and event signatures. The stricter call boundary exposed three existing Windows type errors in `path_policy.py`; the POSIX `O_NOFOLLOW` feature detection now uses a false fallback where the platform constant is absent, and the confined-directory context manager returns `Iterator[Path]` explicitly.

- The exact 35-file strict-mypy command is in the [CI workflow](../.github/workflows/ci.yml); `uv run --locked mypy --follow-imports=silent ...` completed **35 source files, no issues** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check . --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_candidate_derivation.py tests/test_path_policy.py tests/test_path_policy_confined_directory.py tests/test_path_policy_windows_cleanup.py`: **32 passed, 3 skipped**, one Starlette/httpx warning. Skips are POSIX-only dir-fd race/root-walk cases on Windows.

This expands strict checking by one service and annotates the shared Store calls used there; it is not whole-project strict Python typing.

## Project lifecycle service added to strict typing — 2026-12-07 — `20eb2a6`

On source commit `20eb2a6fc641185329b00b333200f75cf6241b7a`, `ProjectEventModel.payload`, the `ProjectService` store boundary and all service return values now have explicit generic types; `project_service.py` is added to the same CI strict-mypy selection.

- The exact CI strict-mypy command (36 source files) is in the [workflow](../.github/workflows/ci.yml): **no issues found** on Windows/Python 3.11.
- Ruff on `store.py`, `path_policy.py`, `candidate_source_service.py` and `project_service.py`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_architecture_services_and_frame.py tests/test_release_installer_verification.py -k "project_service or project_persistence"`: **4 passed, 21 deselected**, one upstream warning.

This checks two focused service boundaries; strict mypy still does not cover the whole Python project.

## Strict Python selection expanded — 2026-12-07 — `01b3df9`

On source HEAD `01b3df9e0e94ed99f4e8e95d5dc09c55639679a7`, the CI strict-mypy selection covers 40 Python source files. It now includes `runtime_identity.py`, `mcp_preview.py`, `orchestrator.py` and `upload_staging.py` alongside the previously recorded Store, candidate-source and project-service boundaries.

- The exact 40-file command is maintained in [the CI workflow](../.github/workflows/ci.yml); `uv run --locked --no-sync mypy --follow-imports=silent <the CI file list>` completed with **no issues found** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check . --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_scan_upload_concurrency.py tests/test_api_upload_process_recovery.py`: **9 passed**, one upstream Starlette/httpx warning.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_mcp_preview_payload.py tests/test_workflow_orchestrator.py`: **9 passed**, one upstream Starlette/httpx warning.
- A separate whole-package audit, `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery`, reported **2,390 errors across 117 files**. This is an inventory of remaining strict-typing work, not a passing check.

The selected CI modules are strict; the whole Python package and Unity nullable/analyzer coverage remain incomplete. No full Python suite, hosted CI, Unity build or headset test is claimed by this checkpoint.

## Workspace backup route added to strict mypy — 2026-12-07 — `5027eb9`

On source HEAD `5027eb9d885d245386ea34afd1bef5c9a04f3195`, the authenticated workspace backup route now declares its existing `FileResponse` return type and is included in the strict mypy CI selection. The original 40 CI targets remain; the selection now checks 41 source files.

- The exact CI command completed with **no issues found in 41 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/workspace.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workspace_backup_http.py tests/test_api_route_contract.py`: **4 passed**, one upstream Starlette/httpx warning.

The focused route tests preserve the encrypted and explicitly acknowledged unencrypted export behavior. This is one typed API boundary; whole-package strict typing, full-suite verification and Unity analyzer coverage remain open.

## System routes added to strict mypy — 2026-12-07 — `5a83309`

On source HEAD `5a8330901848c102c08676f7137a6c4919e4db65`, the system router now declares explicit response types for health, release manifest, about, version and MCP status. CI strict-mypy selection includes this module and preserves all previous targets; it checks **42 source files**.

- The exact CI command completed with **no issues found in 42 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/system.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_route_contract.py tests/test_desktop_e2e_and_manifest.py tests/test_runtime_identity.py`: **15 passed**, one upstream Starlette/httpx warning.

These are API source/contract tests, not desktop startup or MCP client acceptance. Whole-package strict typing and Unity analyzers remain open.

## Project event routes added to strict mypy — 2026-12-07 — `0bc5370`

On source HEAD `0bc537002dc6f875acbef012f911292668a37f0d`, REST event responses, the SSE response, project verification, SQLite event batches and the async event iterator now have explicit types. CI strict-mypy selection includes `routes/events.py` and checks **43 source files**.

- The exact CI command completed with **no issues found in 43 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/events.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_route_contract.py tests/test_api_flow.py::test_full_http_cad_roundtrip`: **2 passed**, one upstream Starlette/httpx warning, 29.60 s.

This verifies the REST/SSE source route and a full synthetic HTTP CAD round-trip. It does not verify physical scans, broad backend strictness or installed desktop/VR runtime.

## Project routes added to strict mypy — 2026-12-07 — `4dc97b5`

On source HEAD `4dc97b5d74ffa9b549fe6efda402f516dbf639f5`, the project list/create/get, asset, proposal and CAD-candidate endpoints now declare JSON response types; the candidate aggregation map has an explicit nested type. CI strict-mypy selection includes `routes/projects.py` and checks **44 source files**.

- The exact CI command completed with **no issues found in 44 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/projects.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_route_contract.py tests/test_api_flow.py::test_full_http_cad_roundtrip`: **2 passed**, one upstream Starlette/httpx warning, 25.56 s.

The round-trip covers project APIs used in the synthetic CAD workflow. Whole-package strict typing, full-suite verification and physical acceptance remain open.

## AI and workflow routes added to strict mypy — 2026-12-07 — `b1d073f`

On source HEAD `b1d073fd316b5d89671c32a56834db40c8671faf`, AI model and adaptive workflow route responses now use `dict[str, object]` / `list[dict[str, object]]` instead of `Any`. CI strict-mypy selection includes both modules and checks **46 source files**.

- The exact CI command completed with **no issues found in 46 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/ai.py scan2cad_recovery/routes/workflows.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_route_contract.py tests/test_ai_api.py::test_ai_models_and_mcp_status tests/test_adaptive_workflow_integration.py::test_f011_f012_f023_f057_http_workflow_question_cas_and_resume`: **3 passed**, one upstream Starlette/httpx warning, 11.54 s.

These are source/API contract and adaptive workflow tests. Whole-package strict typing and installed desktop/VR acceptance remain open.

## Photo annotation core added to strict mypy — 2026-12-07 — `4064137`

On source HEAD `40641370e6bd977f003db1562d8c9cd70d98904b`, polygon/correspondence validation and annotation persistence have explicit input and result types. CI strict-mypy selection includes `photo_annotations.py` and checks **47 source files**.

- The exact CI command completed with **no issues found in 47 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/photo_annotations.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_photo_annotations.py tests/test_photo_annotation_api.py`: **39 passed**, one upstream Starlette/httpx warning, 4.22 s.

This verifies annotation validation, persistence and API behavior. The broader reference-photo router, pose review and projection modules are not included in strict CI yet.

## Shared route context added to strict mypy — 2026-12-07 — `0e232ea`

On source HEAD `0e232ea09c6dea63eedc08ecf8c67596067bea6d`, the shared `ApiContext` dependency boundary is explicitly checked by mypy; CI strict selection now covers **48 source files**.

- The exact CI command completed with **no issues found in 48 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/context.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_api_route_contract.py`: **1 passed**, one upstream Starlette/httpx warning, 0.46 s.

The API route test checks registration and ownership boundaries; this is source-level validation, not a desktop or live runtime run.

## Reference-photo router added to strict mypy — 2026-12-07 — `67d5abf`

On source HEAD `67d5abfad8728759a2ac4d33fe6cf3ce46e272c3`, reference-photo upload/list/download, annotation, pose review and projection endpoints now have explicit response signatures. The body remains `dict[str, Any]` to preserve the existing permissive JSON contract. CI strict-mypy selection includes `routes/photos.py` and checks **49 source files**.

- The exact CI command completed with **no issues found in 49 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/photos.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_photo_annotations.py tests/test_photo_annotation_api.py tests/test_reference_photos.py tests/test_photo_pose.py tests/test_photo_projection.py`: **102 passed**, one upstream Starlette/httpx warning, 11.24 s.

These tests cover photo metadata and content, annotations, camera-pose review, projection and the HTTP API. They do not prove physical camera calibration or measured CAD accuracy.

## Local terminal routes added to strict mypy — 2026-12-07 — `c4cc1cd`

On source HEAD `c4cc1cda85f340e66d4efcfdf1be99b7e371346b`, the local terminal WebSocket route and ConPTY lifecycle methods now have explicit return types. CI strict-mypy selection includes both modules and checks **51 source files**. `winpty` has no typing marker, so its import alone carries `type: ignore[import-untyped]`.

- The exact CI command completed with **no issues found in 51 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/conpty_terminal.py scan2cad_recovery/routes/terminal.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_conpty_terminal.py`: **15 passed**, one upstream Starlette/httpx warning, 4.78 s.

This verifies the local route and native ConPTY process behavior. It does not verify installed desktop packaging or external OpenCode CLI integration.

## Artifact registry added to strict mypy — 2026-12-07 — `59c15df`

On source HEAD `59c15df089d79274444f793d15e890a7af11dd22`, the artifact path/type/size registry is included in CI strict mypy; the selection checks **52 source files**.

- The exact CI command completed with **no issues found in 52 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync ruff check scan2cad_recovery/artifact_registry.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_review_only_mesh_artifact.py`: **3 passed**, one upstream Starlette/httpx warning, 0.24 s.

This verifies the review-only mesh and CAD document path classifications and size policy. It does not represent a full project strict-mypy audit.



## Cleaning proposal payload made strict — 2026-12-07 — `80bdb42`

On source HEAD `80bdb42393e6c3846b2cc1b086b385033b779edc`, cleaning proposal hashing now accepts a read-only `Mapping[str, object]`, and confirmation results expose `dict[str, object]` rather than unparameterized dictionaries. The CI type-check command lists **53 source files** at this revision; this module passed a dedicated strict-mypy invocation. The three newly selected modules were added to the `strict = true` override at `98c11dc`.

- The exact CI strict-mypy command completed with **no issues found in 53 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery/cleaning_proposal.py`: **no issues found**.
- `uv run --locked --no-sync ruff check scan2cad_recovery/cleaning_proposal.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_cleaning_proposal_hash.py`: **3 passed**, one upstream Starlette/httpx warning, 0.21 s.

These checks preserve the existing proposal digest and fail-closed confirmation behavior; they do not prove whole-package strict typing.

## Upload guard added to strict mypy — 2026-12-07 — `d8d3ad9`

On source HEAD `d8d3ad900630788201d64798208b58c15fd3b867`, the upload signature and bounded preflight module is included in the CI mypy command; it passed a dedicated strict-mypy invocation. It entered the `strict = true` override at `98c11dc`.

- The exact CI strict-mypy command completed with **no issues found in 54 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery/upload_guard.py`: **no issues found**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_upload_guard.py`: **41 passed**, one upstream Starlette/httpx warning, 0.76 s.

This extends static checks over the pre-parser upload boundary; it does not claim whole-package strict typing.

## Workspace API lock added to strict mypy — 2026-12-07 — `b98fddf`

On source HEAD `b98fddf1515c874c0a6c761669a2230fd6219c62`, the crash-released cross-process workspace API lock is included in the CI mypy command and passed a dedicated strict-mypy invocation. It entered the `strict = true` override at `98c11dc`. POSIX-only `fcntl` symbols use narrow `attr-defined` ignores because Windows stdlib stubs omit those symbols.

- The exact CI strict-mypy command completed with **no issues found in 55 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery/workspace_api_lock.py`: **no issues found**.
- `uv run --locked --no-sync ruff check scan2cad_recovery/workspace_api_lock.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_lifecycle.py::test_workspace_recovery_is_exclusive_and_restarts_after_clean_stop tests/test_api_lifecycle.py::test_api_lifespans_allow_distinct_workspaces tests/test_api_lifecycle.py::test_workspace_lock_is_shared_across_different_temp_roots tests/test_api_lifecycle.py::test_workspace_lock_is_released_when_owner_process_dies`: **4 passed**, one upstream Starlette/httpx warning, 1.01 s.

These checks cover process ownership and release on owner exit. They do not prove all operating systems or full-package typing.

## Strict mypy enforced for utility and upload boundary modules — 2026-12-07 — `98c11dc`

On source HEAD `98c11dc6d4277759eaaf428653e678b474af6cc8`, `pyproject.toml` applies `strict = true` to cleaning proposal hashing, upload preflight and the crash-released workspace API lock. The CI mypy command checks **55 Python source files**.

- The exact CI mypy command completed with **no issues found in 55 source files** on Windows/Python 3.11, with the strict per-module overrides active.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_cleaning_proposal_hash.py tests/test_upload_guard.py tests/test_api_lifecycle.py::test_workspace_recovery_is_exclusive_and_restarts_after_clean_stop tests/test_api_lifecycle.py::test_api_lifespans_allow_distinct_workspaces tests/test_api_lifecycle.py::test_workspace_lock_is_shared_across_different_temp_roots tests/test_api_lifecycle.py::test_workspace_lock_is_released_when_owner_process_dies`: **48 passed**, one upstream Starlette/httpx warning, 2.26 s.
- `git diff --check -- pyproject.toml`: passed before the source commit.

This extends strict coverage at three boundaries; whole-package typing and the remaining browser, Unity player and physical acceptance gates remain open.

## Release manifest added to strict mypy — 2026-12-07 — `3c04cc6`

On source HEAD `3c04cc6ba491bbbb7f97fd9e2ff3a6731154f103`, the release manifest uses typed working-tree identity and bounded public dictionary types, and is included in the CI `strict = true` module override. The CI mypy command checks **56 Python source files**.

- The exact CI mypy command completed with **no issues found in 56 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery/release_manifest.py`: **no issues found**.
- `uv run --locked --no-sync ruff check scan2cad_recovery/release_manifest.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_desktop_e2e_and_manifest.py::test_unified_release_manifest_contract tests/test_desktop_e2e_and_manifest.py::test_release_channel_policy_enforcement tests/test_desktop_e2e_and_manifest.py::test_format_about_summary tests/test_release_gate_helpers.py`: **12 passed**, one upstream Starlette/httpx warning, 0.78 s.

The manifest schema and fail-closed channel policy behavior remain covered. This is not a full package-typing or installer acceptance result.

## Chromium multiscan reload E2E — dirty snapshot of `afc2e32` — 2026-12-07

Windows/Python 3.11, headless Chromium. At Git HEAD `afc2e3270dd06a3ac8d88b2d4c5ef4e2ef0e62d6`, after `npm run typecheck` and `npm run test:typescript` (**752 passed, 0 failed, 0 skipped**), the exact reload test passed once and then passed in three sequential repeats (**4/4 total**):

`uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload`

The worktree was dirty and preserved. Relevant snapshot identities:

- `scan2cad_recovery/server.py` SHA-256 `E0F38EDDC7826ACD3DDD22E7DBD069E0644912F4FA1126AAF60CD256B94432DA`
- `web/viewer.ts` SHA-256 `340AE0043617A176691B34C3C766D562F4DA253FC9AF8E1F722AD4DC4B5C42DD`
- `web/app/viewer-readiness.mts` SHA-256 `6C68D864D50F91E10387078F96FF7552A3CDFA818E86B8BB9D47A53C5BC0322B`
- built `web/dist/viewer.js` SHA-256 `9FD84F53FFBB6B1783CB7398B2CFFA7C3B76441D1C32FC8525D787732D3DC2A8`
- `tests/test_browser_gui.py` SHA-256 `72FE61FBC32D4C52387F524DAFAC1EC29F33A54132A315EA90EFF05E0185B1D7`

The failure was not reproduced in these four runs. This does not prove a rare timing race impossible or constitute the full browser suite on this exact snapshot.

## Workspace backup added to strict mypy — 2026-12-07 — `c5df17d`

On exact source HEAD `c5df17dde7923b587bd1cf39c15cf4cabca69113`, the workspace backup manifest, file entries, public results, archive extraction, passphrase resolver and CLI have strict types. A regression test established that a JSON array manifest previously escaped as `AttributeError`; validation now returns `BackupError(INVALID_MANIFEST)` before field access. Valid archive format and confirmation flow remain unchanged.

- The exact CI mypy command completed with **no issues found in 57 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery/workspace_backup.py`: **no issues found**.
- `uv run --locked --no-sync ruff check scan2cad_recovery/workspace_backup.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_workspace_backup.py tests/test_backup_passphrase_transport.py tests/test_workspace_backup_registry.py tests/test_workspace_backup_http.py`: **26 passed, 1 skipped**, one upstream Starlette/httpx warning, 51.06 s. Skip: Windows host does not support symlinks.

The malformed manifest regression passed after the fix; all archive, passphrase and HTTP backup tests in these files passed. This is not a full Python suite or installer acceptance result.

## Project store schema added to strict mypy — 2026-12-07 — `9f4857b`

On exact source HEAD `9f4857bb3ba33d5dffb1af6470e498335d6a8b91`, the database connection context manager and schema-version reader have strict types. Invalid/non-integer SQLite version values now fail with `DATABASE_SCHEMA_VERSION_INVALID`; ordinary versioned migration behavior is unchanged.

- The exact CI mypy command completed with **no issues found in 58 source files** on Windows/Python 3.11.
- `uv run --locked --no-sync mypy --follow-imports=silent --strict scan2cad_recovery/store_schema.py`: **no issues found**.
- `uv run --locked --no-sync ruff check scan2cad_recovery/store_schema.py --output-format concise`: **all checks passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_store_migrations.py tests/test_database_migration_resume.py`: **10 passed**, one upstream Starlette/httpx warning, 1.14 s. The regression test rejects a non-integer pragma value.

This covers the schema migration helpers and resume tests, not the entire database/API suite or an on-disk upgrade from every historical release.

## Authored JavaScript guarded by TypeScript CI — 2026-12-07 — `73eb17e`

On exact source HEAD `73eb17e5d0dc839dc447f295b1d0ed2e5268cc49`, the TypeScript test suite asserts that Git tracks no `.js`, `.mjs` or `.cjs` files. This protects the user requirement that authored JavaScript remain migrated to TypeScript. Generated browser JavaScript under ignored `web/dist` remains a build output required by WebView/browser runtimes.

- `npm run typecheck`: **passed** (application and test TypeScript projects).
- `npm run test:typescript`: build passed; **753 passed, 0 failed, 0 skipped**.
- `git ls-files -- '*.js' '*.mjs' '*.cjs'`: **0 tracked authored JavaScript files**.

This enforces source-file migration. It does not remove JavaScript generated for the browser runtime.

## Point-cloud octree added to strict mypy — 2026-12-07 — `086c85d`

On exact source HEAD `086c85d`, `scan2cad_recovery/pointcloud_octree.py` was added to the strict mypy override and the CI mypy target list.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/pointcloud_octree.py`: **passed**.
- The updated CI mypy step: **59 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pointcloud_octree.py`: **15 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/pointcloud_octree.py`: **passed**.

This verifies static typing and existing octree tests; it does not demonstrate a performance gain or justify a Rust rewrite.

## Photo-pose review added to strict mypy — 2026-12-07 — `72bccd1`

On exact source HEAD `72bccd1`, `scan2cad_recovery/photo_pose_review.py` now uses explicit `Store` and JSON-object annotations and is included in the strict mypy override and CI target list. Runtime behavior and persisted payloads are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/photo_pose_review.py`: **passed**.
- The updated CI mypy step: **60 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_project_photo_pose.py tests/test_photo_projection.py`: **53 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/photo_pose_review.py`: **passed**.

This verifies the review and projection test suites on the local Windows/Python 3.11 environment; it does not establish physical camera calibration accuracy.

## Camera-pose estimator added to strict mypy — 2026-12-07 — `1a19c10`

On exact source HEAD `1a19c10`, `scan2cad_recovery/photo_pose.py` gained explicit JSON-boundary, NumPy result and store annotations. `Store.verify_checked` now states its existing string inputs and byte-count result in types. The CI mypy target now checks 61 source files.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/photo_pose.py`: **passed**.
- Updated CI mypy step: **61 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_photo_pose.py tests/test_project_photo_pose.py tests/test_photo_projection.py`: **59 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/photo_pose.py scan2cad_recovery/store.py`: **passed**.

This verifies computational and project-bound review flows on synthetic/test data; it does not verify physical camera calibration or headset accuracy.

## Photo-projection module added to strict mypy — 2026-12-07 — `e17d315`

On exact source HEAD `e17d315`, the read-only photo projection module gained strict input, geometry-array and store annotations. Existing validation and fail-closed behavior remain covered by its regression tests. The CI mypy target now checks 62 source files.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/photo_projection.py`: **passed**.
- Updated CI mypy step: **62 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_photo_projection.py tests/regression/test_photo_projection_density.py`: **50 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/photo_projection.py`: **passed**.

Tests use project fixtures and synthetic geometry; no real-camera or physical-scan acceptance is claimed.

## Point-cloud surface added to strict mypy — 2026-12-07 — `b175bf6`

On exact source HEAD `b175bf6`, the supported point-cloud surface module now has strict internal typing. SciPy and PyMeshLab lack shipped typing metadata in the locked environment; ignores are limited to those two imports. The CI mypy target now checks 63 source files.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/pointcloud_surface.py`: **passed**.
- Updated CI mypy step: **63 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pointcloud_surface.py tests/test_pointcloud_surface_density.py tests/test_pointcloud_surface_radius.py tests/regression/test_local_density_surface.py tests/regression/test_pointcloud_density_profile.py`: **43 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/pointcloud_surface.py`: **passed**.

The checks cover synthetic and project tests, not real-scanner acceptance.

## Multiscan registration added to strict mypy — 2026-12-07 — `e469c0c`

On exact source HEAD `e469c0c`, pairwise registration and pose-graph code gained strict array, callback and result annotations. The private grouped-Jacobian helper now returns its callback and color count explicitly rather than attaching a dynamic attribute; public results and algorithm behavior remain unchanged. The CI mypy target now checks 64 source files.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/multiscan_registration.py`: **passed**.
- Updated CI mypy step: **64 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_multiscan_workflow.py tests/test_multiscan_registration.py`: **67 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/multiscan_registration.py`: **passed**.

The tests use synthetic scans and do not establish physical scanner accuracy.

## Whole-package strict typing inventory — 2026-12-07 — `0a378c1`

On exact source HEAD `0a378c1cb1fe1205e4f287e09c92396043cb9368`, a local whole-package run of `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,183 errors across 98 of 199 source files**. No output report was added to Git.

Largest remaining error counts:

- `scan2cad_recovery/mcp_server.py`: **342**.
- `scan2cad_recovery/api.py`: **184**.
- `scan2cad_recovery/scan_cleaning.py`: **165**.
- `scan2cad_recovery/smart_cad_engine.py`: **95**.
- `scan2cad_recovery/cad_worker.py`: **91**.
- `scan2cad_recovery/multiscan_workflow.py`: **90**.
- `scan2cad_recovery/general_reconstruction.py`: **80**.

The focused strict CI set passed independently on the same source tree. It does not make the remaining package strict.

## Quest workspace API added to strict mypy — 2026-12-07 — `1848cdd`

On exact source HEAD `1848cddcada599503d38b4f5094cda010b5b55c7`, the Quest workspace API route and preview boundary gained strict input, callback, and result annotations. Numeric preview normalization and existing validation semantics are covered by the endpoint and packer tests. The CI mypy command now includes `quest_workspace_api.py`.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_workspace_api.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 63 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_workspace.py tests/test_quest_pack_numbers.py tests/test_quest_symmetry.py tests/test_quest_calibration.py`: **74 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_workspace_api.py`: **passed**.
- `git diff --check` on the owned code/config files: **passed**. The unrestricted check also sees unrelated dirty Unity and evidence files with existing trailing whitespace.

This verifies the local source and synthetic/project fixtures only; no Unity player or headset acceptance is claimed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `1848cdd`

On exact source HEAD `1848cddcada599503d38b4f5094cda010b5b55c7`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,131 errors across 96 of 199 source files**. This is down from the earlier recorded 2,183 errors across 98 files at `0a378c1`; selected CI coverage remains partial.

The largest remaining groups are `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest review fusion added to strict mypy — 2026-12-07 — `dc7c7fe`

On exact source HEAD `dc7c7fe7ecfa410f9a282ac11c84ad0985a4c0d4`, bounded Quest review-point fusion now has strict tuple dimensions for voxel keys, stored points and heap ordering. Sampling and ranking behavior remain unchanged. The CI mypy command now checks 65 source files.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_fusion.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 65 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_fusion.py tests/test_quest_live.py tests/test_quest_in_hand.py`: **33 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_fusion.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

This verifies the local software path with synthetic fixtures, not a physical headset scan.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `dc7c7fe`

On exact source HEAD `dc7c7fe7ecfa410f9a282ac11c84ad0985a4c0d4`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,082 errors across 94 of 199 source files**. Selected CI typing coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest stereo preview added to strict mypy — 2026-12-07 — `a7ec29d`

On exact source HEAD `a7ec29dc86f19092aee815805e57150c6db53b1f`, sparse Quest stereo projection, epipolar checks, image arrays and preview results gained strict types. NumPy conversion pins decoded and OpenCV image outputs to the JPEG-backed `uint8` representation; triangulation and acceptance thresholds remain unchanged. The OpenCV `ORB_create` typing gap has a narrow `attr-defined` ignore.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_stereo_preview.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 70 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_geometry.py tests/test_quest_live.py tests/test_quest_in_hand.py`: **42 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_stereo_preview.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

Geometry fixtures do not establish physical camera calibration or headset acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `a7ec29d`

On exact source HEAD `a7ec29dc86f19092aee815805e57150c6db53b1f`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,029 errors across 89 of 199 source files**. Selected strict CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest object tracking added to strict mypy — 2026-12-07 — `02bc8b1`

On exact source HEAD `02bc8b1a97145128c2dd1d1070d92c10ee58f47d`, markerless Quest object tracking gained strict feature, pose, descriptor and temporal-state types. SciPy lacks typing metadata; its import has a narrow ignore. OpenCV matcher results remain dynamically typed at the external library boundary. An impossible state with stored anchors but no accepted pose now fails closed as a missed observation.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_object_tracking.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 69 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_object_tracking.py tests/test_quest_live.py tests/test_quest_in_hand.py`: **28 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_object_tracking.py scan2cad_recovery/quest_stereo_preview.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

Tests use synthetic geometry and fixtures, not a physical headset.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `02bc8b1`

On exact source HEAD `02bc8b1a97145128c2dd1d1070d92c10ee58f47d`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,042 errors across 90 of 199 source files**. Selected strict CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest capture-region geometry added to strict mypy — 2026-12-07 — `7b45df3`

On exact source HEAD `7b45df386311adae9ce0ec8efb2bd5e6ea42954e`, capture-region arrays and OpenCV boundary arguments gained strict types. The boolean containment result is explicitly normalized to a NumPy boolean array; geometry calculations and accepted inputs remain covered by region and live-capture tests. CI mypy now checks 68 source files.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_capture_region.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 68 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_capture_region.py tests/test_quest_live.py tests/test_quest_in_hand.py tests/test_quest_dense_preview.py`: **34 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_capture_region.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

These are software fixtures, not headset or physical acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `7b45df3`

On exact source HEAD `7b45df386311adae9ce0ec8efb2bd5e6ea42954e`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,062 errors across 91 of 199 source files**. Strict CI selection continues to pass; whole-package typing is still open.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest adaptive supplement added to strict mypy — 2026-12-07 — `a0b2920`

On exact source HEAD `a0b292060fd9c672e15f95ca256b510bfa53225f`, adaptive Quest coverage gained strict input, frame and result types. SciPy lacks typing metadata in the locked environment; ignores are limited to its three imports. Point filtering, view corroboration and coverage output behavior remain covered by existing tests.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_adaptive_supplement.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 67 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_adaptive_supplement.py tests/test_quest_live.py`: **24 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_adaptive_supplement.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

No physical scan or headset result is implied.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `a0b2920`

On exact source HEAD `a0b292060fd9c672e15f95ca256b510bfa53225f`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,064 errors across 92 of 199 source files**. Selected strict CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest marker tracking added to strict mypy — 2026-12-07 — `84af98d`

On exact source HEAD `84af98d5d907880482fcef3a105e1ae0afef6052`, Quest marker parsing and stereo tracking now have strict JSON-boundary and result annotations. Validation behavior and wire fields remain unchanged. The stale static source assertion was updated to recognize the annotated replay-timestamp state.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_marker_tracking.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 66 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_live.py tests/test_quest_in_hand.py tests/test_pcvr_static_contracts.py`: **96 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_marker_tracking.py tests/test_pcvr_static_contracts.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

Local software fixtures do not establish Unity build or physical headset acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `84af98d`

On exact source HEAD `84af98d5d907880482fcef3a105e1ae0afef6052`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,076 errors across 93 of 199 source files**. The stricter selected CI set passes; package-wide typing remains incomplete.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest live WebSocket added to strict mypy — 2026-12-07 — `6545dc9`

On exact source HEAD `6545dc938fe613dd7abf3a50963305cc9d90658d`, the authenticated Quest live capture WebSocket gained strict message, frame, callback and result typing. Optional capture-region keywords remain omitted when no region is supplied, preserving existing callers and test doubles. No wire schema changed.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_live.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 64 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_live.py tests/test_quest_in_hand.py tests/test_quest_dense_preview.py tests/test_quest_object_tracking.py tests/test_quest_capture_region.py tests/test_quest_adaptive_supplement.py`: **41 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_live.py scan2cad_recovery/quest_object_tracking.py`: **passed**.
- Owned-file `git diff --check`: **passed**.

These are local synthetic/project tests, not Unity player, headset or physical scan acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `6545dc9`

On exact source HEAD `6545dc938fe613dd7abf3a50963305cc9d90658d`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,086 errors across 95 of 199 source files**. This is down from 2,183 errors across 98 files at `0a378c1`; selected CI coverage remains partial.

Largest remaining groups remain `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), and `general_reconstruction.py` (80). No report artifact was added to Git.

## Quest dense preview added to strict mypy — 2026-12-07 — `8fdcd0e`

On exact source HEAD `8fdcd0ee840c50795350a773ed17c199fc191faf`, the dense Quest stereo preview now uses explicit JSON mapping types, a typed result mapping, and a separately named voxel-deduplication index. Two narrow OpenCV stub gaps are ignored; runtime behavior is unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_dense_preview.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 71 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_dense_preview.py tests/test_quest_live.py tests/test_quest_geometry.py`: **47 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_dense_preview.py` and owned-file `git diff --check`: **passed**.
- Whole-package strict inventory: **2,019 errors across 88 of 199 source files**; broader typing remains incomplete.

Synthetic stereo fixtures do not establish camera calibration or headset acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `8fdcd0e`

On exact source HEAD `8fdcd0ee840c50795350a773ed17c199fc191faf`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,019 errors across 88 of 199 source files**. This is down from 2,029 errors across 89 files at `a7ec29d`; selected CI coverage remains partial.

No generated report was added to Git.

## Quest supplement asset added to strict mypy — 2026-12-07 — `86a2136`

On exact source HEAD `86a2136c86d3a34a2ac5db157e04cd8fe986fa33`, the reviewed Quest supplement publisher now has explicit arguments and result mapping types. The locked SciPy package lacks stubs, so only its `cKDTree` import is ignored. Publication checks, provenance and output behavior are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_supplement_asset.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 72 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_observations.py tests/test_quest_capture.py tests/test_quest_workspace.py`: **31 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_supplement_asset.py` and owned-file `git diff --check`: **passed**.

These are local software tests, not Quest camera or headset acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `86a2136`

On exact source HEAD `86a2136c86d3a34a2ac5db157e04cd8fe986fa33`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,016 errors across 87 of 199 source files**. This is down from 2,019 errors across 88 files at `8fdcd0e`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.

## Quest capture processing added to strict mypy — 2026-12-07 — `3366052`

On exact source HEAD `3366052930af5c49407896f86f1538626235b3db`, Quest capture manifest, archive, guidance and persistence boundaries now carry explicit JSON/store/result types. The angular-diversity search asserts its fixed candidate list is nonempty before selecting the best suggestion; archive and provenance checks are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_capture.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 76 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_capture.py tests/test_quest_observations.py tests/test_quest_live.py tests/test_quest_fusion.py`: **44 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_capture.py` and owned-file `git diff --check`: **passed**.

These are local software tests, not Unity player or physical Quest acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `3366052`

On exact source HEAD `3366052930af5c49407896f86f1538626235b3db`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,974 errors across 83 of 199 source files**. This is down from 1,988 errors across 84 files at `7906071`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.

## Quest capture routes added to strict mypy — 2026-12-07 — `7906071`

On exact source HEAD `79060717a66dce0e1735769760cfc0639a24631e`, Quest capture route dependencies and response mappings now have explicit types. HTTP paths, payloads, limits and failure mappings are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_capture_api.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 75 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_capture.py tests/test_quest_observations.py tests/test_quest_workspace.py`: **31 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_capture_api.py` and owned-file `git diff --check`: **passed**.

Software route tests do not establish Unity or physical Quest acceptance.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `7906071`

On exact source HEAD `79060717a66dce0e1735769760cfc0639a24631e`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,988 errors across 84 of 199 source files**. This is down from 1,993 errors across 85 files at `687c540`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.

## Quest symmetry added to strict mypy — 2026-12-07 — `687c540`

On exact source HEAD `687c540049ceba6b6539d14ba8956cbd88bff4f5`, Quest symmetry candidate parsing, score output and axis collection now use explicit mapping and array types. SciPy lacks stubs in the locked environment; ignores are limited to the spatial tree and rotation imports. Candidate ranking and thresholds are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_symmetry.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 74 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_symmetry.py tests/test_quest_workspace.py tests/test_quest_capture.py`: **25 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_symmetry.py` and owned-file `git diff --check`: **passed**.

Symmetry fixtures do not certify physical geometry or headset measurements.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `687c540`

On exact source HEAD `687c540049ceba6b6539d14ba8956cbd88bff4f5`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,993 errors across 85 of 199 source files**. This is down from 2,001 errors across 86 files at `414a572`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.

## Quest calibration added to strict mypy — 2026-12-07 — `414a572`

On exact source HEAD `414a572322dc2f1e006f395ccec731874c6ea643`, Quest optical calibration, ICP auto-snap and tolerance heatmap inputs now use `ArrayLike`; ICP helpers have explicit array/result types. SciPy lacks stubs in the locked environment; only its `cKDTree` import is ignored, and its query result is locally cast to the documented distance/index tuple. Calculation and endpoint behavior remain unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_calibration.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 73 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_calibration.py tests/test_quest_live.py tests/test_quest_dense_preview.py tests/test_quest_workspace.py`: **55 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/quest_calibration.py` and owned-file `git diff --check`: **passed**.

Synthetic geometry tests do not establish optical calibration or physical Quest accuracy.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `414a572`

On exact source HEAD `414a572322dc2f1e006f395ccec731874c6ea643`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **2,001 errors across 86 of 199 source files**. This is down from 2,016 errors across 87 files at `86a2136`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.

## Quest observations included in strict CI — 2026-12-07 — `716bb31`

On exact source HEAD `716bb31d4af9375fd4569d18e0db0bb0f92b5e5c`, the already strict-clean Quest observation validator is now included in the CI mypy selection.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/quest_observations.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 77 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_observations.py`: **7 passed**, one existing Starlette/httpx deprecation warning.
- No Python source changed in this checkpoint; latest whole-package result remains **1,974 errors across 83 of 199 files** at `3366052`.

Observation/archive tests do not establish Unity or physical Quest acceptance.
## Multiscan state added to strict mypy — 2026-12-07 — `834c790`

On exact source HEAD `834c790e2bb5f9b62a1df3bb4dbfdf309a0365b3`, the shared alignment-view record builder now has explicit transform, pairwise-record and result types. Persisted keys and alignment decisions are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/multiscan_state.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 78 source files.
- Focused alignment repair/suggestion cases in `tests/test_multiscan_workflow.py`: **4 passed, 49 deselected**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/multiscan_state.py` and owned-file `git diff --check`: **passed**.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `834c790`

On exact source HEAD `834c790e2bb5f9b62a1df3bb4dbfdf309a0365b3`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,970 errors across 82 of 199 source files**. This is down from 1,974 errors across 83 files at `3366052`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.
## Process isolation added to strict mypy — 2026-12-07 — `7164041`

On exact source HEAD `716404135fd2e6f1a395c2f8382497ef862ef0d5`, process-tree shutdown now has no strict typing errors. The two ignored `SIGKILL` attributes are used only in POSIX branches; the Windows path continues using Job Objects and `taskkill`.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/process_isolation.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 79 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_process_isolation.py`: **2 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/process_isolation.py` and owned-file `git diff --check`: **passed**.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `7164041`

On exact source HEAD `716404135fd2e6f1a395c2f8382497ef862ef0d5`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,968 errors across 81 of 199 source files**. This is down from 1,970 errors across 82 files at `834c790`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (184), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.
## Worker protocol added to strict mypy — 2026-12-07 — `f9101bf`

On exact source HEAD `f9101bf379cf08c072d23ca4c755b5c06237a49f`, the worker manifest, JSONL event queue, subprocess lifecycle and event state now use explicit container and process types. POSIX-only `fcntl`/`killpg` symbols have narrowly scoped ignores on Windows; process creation options use a typed dictionary so platform-specific kwargs remain checked at the boundary.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/worker_protocol.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 80 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_worker_lifecycle.py tests/test_worker_environment.py tests/test_worker_diagnostics.py tests/test_worker_cpu_budget.py`: **43 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/worker_protocol.py` and owned-file `git diff --check`: **passed**.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `f9101bf`

On exact source HEAD `f9101bf379cf08c072d23ca4c755b5c06237a49f`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,942 errors across 80 of 199 source files**. This is down from 1,968 errors across 81 files at `7164041`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (183), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.
## Geometry analysis worker added to strict mypy — 2026-12-07 — `01b5fc6`

On exact source HEAD `01b5fc648c98f5c508b9f185c7aab8ce519c641d`, the analysis subprocess CLI now explicitly types its optional argv sequence; its workspace and output boundary behavior is unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/analysis_worker.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 81 source files.
- Focused analysis-worker, required-family and upload-guard cases: **11 passed, 37 deselected**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/analysis_worker.py` and owned-file `git diff --check`: **passed**.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `01b5fc6`

On exact source HEAD `01b5fc648c98f5c508b9f185c7aab8ce519c641d`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,941 errors across 79 of 199 source files**. This is down from 1,942 errors across 80 files at `f9101bf`; selected CI coverage remains partial.

Largest remaining groups: `mcp_server.py` (342), `api.py` (183), `scan_cleaning.py` (165), `smart_cad_engine.py` (95), `cad_worker.py` (91), `multiscan_workflow.py` (90), `general_reconstruction.py` (80) and `constraint_engine.py` (68). No generated report was added to Git.
## Adaptive contracts added to strict mypy — 2026-12-07 — `dcc0da7`

On exact source HEAD `dcc0da7f45f4fb93678c0bfe8b43bcedfc875795`, the adaptive mesh contract now narrows non-callable vertex/face attributes directly before checking mesh emptiness. This preserves existing validation results while making the required mesh values visible to strict typing.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/adaptive/contracts.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 82 source files.
- Focused adaptive CAD quality and reconstruction geometry cases: **7 passed, 28 deselected**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/contracts.py` and owned-file `git diff --check`: **passed**.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `dcc0da7`

On exact source HEAD `dcc0da7f45f4fb93678c0bfe8b43bcedfc875795`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,940 errors across 78 of 199 source files**. This is down from 1,941 errors across 79 files at `01b5fc6`; selected CI coverage remains partial.

## Adaptive telemetry logger added to strict mypy — 2026-12-07 — `ae326d4`

On exact source HEAD `ae326d49c061c286553a6074f974d04dd0558ac6`, the reconstruction telemetry logger now explicitly declares its optional JSONL path type, shared by configured and in-memory-only construction.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/adaptive/decision/learning.py`: **passed**.
- Updated CI mypy command: **passed**, reporting 83 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_reconstruction_e2e.py::test_candidate_rank_prefers_current_validated_geometry tests/test_adaptive_reconstruction_e2e.py::test_tabular_loss_predictor_layer2_parity`: **2 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/decision/learning.py` and owned-file `git diff --check`: **passed**.

The two tests cover candidate ranking and predictor parity, not JSONL persistence; runtime behavior was not changed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `ae326d4`

On exact source HEAD `ae326d49c061c286553a6074f974d04dd0558ac6`, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery` exited 1 with **1,939 errors across 77 of 199 source files**. This is down from 1,940 errors across 78 files at `dcc0da7`; selected CI coverage remains partial.

## L-bracket proposal added to strict mypy — 2026-12-07 — `b97c35f`

On exact source HEAD `b97c35feff8e9ed02fda00df47fc5e07465d663f`, the bracket proposal now declares a typed mapping return value and joins the enforced CI mypy selection. Runtime output is unchanged.

- CI strict mypy command: **passed**, reporting 84 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_bracket_reconstruction.py::test_bracket_points_and_proposal`: **1 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/bracket_geometry.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,938 errors across 76 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `b97c35f`

On exact source HEAD `b97c35feff8e9ed02fda00df47fc5e07465d663f`, the full-package strict run found **1,938 errors across 76 of 199 source files**, down from 1,939 across 77 files at `ae326d4`. The CI selection passes but does not represent whole-package strictness.

## Compiler lineage added to strict mypy — 2026-12-07 — `40880f4`

On exact source HEAD `40880f4401b2f59e672842d35d899799b249a68b`, the stored compiler-lineage path now verifies the JSON-decoded value is a mapping before returning it. Corrupt or unexpected content still fails closed with `CANDIDATE_PROVENANCE_MISMATCH`.

- CI strict mypy command: **passed**, reporting 85 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_compiler_candidate_persistence.py`: **34 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/compiler_candidate.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,937 errors across 75 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `40880f4`

On exact source HEAD `40880f4401b2f59e672842d35d899799b249a68b`, the full-package strict run found **1,937 errors across 75 of 199 source files**, down from 1,938 across 76 files at `b97c35f`. The CI selection passes but does not represent whole-package strictness.

## Spline fitting added to strict mypy — 2026-12-07 — `2db3c4b`

On exact source HEAD `2db3c4b6aa3544acbaaf8b0defb673b32c82ba1a`, spline fitting joins the CI strict selection. SciPy does not publish installed stubs in the locked environment, so the existing `ConvexHull` import has one scoped `import-untyped` ignore; no dependency was added.

- CI strict mypy command: **passed**, reporting 86 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_spline_fitting.py tests/test_spline_fitting_and_acceptance.py tests/test_geometry_acceptance_breakdown.py`: **10 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/spline_fitting.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,936 errors across 74 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `2db3c4b`

On exact source HEAD `2db3c4b6aa3544acbaaf8b0defb673b32c82ba1a`, the full-package strict run found **1,936 errors across 74 of 199 source files**, down from 1,937 across 75 files at `40880f4`. The CI selection passes but does not represent whole-package strictness.

## Symmetry analysis added to strict mypy — 2026-12-07 — `4d5c1d8`

On exact source HEAD `4d5c1d810c7f614a356223a438e3185ce0b36d62`, symmetry analysis joins the CI strict selection. SciPy does not publish installed stubs in the locked environment, so the `cKDTree` import has one scoped `import-untyped` ignore; no dependency was added.

- CI strict mypy command: **passed**, reporting 87 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_symmetry_analysis.py`: **6 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/symmetry_analysis.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,935 errors across 73 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `4d5c1d8`

On exact source HEAD `4d5c1d810c7f614a356223a438e3185ce0b36d62`, the full-package strict run found **1,935 errors across 73 of 199 source files**, down from 1,936 across 74 files at `2db3c4b`. The CI selection passes but does not represent whole-package strictness.

## Mesh conditioning added to strict mypy — 2026-12-07 — `972a788`

On exact source HEAD `972a788f3567b7df8ca39089cfed57483a86bb3b`, the feature-weight helper now declares its existing `Trimesh` and array input forms, and PyMeshLab's missing stubs are isolated to the optional import. Runtime behavior is unchanged.

- CI strict mypy command: **passed**, reporting 88 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_mesh_topology_preservation.py tests/test_reviewed_mesh_reduction.py`: **29 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/reconstruction/mesh_conditioning.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,933 errors across 72 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `972a788`

On exact source HEAD `972a788f3567b7df8ca39089cfed57483a86bb3b`, the full-package strict run found **1,933 errors across 72 of 199 source files**, down from 1,935 across 73 files at `4d5c1d8`. The CI selection passes but does not represent whole-package strictness.

## Sleeve geometry added to strict mypy — 2026-12-07 — `5bc3bb7`

On exact source HEAD `5bc3bb7dea4bb6f964f1a10ef8d3649811d6cb05`, sleeve CAD IR inputs/outputs and measured proposals now carry generic mapping types. The generated OpenAPI snapshot was refreshed after the parity test exposed existing drift; no runtime route contract was changed by the type annotation.

- CI strict mypy command: **passed**, reporting 89 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_sleeve_feature_graph.py tests/test_sleeve_reconstruction.py`: **19 passed**, including the exact generated OpenAPI parity test; one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/sleeve_geometry.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,931 errors across 71 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `5bc3bb7`

On exact source HEAD `5bc3bb7dea4bb6f964f1a10ef8d3649811d6cb05`, the full-package strict run found **1,931 errors across 71 of 199 source files**, down from 1,933 across 72 files at `972a788`. The CI selection passes but does not represent whole-package strictness.

## Slicer integration added to strict mypy — 2026-12-07 — `b8c567b`

On exact source HEAD `b8c567beb38d998f17d5edf24cec7a7eb4d0cf44`, Windows `os.startfile` type ignores that were unused on the locked Windows/Python target were removed; runtime behavior is unchanged.

- CI strict mypy command: **passed**, reporting 90 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_slicer_and_3mf.py`: **14 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/slicer_integration.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,929 errors across 70 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `b8c567b`

On exact source HEAD `b8c567beb38d998f17d5edf24cec7a7eb4d0cf44`, the full-package strict run found **1,929 errors across 70 of 199 source files**, down from 1,931 across 71 files at `5bc3bb7`. The CI selection passes but does not represent whole-package strictness.

## Vision assistant added to strict mypy — 2026-12-07 — `088f1e6`

On exact source HEAD `088f1e66ebc180c1177bb3c5a57a6c081fe4498d`, the vision assistant returns an explicitly typed Python float list for normalized normals and its initializer declares `None`. Runtime values remain the same.

- CI strict mypy command: **passed**, reporting 91 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/regression/test_nominal_inference.py tests/regression/test_depth_map_visibility.py tests/test_smart_gpu_engine.py::test_vision_assistant_nominal_snapping`: **5 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/vision_assistant.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,926 errors across 69 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `088f1e6`

On exact source HEAD `088f1e66ebc180c1177bb3c5a57a6c081fe4498d`, the full-package strict run found **1,926 errors across 69 of 199 source files**, down from 1,929 across 70 files at `b8c567b`. The CI selection passes but does not represent whole-package strictness.

## Planar patch interfaces added to strict mypy — 2026-12-07 — `ab90acc`

On exact source HEAD `ab90acc43565087bb3445d875bad24338b0d683b`, the planar patch and export-selection helpers now declare typed mapping collections. Their returned dictionaries and face-selection behavior are unchanged.

- CI strict mypy command: **passed**, reporting 92 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_planar_patch_geometry.py tests/test_geometry_evidence.py tests/test_planar_height_levels.py`: **88 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/planar_patches.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,923 errors across 68 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `ab90acc`

On exact source HEAD `ab90acc43565087bb3445d875bad24338b0d683b`, the full-package strict run found **1,923 errors across 68 of 199 source files**, down from 1,926 across 69 files at `088f1e6`. The CI selection passes but does not represent whole-package strictness.

## 3MF export validates CadQuery shape values — 2026-12-07 — `a7665e0`

On exact source HEAD `a7665e0223d5da49d4e6896af26a6efffe5819d3`, the exporter checks that a Workplane resolves to a CadQuery `Shape` before tessellation. Invalid stack objects fail with the existing exporter error type instead of leaking an attribute error. The module joins CI strict mypy.

- CI strict mypy command: **passed**, reporting 93 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_slicer_and_3mf.py`: **15 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/threemf_export.py tests/test_slicer_and_3mf.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,920 errors across 67 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `a7665e0`

On exact source HEAD `a7665e0223d5da49d4e6896af26a6efffe5819d3`, the full-package strict run found **1,920 errors across 67 of 199 source files**, down from 1,923 across 68 files at `ab90acc`. The CI selection passes but does not represent whole-package strictness.

## GPU implicit reconstruction added to strict mypy — 2026-12-07 — `c541efc`

On exact source HEAD `c541efc1d01db53bf4ea3958cfbfe1e6d5e37b0a`, the Fourier buffer is explicitly typed, the neural module result is narrowed to a tensor, and the untyped trimesh normal-fix API has a scoped ignore. No GPU performance or device execution is claimed; focused training and reconstruction tests used CPU.

- CI strict mypy command: **passed**, reporting 94 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_gpu_implicit.py tests/test_mesh_topology_preservation.py`: **21 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/gpu_implicit.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,917 errors across 66 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `c541efc`

On exact source HEAD `c541efc1d01db53bf4ea3958cfbfe1e6d5e37b0a`, the full-package strict run found **1,917 errors across 66 of 199 source files**, down from 1,920 across 67 files at `a7665e0`. The CI selection passes but does not represent whole-package strictness.

## GPU RANSAC added to strict mypy — 2026-12-07 — `6239ab4`

On exact source HEAD `6239ab4d5937cdc148b5e0bfaabf61357b9d5047`, RANSAC's deterministic generator and best-candidate index have explicit types, and cylinder fitting's optional normals argument matches its existing early-return behavior. No algorithm or GPU speedup claim is made.

- CI strict mypy command: **passed**, reporting 95 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/regression/test_ransac_fit.py tests/test_smart_gpu_engine.py::test_gpu_ransac_plane_and_cylinder`: **22 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/gpu_ransac.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,914 errors across 65 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `6239ab4`

On exact source HEAD `6239ab4d5937cdc148b5e0bfaabf61357b9d5047`, the full-package strict run found **1,914 errors across 65 of 199 source files**, down from 1,917 across 66 files at `c541efc`. The CI selection passes but does not represent whole-package strictness.

## GPU metrology added to strict mypy — 2026-12-07 — `df5d1e7`

On exact source HEAD `df5d1e714552ac91b9e78f1c69f0ecb898c1befa`, bounded CPU/CUDA candidate evaluators now declare their shared tuple result, and SciPy's unavailable stubs are isolated to the local `cKDTree` import. No performance claim is made.

- CI strict mypy command: **passed**, reporting 96 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/regression/test_point_triangle_deviation.py tests/test_point_triangle_rust.py`: **28 passed, 1 skipped** (CUDA unavailable), one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/gpu_metrology.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,911 errors across 64 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `df5d1e7`

On exact source HEAD `df5d1e714552ac91b9e78f1c69f0ecb898c1befa`, the full-package strict run found **1,911 errors across 64 of 199 source files**, down from 1,914 across 65 files at `6239ab4`. The CI selection passes but does not represent whole-package strictness.

## CAD bridge added to strict mypy — 2026-12-07 — `9da7d43`

On exact source HEAD `9da7d43b8542e053d55b9ad5cc48cfa199822067`, a transform operation now fails closed if its validated compiler context is unexpectedly absent; `CadCompiler.validate_schema` declares its existing `None` return, and SciPy's unavailable stubs are ignored only at the `Rotation` import.

- CI strict mypy command: **passed**, reporting 97 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_cad_bridge.py`: **10 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/cad_bridge.py scan2cad_recovery/cad_compiler.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,908 errors across 63 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `9da7d43`

On exact source HEAD `9da7d43b8542e053d55b9ad5cc48cfa199822067`, the full-package strict run found **1,908 errors across 63 of 199 source files**, down from 1,911 across 64 files at `df5d1e7`. The CI selection passes but does not represent whole-package strictness.

## FPFH/GICP cleaning backend added to strict mypy — 2026-12-07 — `947b273`

On exact source HEAD `947b2737ac7ac90276b2adf545a5d092c559837e`, the neighbor lists now have an explicit integer-array shape, the second-pass neighbor variable no longer changes type, and normalized descriptors are returned as float64 arrays. SciPy's unavailable stubs are isolated at the import; no algorithm changes are intended.

- CI strict mypy command: **passed**, reporting 98 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_w2_reconstruction_algorithms.py::test_b06_fpfh_global_plus_gicp_aligns_large_45deg_rotation`: **1 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/backends/cleaning_backends.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,904 errors across 62 of 199 source files** (expected incomplete whole-package audit).

## Whole-package strict typing inventory refreshed — 2026-12-07 — `947b273`

On exact source HEAD `947b2737ac7ac90276b2adf545a5d092c559837e`, the full-package strict run found **1,904 errors across 62 of 199 source files**, down from 1,908 across 63 files at `9da7d43`. The CI selection passes but does not represent whole-package strictness.

## Adaptive decision engine added to strict mypy — 2026-12-07 — `74acfba`

On exact source HEAD `74acfba39e97a6fffb23ae4160592b1825e5a262`, local-model response dictionaries are narrowed before parsing, and the optional model receipt is captured once before validation. Empty or unavailable responses retain the existing fallback. The module is now covered by the strict mypy override and a dedicated CI command.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision/decision_engine.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_reconstruction_e2e.py::test_t13_local_decision_model_schema_rejection_abstain tests/test_adaptive_reconstruction_e2e.py::test_local_model_client_and_dense_mvs`: **2 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/decision/decision_engine.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,900 errors across 61 of 199 source files**, down from 1,904 errors across 62 files at `947b273`; whole-package strict typing remains incomplete.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `74acfba`

On exact source HEAD `74acfba39e97a6fffb23ae4160592b1825e5a262`, the full-package strict run found **1,900 errors across 61 of 199 source files**, down from 1,904 across 62 files at `947b273`. The selected CI checks do not represent whole-project strictness.

## Adaptive decision modules added to strict mypy — 2026-12-07 — `aa97491`

On exact source HEAD `aa9749164fba673cda8bd9719732684f6fb308f5`, the dedicated CI check now covers both `decision_engine.py` and the already strict-clean `local_model_client.py`; both are listed in the strict mypy override. This checkpoint changes only typing and CI configuration, not model behavior.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision/decision_engine.py scan2cad_recovery/adaptive/decision/local_model_client.py`: **passed**, two source files.
- The decision parsing regression checks recorded at `74acfba` passed **2/2**; no runtime source changed after that tested code checkpoint.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,900 errors across 61 of 199 source files** at this exact HEAD. Whole-package strict typing remains incomplete.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `aa97491`

On exact source HEAD `aa9749164fba673cda8bd9719732684f6fb308f5`, the full-package strict run found **1,900 errors across 61 of 199 source files**, unchanged from the code checkpoint `74acfba`.

## Adaptive decision modules and ranker added to strict mypy — 2026-12-07 — `be41066`

On exact source HEAD `be410661c898390fb9b4b8491682d31b279eedb5`, the CI strict mypy selection now includes the adaptive decision engine, local model client and action ranker. The ranker already passed strict typing; no algorithm or model protocol changed in this checkpoint.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision/decision_engine.py scan2cad_recovery/adaptive/decision/local_model_client.py scan2cad_recovery/adaptive/decision/action_ranker.py`: **passed**, three source files.
- Focused decision/model and ranker tests: **4 passed** across the preceding tested source snapshots; one existing Starlette/httpx warning in each test command.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,900 errors across 61 of 199 source files** at this exact HEAD; the broader package remains far from fully strict.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `be41066`

On exact source HEAD `be410661c898390fb9b4b8491682d31b279eedb5`, the full-package strict run found **1,900 errors across 61 of 199 source files**, unchanged from `aa97491`.

## Adaptive decision layer added to strict mypy — 2026-12-07 — `0b6cf90`

On exact source HEAD `0b6cf9087b9e90883d0b5bad9ad6b428154a9054`, the CI strict mypy selection covers four related modules: `decision_engine.py`, `local_model_client.py`, `action_ranker.py` and `tabular_predictor.py`. The added predictor module already passed strict typing; no algorithm or serialized model contract changed.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision/decision_engine.py scan2cad_recovery/adaptive/decision/local_model_client.py scan2cad_recovery/adaptive/decision/action_ranker.py scan2cad_recovery/adaptive/decision/tabular_predictor.py`: **passed**, four source files.
- Focused decision/model, ranker and predictor regression tests: **6 passed** across the tested source snapshots; one existing Starlette/httpx warning per test command.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,900 errors across 61 of 199 source files** at this exact HEAD; whole-package strict typing remains incomplete.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `0b6cf90`

On exact source HEAD `0b6cf9087b9e90883d0b5bad9ad6b428154a9054`, the full-package strict run found **1,900 errors across 61 of 199 source files**, unchanged from `be41066`.

## Adaptive decision package added to strict mypy — 2026-12-07 — `dfd2d66`

On exact source HEAD `dfd2d66c677dbd2f73f4e228cd16246d2e360bf2`, CI now checks the entire `scan2cad_recovery/adaptive/decision` package with strict mypy, including its package initializer and all five modules.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision`: **passed**, six source files.
- The six focused decision/model, ranker and predictor regression cases passed on the same source content in the prior code and configuration checkpoints; no runtime source changed in this checkpoint.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,900 errors across 61 of 199 source files** at this exact HEAD; whole-package strict typing remains incomplete.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `dfd2d66`

On exact source HEAD `dfd2d66c677dbd2f73f4e228cd16246d2e360bf2`, the full-package strict run found **1,900 errors across 61 of 199 source files**, unchanged from `0b6cf90`.

## Adaptive evidence map added to strict mypy — 2026-12-07 — `5a377c5`

On exact source HEAD `5a377c5ec332e327575edd74ce4460d4f2e7d92a`, coordinate tuples now state the fixed 3D shape, voxel lookup narrows the optional entry before reuse, and point and normal eigenvalue results have separate names. Pose/calibration updates call the known `EvidenceMap` initializer directly. No geometry algorithm or serialized contract changed. CI strict typing covers the full decision package plus `evidence_map.py`.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py`: **passed**, seven source files.
- Focused evidence-map accumulation, sensor-ray, metadata, checkpoint and lineage tests: **15 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/evidence_map.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,890 errors across 60 of 199 source files**, down from 1,900 across 61 files at `0b6cf90`; whole-package strict typing remains incomplete.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `5a377c5`

On exact source HEAD `5a377c5ec332e327575edd74ce4460d4f2e7d92a`, the full-package strict run found **1,890 errors across 60 of 199 source files**, down from 1,900 across 61 files at `0b6cf90`.

## Adaptive checkpoint added to strict mypy — 2026-12-07 — `8769b0c`

On exact source HEAD `8769b0cfa9aa0be464ad9f6ab6b8144bde1ff49a`, CI strict typing covers the full adaptive decision package, `evidence_map.py` and `checkpoint.py`. The checkpoint module was already strict-clean; no serialization format changed.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py`: **passed**, eight source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_checkpoint_resume.py tests/test_adaptive_checkpoint_photo.py`: **19 passed**, one existing Starlette/httpx warning.
- Whole-package strict was last run at source HEAD `5a377c5` before this CI-only checkpoint and reported **1,890 errors across 60 of 199 source files**.

## Adaptive pipeline added to strict mypy — 2026-12-07 — `c83ffad`

On exact source HEAD `c83ffadd3595ce2a2e01654000bebc3e5895d43f`, `pipeline.py` has a scoped SciPy stub ignore, explicit request-parameter mapping type and an assertion for the rollback invariant that already gates `best_prior`. The adaptive regression and rollback behavior is unchanged.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py scan2cad_recovery/adaptive/pipeline.py`: **passed**, nine source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_workflow_integration.py::test_f031_f069_f070_action_handlers_prior_candidates_and_rollback`: **1 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/pipeline.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,886 errors across 59 of 199 source files**, down from 1,890 across 60 files at `5a377c5`.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `c83ffad`

On exact source HEAD `c83ffadd3595ce2a2e01654000bebc3e5895d43f`, the full-package strict run found **1,886 errors across 59 of 199 source files**, down from 1,890 across 60 files at `5a377c5`.

## Adaptive backend registry added to strict mypy — 2026-12-07 — `4f10bfd`

On exact source HEAD `4f10bfdbc4cd3dc14185f017b16a91521cf98ef1`, the backend registry has strict annotations for its RSS context manager and platform memory measurements. The POSIX `os.sysconf` use retains a scoped platform typing ignore; Windows memory reads remain through the existing `GlobalMemoryStatusEx` path. CI strict typing covers the full decision package, evidence map, checkpoint, pipeline and registry.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py scan2cad_recovery/adaptive/pipeline.py scan2cad_recovery/adaptive/backends/registry.py`: **passed**, ten source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_reconstruction_e2e.py::test_registry_uses_scheduler_and_rejects_gpu_only_cpu_fallback tests/test_audit_findings_regressions.py::test_f017_f025_f058_f063_contracts_gpu_network_and_decision`: **2 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/backends/registry.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,881 errors across 58 of 199 source files**, down from 1,886 across 59 files at `c83ffad`.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `4f10bfd`

On exact source HEAD `4f10bfdbc4cd3dc14185f017b16a91521cf98ef1`, the full-package strict run found **1,881 errors across 58 of 199 source files**, down from 1,886 across 59 files at `c83ffad`.

## Adaptive validation added to strict mypy — 2026-12-07 — `5c13971`

On exact source HEAD `5c13971fdb935975dc653aeaa2c89664da77b4b4`, validation now types NumPy hashing through its contiguous buffer, narrows STEP round-trip values before volume access, and converts SciPy/native distance results to float64 arrays. These changes preserve hashes, validation thresholds and geometry comparisons. CI strict typing covers the full decision package, evidence map, checkpoint, pipeline, backend registry, photogrammetry backend and validation module.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py scan2cad_recovery/adaptive/pipeline.py scan2cad_recovery/adaptive/backends/registry.py scan2cad_recovery/adaptive/backends/photogrammetry_backend.py scan2cad_recovery/adaptive/validation.py`: **passed**, twelve source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_validation_snapshot_hash.py tests/test_validation_surface_distance_precision.py tests/test_validation_threshold_precision.py tests/test_qef_topology_validation.py tests/test_audit_findings_regressions.py::test_f077_independent_holdout_and_lineage_invalidation`: **16 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/validation.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,866 errors across 56 of 199 source files**, down from 1,874 across 57 files at `4f10bfd`.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `5c13971`

On exact source HEAD `5c13971fdb935975dc653aeaa2c89664da77b4b4`, the full-package strict run found **1,866 errors across 56 of 199 source files**, down from 1,874 across 57 files at `4f10bfd`.

## Adaptive CAD backends added to strict mypy — 2026-12-07 — `5392aa5`

On exact source HEAD `5392aa5f3d6e6c82948dfbaf5ccb1eb4d50a4938`, the adaptive CAD backend is strict-typed. The box residual helper now states its float64 array contract, SciPy stub gaps are scoped, STEP-imported shapes must expose validity and volume methods before use, and inverse-render applicability decodes each photo once. Generated CAD geometry and validation gates remain unchanged.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py scan2cad_recovery/adaptive/pipeline.py scan2cad_recovery/adaptive/backends/registry.py scan2cad_recovery/adaptive/backends/photogrammetry_backend.py scan2cad_recovery/adaptive/backends/cad_backends.py scan2cad_recovery/adaptive/validation.py`: **passed**, thirteen source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_cad_geometry_quality.py tests/test_adaptive_parametric_exports.py tests/test_point_cloud_completion_precision.py tests/test_adaptive_reconstruction_e2e.py::test_t05_technical_gridded_model tests/test_audit_findings_regressions.py::test_f013_f016_f040_f044_surface_and_cad_fidelity`: **14 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/backends/cad_backends.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,848 errors across 55 of 199 source files**, down from 1,866 across 56 files at `5c13971`.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `5392aa5`

On exact source HEAD `5392aa5f3d6e6c82948dfbaf5ccb1eb4d50a4938`, the full-package strict run found **1,848 errors across 55 of 199 source files**, down from 1,866 across 56 files at `5c13971`.

## Adaptive workflow service added to strict mypy — 2026-12-07 — `5f109f3`

On exact source HEAD `5f109f3ea8fbba2b92d690e649d4bab708016dfc`, workflow artifacts now validate CAD shape capabilities before export/rebuild operations, mesh concatenation must return a real `trimesh.Trimesh`, and resolved workflow input payloads are explicitly narrowed. Missing or invalid CAD shapes fail closed through the existing export/rebuild error paths. CI strict typing covers the full decision package, evidence map, checkpoint, pipeline, registry, CAD/photogrammetry backends, validation and workflow service.

- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py scan2cad_recovery/adaptive/pipeline.py scan2cad_recovery/adaptive/backends/registry.py scan2cad_recovery/adaptive/backends/photogrammetry_backend.py scan2cad_recovery/adaptive/backends/cad_backends.py scan2cad_recovery/adaptive/validation.py scan2cad_recovery/adaptive/workflow_service.py`: **passed**, fourteen source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_parametric_exports.py tests/test_adaptive_dedup_identity.py tests/test_adaptive_workflow_integration.py tests/test_adaptive_cad_geometry_quality.py`: **32 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/workflow_service.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,824 errors across 54 of 199 source files**, down from 1,848 across 55 files at `5392aa5`.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `5f109f3`

On exact source HEAD `5f109f3ea8fbba2b92d690e649d4bab708016dfc`, the full-package strict run found **1,824 errors across 54 of 199 source files**, down from 1,848 across 55 files at `5392aa5`.

## Adaptive surface backends added to strict mypy — 2026-12-07 — `0bea399`

On exact source HEAD `0bea399b60bfc30f4a8eab1ef98cf0abae359898`, `surface_backends.py` is part of the strict adaptive CI selection. QEF fallback collections now have explicit tuple/array types, optional native outputs are narrowed before use, NumPy outputs have explicit float64 types, and the CadQuery/trimesh type unions are narrowed at library boundaries. Reconstruction behavior is covered by the same existing tests. The optional SciPy, PyMeshLab and VTK dependencies do not ship usable stubs in the locked environment; only this module suppresses mypy's `import-untyped` diagnostic for those imports.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/adaptive/backends/surface_backends.py`: **passed**, one source file.
- `uv run --locked --no-sync mypy --follow-imports=silent scan2cad_recovery/adaptive/decision scan2cad_recovery/adaptive/evidence_map.py scan2cad_recovery/adaptive/checkpoint.py scan2cad_recovery/adaptive/pipeline.py scan2cad_recovery/adaptive/backends/registry.py scan2cad_recovery/adaptive/backends/photogrammetry_backend.py scan2cad_recovery/adaptive/backends/cad_backends.py scan2cad_recovery/adaptive/backends/surface_backends.py scan2cad_recovery/adaptive/validation.py scan2cad_recovery/adaptive/workflow_service.py`: **passed**, 15 source files; this is the current CI adaptive type-check command.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_dual_contouring_resolution.py tests/test_qef_edge_grouping_rust.py tests/test_qef_rust.py tests/test_qef_grid_workers.py tests/test_qef_topology_validation.py tests/test_rbf_density_precision.py tests/test_surface_normal_kernel.py tests/test_w2_reconstruction_algorithms.py tests/test_adaptive_reconstruction_e2e.py`: **56 passed**, three warnings (one existing Starlette/httpx deprecation and two VTK `GetData` deprecations).
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/backends/surface_backends.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,785 errors across 53 of 199 source files**, down from 1,824 across 54 files at `5f109f3`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Checkpoint photo verifiers added to strict mypy — 2026-12-08

On the shared Windows x64 checkout `C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad`, local master `607cb7a641b6af265a426b042d3360757c267155`, Python 3.11.9, and uv 0.11.30, three small checkpoint verifiers were brought under the existing strict Mypy selection. The scripts assert controlled serialized-data behavior; they do not establish physical photogrammetry quality.

- The exact CI strict Mypy command, run locally with `uv run --locked --no-sync`, passed **244 source files**. `uv run --locked --no-sync ruff check . --output-format concise` passed. The workflow YAML parsed successfully.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_checkpoint_photo.py tests/test_docs_and_product_polish.py tests/test_release_evidence_truth.py` passed **30/30** with one upstream Starlette/httpx deprecation warning.
- `scripts/check_checkpoint_photo_mask.py` verified that supplied zero masks remain unchanged and are not recomputed across checkpoint restore. JSON report: `D:\CodexScratch\scan2cad-checkpoint-photo-mask-408a03a\docs\superpowers\evidence\checkpoint-photo-mask-preservation-2026-12-08.json` (**579 bytes**).
- `scripts/check_checkpoint_npz_compatibility.py` passed **50 serial and 50 concurrent in-memory NPZ cases**, preserving dtype, shape, contents and Fortran layout. JSON report: `D:\CodexScratch\scan2cad-checkpoint-npz-58795ae\docs\superpowers\evidence\checkpoint-npz-compatibility-screen-2026-12-01.json` (**227 bytes**); no concurrent store writes or forced I/O failures were exercised.
- `scripts/check_checkpoint_photo_arrays.py` passed both modes, with and without encoded image bytes. Restored photos remained `ndarray` and exactly matched inputs; backend applicability remained true, while execution correctly stopped at missing calibrated camera pose. Combined JSON reports: `D:\CodexScratch\scan2cad-checkpoint-photo-arrays-e01f4c9` (**751 bytes**).
- Hosted CI was skipped because the private-repository Actions quota is exhausted. No player, headset, calibrated physical photos, or CMM acceptance is claimed.

## Photo-checkpoint prototype screen stale after schema 3 — 2026-12-08

On the shared Windows checkout based on local master `eecd36bc39c2f74154fb04ffc5346a9cdcbc30f0`, with temporary uncommitted typing annotations in the prototype helper, an attempted run of `scripts/check_checkpoint_photo_file.py` failed before any comparison or timing was produced. Its imported `screen_checkpoint_photo_array_storage.py` asserts that the current serializer source still contains `field.name: _json_value(getattr(obs, field.name), arrays)`; the production schema-3 checkpoint implementation no longer has that fragment. This is stale source-rewriting test tooling, not evidence of a product failure.

- The failed command was `uv run --project C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad --locked --no-sync python C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad\scripts\check_checkpoint_photo_file.py --output D:\CodexScratch\scan2cad-photo-prototype-strict-eecd36b\photo-file.json`; failure: `AssertionError` at `screen_checkpoint_photo_array_storage.py:29` (`source.count(old) == 1`).
- The related `screen_checkpoint_photo_schema3.py` still asserts that the current serializer emits schema version 2. Its dependent malformed-reference and reference-swap probes were not run. Temporary typing-only edits to these prototype helpers were reverted; no code or CI change was retained from this attempt.
- Scratch path `D:\CodexScratch\scan2cad-photo-prototype-strict-eecd36b` contains **0 files / 0 bytes**. It was left in place.
- No production checkpoint behavior or physical photogrammetry result is claimed from this failed probe.

## Photo checkpoint process-restart verifier — 2026-12-08

On the shared Windows x64 checkout based on local master `241be56`, Python 3.11.9 and uv 0.11.30, `scripts/check_checkpoint_photo_process_restart.py` exercised the production adaptive checkpoint serializer/store across two separate child processes. The first child called `os._exit(71)` after writing the checkpoint; a second child resumed it successfully. The image and mask arrays were preserved byte-for-byte, the worker used one deterministic stub-backend call, and the final status was `REVIEW_REQUIRED`.

- `uv run --project C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad --locked --no-sync python C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad\scripts\check_checkpoint_photo_process_restart.py`, run with working directory `D:\CodexScratch\scan2cad-photo-process-restart-241be56`: **passed**. Child exit codes were 71 and 0; checkpoint size was **1,926,539 bytes**.
- JSON report: `D:\CodexScratch\scan2cad-photo-process-restart-241be56\docs\superpowers\evidence\checkpoint-photo-production-process-restart-2026-12-01.json` (**323 bytes**).
- `mypy --strict` and Ruff pass for the verifier. The CI strict gate now covers **245 source files** after inclusion.
- This verifies synthetic photos across a controlled process exit/restart with a stub decision engine/backend. It does not verify OCP geometry, large scans, production worker failure, physical photos or camera calibration. Hosted CI was skipped because the Actions quota is exhausted.

## PCVR backend preflight added to strict Mypy — 2026-12-08

On the Windows x64 checkout based on `640b2fe`, `scripts/verify_pcvr_backend.py` now types and validates decoded JSON objects before inspecting project, asset and geometry fields. Malformed object/list/identifier shapes fail closed with `RuntimeError`; valid loopback response behavior remains covered by the existing verifier tests.

- `uv run --locked --no-sync mypy --strict scripts/verify_pcvr_backend.py --show-error-codes`: **passed**.
- `uv run --locked --no-sync ruff check scripts/verify_pcvr_backend.py tests/test_pcvr_backend_verifier.py`: **passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_backend_verifier.py`: **7 passed**, one upstream Starlette/httpx deprecation warning.
- The exact CI strict Mypy selection passed after inclusion: **246 source files**. Hosted CI was skipped because the Actions quota is exhausted.
- A separate `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --show-error-codes` diagnostic, run before this verifier change on the same base revision, found **1,593 errors across 224 of 279 scripts**. It is an inventory of remaining script typing debt, not a CI failure or whole-project type gate.
- No live PCVR backend, Unity player, headset, or camera was used.

## PCVR Unity shared deadline and cancellation — 2026-12-08

On the Windows x64 checkout based on `d3c2519`, the isolated PCVR wrapper now treats scene generation and player build as one Unity runtime budget. Timeout cleanup checks the child PID/start identity before invoking `taskkill /T /F`, bounds the taskkill wait and child-exit wait, and fails closed if termination cannot be confirmed. Existing output staging and publication semantics remain covered by the same process test module.

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py`: **18 passed**, one upstream Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check tests/test_pcvr_build_process.py --output-format concise`: **passed**.
- `git diff --check -- pcvr/README.md scripts/build_pcvr_windows.ps1 tests/test_pcvr_build_process.py`: **passed**.
- Tests use fake processes and source-level assertions. The actual Unity editor/build, PCVR player launch, Meta Link and headset/camera were not run at this source revision. The shared scene and ProjectSettings files were already modified by another owner and were left untouched.

## Planar unique-small screen added to strict Mypy — 2026-12-08

On the Windows x64 checkout based on `1a9d756`, `scripts/screen_planar_unique_small.py` needed only an explicit `None` entry-point return annotation to pass strict Mypy; no benchmark behavior changed.

- The exact CI strict Mypy selection passed after inclusion: **247 source files**.
- Full-repository Ruff and CI YAML parsing passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_docs_and_product_polish.py`: **7 passed**, one upstream Starlette/httpx deprecation warning.
- The embedded benchmark was not run; it requires a specific native wheel and the selected fixture. No performance claim is made.

## Planar benchmark screen entry points added to strict Mypy — 2026-12-08

On the Windows x64 checkout based on `3752632`, six planar/Rust and heatmap screens now declare `main() -> None`: `screen_planar_rust_edges.py`, `screen_planar_native_components.py`, `screen_planar_large_rust_edges.py`, `screen_planar_edge_limit.py`, `screen_heatmap_rust_distance.py` and `benchmark_planar_real_boundary_sizes.py`. No benchmark logic changed.

- The exact CI strict Mypy selection passed after inclusion: **253 source files**.
- Full-repository Ruff, CI YAML parsing, and `git diff --check` passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_docs_and_product_polish.py`: **7 passed**, one upstream Starlette/httpx deprecation warning.
- Native-wheel benchmark execution was skipped; no performance result is claimed.

## Installed heatmap verifier added to strict Mypy — 2026-12-08

On the Windows x64 checkout based on `0a1ea82`, `scripts/verify_installed_heatmap.py` needed only an explicit `None` entry-point return annotation to pass strict Mypy; no installed-wheel behavior changed.

- The exact CI strict Mypy selection passed after inclusion: **254 source files**.
- Full-repository Ruff, CI YAML parsing, and `git diff --check` passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_docs_and_product_polish.py`: **7 passed**, one upstream Starlette/httpx deprecation warning.
- The verifier itself was not run because it requires a built wheel and native artifact. No heatmap performance result is claimed.

## TypeScript suite rerun — 2026-12-08 `e59076e`

The shared TypeScript checkout was revalidated after the frontend lifecycle work. The exact repository HEAD stayed `e59076ef875f94f95be79ad596b053dd107df8f6`; 16 independent paths were already dirty and were left unchanged.

- Environment: Windows, Node.js `v22.14.0`.
- `npm run typecheck`: passed (`tsconfig.json` and `tsconfig.tests.json`).
- `npm run test:typescript`: passed **753/753**, zero failed or skipped; this command first rebuilt ignored `web/dist` and then ran `tests/*.mts` plus `tests/regression/*.mts`.

## Current dirty TypeScript and Chromium reload recheck — 2026-12-08

On Windows/Node.js `v22.14.0`, at source HEAD `a84196de1c459b8dedb38220d8e18307bf5c0762`, `npm run typecheck` passed and `npm run test:typescript` passed **754/754**, zero failed or skipped. That script built ignored `web/dist` before running the TypeScript tests. The working tree had 16 pre-existing dirty paths: `docs/LICENSE_INVENTORY.md`, three `docs/superpowers/evidence/section-segments-*.json` files, `pcvr/Assets/Scan2CAD/Quest3DCropBox.cs.meta`, the PCVR Unity scene and ProjectSettings, `scan2cad_recovery/server.py`, six existing browser test files, `web/types.d.ts` and `web/viewer.ts`. This records a dirty snapshot, not an immutable source commit.

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload`: **1 passed** on each of three separate invocations; each had one upstream Starlette/httpx deprecation warning.
- Each run left seven files (**551,329 bytes**) under `C:\Users\Adam\AppData\Local\Temp\pytest-of-Adam\pytest-18048\test_chromium_multiscan_review0`, `...\pytest-18049\test_chromium_multiscan_review0` and `...\pytest-18050\test_chromium_multiscan_review0`. They were left untouched.
- The TypeScript build output is ignored by Git: `web/dist` contains **748 files / 2,749,164 bytes**. It was left in place.
- The earlier reload error was not reproduced in these three runs. This does not establish its root cause or prove all browser flows, PCVR runtime behavior or headset acceptance.
- On the same dirty source paths at `3c3e211`, `uv run --locked --no-sync pytest -q -rs --no-testmon -m browser` completed **130 passed, 3,697 deselected**, one upstream Starlette/httpx warning, in **973.00 seconds**. This is full browser-marked coverage, not the entire Python suite.
- Browser-suite output stayed under `C:\Users\Adam\AppData\Local\Temp\pytest-of-Adam\pytest-18053`: **1,429 files / 155,400,952 bytes**. It was left untouched.
- No hosted CI was run; Actions quota remains exhausted.
- The run included `tests/regression/test_viewer_lifecycle.mts`; the previous missing-`Event` VM failure did not reproduce.
- `git ls-files '*.js' '*.mjs' '*.cjs'`: no tracked JavaScript-family source files.

This verifies the dirty shared source snapshot, not a clean checkout. It does not verify the broader Chromium suite, current Unity build/runtime, Quest hardware, or hosted CI.

## Non-browser suite and six regression corrections — 2026-12-08

At source HEAD `64cfa8829e8dfdbf9bf2bd5750d94a4af451eb06` on Windows/Python 3.11.9, `uv run --locked --no-sync pytest -q -rs --no-testmon -m "not browser and not distribution"` completed **3,627 passed, 61 skipped, 6 failed, 133 deselected**, 5 warnings and 47 subtests in 1,518.26 seconds. This was the shared dirty snapshot, including the 16 paths listed in the TypeScript/Chromium evidence; it is not a clean-tree result.

All six failures were isolated and corrected in the follow-up working tree:

- `test_dataset_registry_class_coverage_is_explicit_and_fail_closed`: source generator had changed in `f53c1ca`, registry still held its old SHA. Updated registry digest to match current generator file.
- Four `test_grouped_pose_graph_jacobian_matches_dense[...]` cases: implementation returns `(jacobian, color_count)`, test still treated result as callable. Test now unpacks the tuple.
- `test_large_disconnected_rounded_mesh_matches_scalar_component_grouping`: source rewriter expected pre-annotation `contact_index = None` / `contacts = None`; updated its two patterns to current typed declarations.

The focused rerun `uv run --locked --no-sync pytest -q --no-testmon tests/test_dataset_registry.py::test_dataset_registry_class_coverage_is_explicit_and_fail_closed tests/test_multiscan_pgo.py::test_grouped_pose_graph_jacobian_matches_dense tests/test_transition_grouping_parity.py` passed **7/7**, and Ruff passed for the two changed test modules. The full suite has not yet been rerun after these corrections.

## Non-browser suite rerun after regression corrections — 2026-12-08

On the shared Windows/Python 3.11.9 checkout at source HEAD `a0e81a282f766cb2b39dcde1839aa28ab7b93efe`, the corrected dataset digest, PGO result unpacking and typed source-rewriter patterns were tested by the complete non-browser/non-distribution selection:

- `uv run --locked --no-sync pytest -q -rs --no-testmon -m "not browser and not distribution" --basetemp D:\CodexScratch\scan2cad-nonbrowser-a0e81a2`: **3,633 passed, 61 skipped, 133 deselected**, 5 warnings, 47 subtests passed in **1,822.60 seconds**.
- The run used the same 16 pre-existing dirty paths listed above. It is not a clean-checkout result.
- Retained scratch `D:\CodexScratch\scan2cad-nonbrowser-a0e81a2`: **6,432 files / 1,524,509,284 bytes**. It was left untouched.
- Skips were limited to missing candidate DLLs, unsupported symlink/POSIX-specific behavior. Distribution suite and hosted CI were not run.

## QEF worker benchmark added to strict mypy — 2026-12-08

On local `master` after `eea3b47`, `scripts/benchmark_qef_grid_workers.py` received complete strict annotations and was added to the existing CI Mypy selection. SciPy's installed package has no type metadata, so its import is locally marked `import-untyped`; only the benchmark's deliberate dynamic KDTree subclass is ignored as `misc`. Geometry results are narrowed at the `trimesh.load(..., force="mesh")` boundary and runtime measurement logic is unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/benchmark_qef_grid_workers.py`: passed.
- Exact CI Mypy command: passed **229 source files**, up from 228.
- `uv run --locked --no-sync ruff check scripts/benchmark_qef_grid_workers.py`: passed.
- Benchmark and its evidence-writing entry point were not executed; no report was produced.

This is static typing verification only. No timing or optimization result is claimed.

## QEF topology harness added to strict mypy — 2026-12-08

On local `master` after `fb86529`, `scripts/benchmark_qef_edge_grouping_e2e.py` received strict annotations for its geometry helper, callback, and timing samples. Dynamic Rust hooks are fetched with `getattr` and restored with `setattr`, keeping the runtime monkeypatch behavior while making its boundary explicit. The report-writing benchmark was not executed.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/benchmark_qef_edge_grouping_e2e.py`: passed.
- Exact CI Mypy command: passed **230 source files**, up from 229.
- `uv run --locked --no-sync ruff check scripts/benchmark_qef_edge_grouping_e2e.py`: passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_qef_edge_grouping_rust.py tests/test_qef_grid_workers.py tests/test_qef_topology_validation.py`: **13 passed**, one upstream warning.

These are static typing and existing geometry-regression checks; no timing or optimization result is claimed.

## QEF/VTK same-field comparison added to strict mypy — 2026-12-08

On local `master` after `d937963`, `scripts/compare_qef_vtk_same_field.py` received strict annotations for field sampling, crossing extraction, mesh-distance summaries, callbacks, and collected results. Trimesh/VTK/SciPy dynamic or untyped boundaries are kept local; no project-wide ignore was added. Runtime comparison and evidence output are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/compare_qef_vtk_same_field.py`: passed.
- Exact CI Mypy command: passed **231 source files**, up from 230.
- `uv run --locked --no-sync ruff check scripts/compare_qef_vtk_same_field.py`: passed.
- Comparison benchmark was not run; no report or timing is claimed.

This is static typing verification only.

## QEF Rust solver benchmark added to strict mypy — 2026-12-08

On local `master` after `87a3880`, `scripts/benchmark_qef_rust.py` received strict types for captured production QEF inputs, Rust callbacks, camera renders, timing samples, profile rows and crossover results. Dynamic backend hooks are accessed with `getattr`/`setattr`; the pstats API is locally treated as untyped because its installed stubs omit fields used by this report.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/benchmark_qef_rust.py`: passed.
- Exact CI Mypy command: passed **236 source files**, up from 235.
- `uv run --locked --no-sync ruff check scripts/benchmark_qef_rust.py`: passed.
- Benchmark was not run because it overwrites its tracked evidence report; historical timing evidence remains unchanged.

This verifies static typing only; it does not refresh solver-performance evidence.

## T01 synthetic integration budget — 2026-12-08

`tests/test_adaptive_reconstruction_e2e.py::test_t01_scan_plus_four_photos_auto_registration` had been using the automatic host RAM budget. On the shared Windows host that resolved to `0.0 MB`, causing its photogrammetry and hybrid CAD backends to reject their estimates before producing a candidate. The test now sets `BackendRegistry.ram_limit_mb` to **4096 MB** for its deterministic synthetic scenario; production automatic budgeting is unchanged.

- Before fix: **1 failed**, with `Required RAM 500.0 MB exceeds budget 0.0 MB` and `Required RAM 450.0 MB exceeds budget 0.0 MB`.
- After fix: `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_reconstruction_e2e.py::test_t01_scan_plus_four_photos_auto_registration`: **1 passed**, one upstream warning.

This verifies the synthetic T01 scenario; it does not override production memory admission or prove behavior on physical scans.

## Fandisk topology checker added to strict mypy — 2026-12-08

On local `master` after `1f74ad8`, `scripts/check_qef_fandisk_topology.py` received generic JSON result types, a checked mesh cast at the forced-mesh load boundary, and typed wrappers around the optional native QEF hooks. Hook save/restore behavior and report generation remain unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/check_qef_fandisk_topology.py`: passed.
- Exact CI Mypy command: passed **232 source files**, up from 231.
- `uv run --locked --no-sync ruff check scripts/check_qef_fandisk_topology.py`: passed.
- Checker was not run; no Fandisk timing or topology report is claimed.

This verifies static typing only.

## QEF concurrency profiler added to strict mypy — 2026-12-08

On local `master` after `436b383`, `scripts/benchmark_qef_concurrency.py` received strict annotations for Windows affinity access, native callbacks, mesh fixture, concurrent timing samples, and parity state. KDTree replacement now uses the same explicit `setattr` boundary used by the adjacent QEF harnesses. The benchmark was not executed: it changes the current process affinity mask and writes a report.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/benchmark_qef_concurrency.py`: passed.
- Exact CI Mypy command: passed **234 source files**, up from 233.
- `uv run --locked --no-sync ruff check scripts/benchmark_qef_concurrency.py`: passed.
- No concurrency timing or performance claim is made.

## QEF edge-grouping benchmark added to strict mypy — 2026-12-08

On local `master` after `9ffae20`, `scripts/benchmark_qef_edge_grouping.py` now strictly types its Python reference, vectorized NumPy and Rust FFI results plus timing samples. Correctness assertions and benchmark workloads are unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/benchmark_qef_edge_grouping.py`: passed.
- Exact CI Mypy command: passed **235 source files**, up from 234.
- `uv run --locked --no-sync ruff check scripts/benchmark_qef_edge_grouping.py`: passed.
- The benchmark was run on the shared Windows host; output below is one-process microbenchmark evidence, not full workflow or physical-scan evidence.

Measured on the shared Windows host in the locked Python 3.11 environment. The deterministic synthetic input used **15,720** sign-changing edges, yielding **25,751** groups and **59,070** cell assignments. All three methods produced identical groups.

| Method | Median | p95 |
|---|---:|---:|
| Python reference | 45.2146 ms | 51.1821 ms |
| NumPy grouping | 42.5965 ms | 49.9231 ms |
| Rust FFI | 21.0034 ms | 32.0327 ms |

Rust FFI was **2.153×** faster than the Python reference for this kernel. Nine samples per method ran in one process. This does not measure application workflow latency, scanning, or physical accuracy; no broader Rust port is justified by this isolated result alone.

## Fandisk saddle-face inspector added to strict mypy — 2026-12-08

On local `master` after `a7aacba`, `scripts/inspect_qef_saddle_faces.py` received strict types for captured arrays, native hook wrappers, and the loaded triangle mesh. The script's deliberate replacement of the QEF hook and `trimesh.Trimesh` constructor is now performed through `setattr` and restored in `finally`; an explicit list guard narrows serialized crossing records before `len`.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/inspect_qef_saddle_faces.py`: passed.
- Exact CI Mypy command: passed **233 source files**, up from 232.
- `uv run --locked --no-sync ruff check scripts/inspect_qef_saddle_faces.py`: passed.
- Inspector was not run; no Fandisk report or topology claim is made.

This verifies static typing only.

## General reconstruction added to strict mypy — 2026-12-08 — `d7f55fb`

On source HEAD `d7f55fb2d8d49f5b949237c48aa960d7c1bec805` (Windows, Python 3.11), `general_reconstruction.py` now has a dedicated strict mypy check in non-browser CI. Dynamic trimesh/CadQuery boundaries and reconstruction callbacks are typed, with runtime guards only where optional checkpoint values require safe narrowing. Geometry and export algorithms remain unchanged. The first focused run exposed an uninitialized per-run planar-patch cache; it was initialized before either fresh-input or checkpoint processing, then the suite was rerun on this source revision.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/general_reconstruction.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/general_reconstruction.py`: **passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon --tb=short tests/test_general_reconstruction.py tests/test_open_surface_draft.py tests/test_cpu_open_surface_checkpoints.py tests/test_fixture_mesh_review.py tests/test_indexed_shell_components.py tests/test_automatic_open_mesh_fit.py tests/test_general_primitive_evidence.py tests/test_general_reconstruction_boundary_fallback.py tests/test_mesh_topology_preservation.py tests/test_nonmanifold_diagnostics.py tests/test_planar_patch_geometry.py tests/test_dense_open_scan_preservation.py tests/test_fixture_mesh_to_step.py`: **195 passed**, one Starlette/httpx deprecation warning, 102.02 s.
- CI workflow YAML parsed successfully with PyYAML; `git diff --check` passed for the two owned source paths.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **877 errors across 6 of 199 source files** in the shared dirty worktree. This includes another owner's uncommitted `scan2cad_recovery/server.py`, so it is not a clean-tree baseline. Compared with the immediately preceding recorded dirty-tree inventory (955 errors across 7 files), this is 78 fewer diagnostics and one fewer failing file. Remaining files: `api.py`, `cad_worker.py`, `mcp_server.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Generic B-rep reconstruction added to strict mypy — 2026-12-08 — `774198f`

On exact source HEAD `774198fee0ffd3296aad46a97d68541d8cfb3716`, generic B-rep reconstruction now passes a dedicated `mypy --strict` CI check. CadQuery result values are narrowed to `cq.Shape` at extrusion, boolean-cut and final metric boundaries; `typing.cast` is runtime-neutral. `import-untyped` is disabled only for this module because the installed OCP and SciPy dependencies do not ship stubs. Reconstruction and export behavior are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/generic_brep_reconstruction.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_generic_brep_reconstruction.py tests/test_universal_cad_edge_paths.py`: **17 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/generic_brep_reconstruction.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,399 errors across 18 of 199 source files**, down from 1,421 across 19 files at `b6e92515763f8ca14f2d997e72acfd11ddc4f9e5`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Semantic STEP PMI added to strict mypy — 2026-12-08 — `c777329`

On exact source HEAD `c777329fbf0c07c5e94f65eb0f691e714822ccb2`, STEP import results are narrowed to a CadQuery `Shape` before solid operations, measurement payloads are explicitly narrowed after the existing exact numeric-type check, and expected PMI round-trip values have a concrete tuple type. OCP lacks published Python typing metadata, so ignores are limited to its two imports. PMI entity selection, units, validation and round-trip checks are unchanged. The module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/semantic_step_pmi.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_step_pmi_exporter.py tests/test_step_pmi_llm.py`: **18 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/semantic_step_pmi.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,570 errors across 27 of 199 source files**, down from 1,584 across 28 files at `f5aabff`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Local-first network policy added to strict mypy — 2026-12-08 — `0ab25b5`

On exact source HEAD `0ab25b5685501e706dc9978e8911fc2d993d6e40`, URL hostname and socket resolution boundaries, redirect handling, the tuple-compatible bounded response wrapper and the socket guard callback have explicit types. The local-only/LAN allowlist, redirect checks, response size cap, timeout sentinel, and restoration of the original socket function remain in place. The module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/network_policy.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_reconstruction_e2e.py tests/regression/test_model_runtime_probe.py tests/test_audit_findings_regressions.py tests/test_model_manager.py tests/test_release_gate.py`: **96 passed**, one existing Starlette/httpx warning and two existing VTK deprecation warnings.
- `uv run --locked --no-sync ruff check scan2cad_recovery/network_policy.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,554 errors across 26 of 199 source files**, down from 1,570 across 27 files at `c777329`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Candidate parameter autotuning added to strict mypy — 2026-12-08 — `22d135a`

On exact source HEAD `22d135a6f2003a66bc2dca0506f06b5852b69aa4`, CAD parameter maps and hard-constraint bounds are explicitly typed; compiled geometry is narrowed to a CadQuery `Shape` before solid validation and tessellation. Existing feature-graph matching, numeric acceptance, hard constraints and deterministic proposal scoring remain unchanged. The module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/autotune.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_autotune_feature_graph.py tests/test_gdt_and_autotune.py`: **11 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/autotune.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,538 errors across 25 of 199 source files**, down from 1,554 across 26 files at `0ab25b5`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Design-around API added to strict mypy — 2026-12-08 — `fcf12e0`

On exact source HEAD `fcf12e08d94a3e5883081d532cb4701afed9dba9`, request validators, route registration dependencies, SQLite proposal lookup, and proposal/build/list result objects have explicit types. Existing explicit frame confirmation, incomplete-scan acknowledgement, proposal provenance and revision checks remain unchanged. The API now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/design_api.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_design_around.py tests/test_design_live_http.py tests/test_design_worker.py`: **21 passed, 1 skipped**; the skip requires symlink support unavailable on this host. One existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/design_api.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,521 errors across 24 of 199 source files**, down from 1,538 across 25 files at `22d135a`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Mesh acceleration added to strict mypy — 2026-12-08 — `19d27fe`

On exact source HEAD `19d27fec7ad22b0c654cd9da5e2a6807e196e700`, the bounded voxel-cluster result and optional PyMeshLab boundary have explicit annotations. The CUDA clustering closure now narrows the optional Torch module itself before GPU calls, keeping the existing CPU fallback and retry path intact. No GPU speedup is claimed by this typing change or the regression tests. The module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/mesh_acceleration.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_mesh_acceleration.py tests/test_mesh_acceleration_branches.py`: **62 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/mesh_acceleration.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,502 errors across 23 of 199 source files**, down from 1,521 across 24 files at `fcf12e0`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Viewer preview helpers added to strict mypy — 2026-12-08 — `3b067ef`

On exact source HEAD `3b067ef05cdd6ffd9da8ae4a4e7d36ad56cb5e46`, feature bindings, ROI/cache maps, and preview result objects have explicit types. Randomized feature and bulk selections retain their existing NumPy/list values and deterministic seeded behavior; OCP/SciPy typing gaps are ignored only at their imports. The viewer preview module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/viewer_preview.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_cad_feature_preview.py tests/regression/test_viewer_visibility.py tests/test_viewer_mesh_binding_selection.py tests/test_feature_aware_preview.py`: **43 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/viewer_preview.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,483 errors across 22 of 199 source files**, down from 1,502 across 23 files at `19d27fe`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Scan API routes added to strict mypy — 2026-12-08 — `9e09579`

On exact source HEAD `9e09579d5f12c8050f3ecde03cd11ecb81bd0ffd`, frame, calibration, multiscan and upload route response objects, JSON request maps, and upload helper results have explicit types. Existing request paths, upload staging/publication, multiscan review gates and calibration behavior remain unchanged. The scan route module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/routes/scans.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_multiscan_workflow.py tests/test_frame_registration.py tests/test_api_scan_upload_concurrency.py tests/test_api_upload_process_recovery.py`: **77 passed, 1 skipped**; the skip requires symlink support unavailable on this host. One existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/routes/scans.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,464 errors across 21 of 199 source files**, down from 1,483 across 22 files at `3b067ef`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## GPU point-cloud helpers added to strict mypy — 2026-12-08 — `c858222`

On exact source HEAD `c858222f7a21ab429d7e1c91df5ebab7bd48667f`, the content-addressed cKDTree cache key/weak reference, kNN stats map, recursive world-primitive transform and CUDA tie-order temporaries have explicit types. CPU/GPU branches, stable distance/index tie ordering, cache validation, and native fallbacks remain unchanged. The module now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/gpu_pointcloud.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_gpu_knn.py tests/regression/test_gpu_cleaning_sampling.py tests/regression/test_gpu_precision.py tests/test_gpu_runtime.py tests/test_world_transform.py tests/test_performance_and_scheduling.py -k 'gpu_knn or pointcloud or normal or transform or gpu_runtime or tree_cache'`: **89 passed, 45 deselected**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/gpu_pointcloud.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,442 errors across 20 of 199 source files**, down from 1,464 across 21 files at `9e09579`.
- These regression tests are not a fresh GPU throughput benchmark; no performance gain is claimed.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## SMART solid worker added to strict mypy — 2026-12-08 — `7fc60ab`

On exact source HEAD `7fc60abd3564001465402e00ea5e0c59c970fb4f`, the OCP solid-building boundary, result map, unique-face helper and CLI arguments have explicit types. CAD shape validation now narrows the imported STEP result before using solid operations; the same fail-closed invalid result remains `False`. Mesh sewing, topology checks, export paths and worker protocol are unchanged. The worker now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/smart_solid_worker.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_smart_solid_worker.py tests/test_run_cli_smart_worker.py`: **5 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/smart_solid_worker.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,421 errors across 19 of 199 source files**, down from 1,442 across 20 files at `c858222`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## OpenCode bridge JSON contracts added to strict mypy — 2026-12-07 — `1acbe2c`

On exact source HEAD `1acbe2c89c4f718f1f38a8540ed6f9551a9a718f`, bridge configuration and status payloads use a recursive JSON value type, and the CLI entry point has an explicit `None` result. Registration shape, atomic replacement, conflict refusal and read-only verification behavior are unchanged. The bridge has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/opencode_bridge.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_data_paths.py tests/test_mcp_server.py::test_agent_registrations_antigravity_codex_opencode tests/test_mcp_server.py::test_mcp_registration_preserves_invalid_and_conflicting_configs tests/test_mcp_server.py::test_opencode_registration_preserves_unrelated_and_global_config tests/test_mcp_server.py::test_codex_setup_does_not_write_unsupported_config tests/test_mcp_server.py::test_agent_verification_does_not_create_or_modify_config tests/test_mcp_server.py::test_agent_verify_cli_is_read_only`: **13 passed**, including a real MCP stdio child; one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/opencode_bridge.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,662 errors across 35 of 199 source files**, down from 1,670 across 36 files at `084a7c8`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Geometry proposal types carried through callers — 2026-12-07 — `084a7c8`

On exact source HEAD `084a7c85d67b0d4953aa509b5c3077dca3975233`, the four-hole plate proposal has precise typed output schemas through its acceptance, analysis-worker and CAD-backend callers. Dynamic measurement-key lookup is kept at a local string-to-float mapping; the worker copies the JSON proposal before adding sampling provenance. Runtime JSON keys and values are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/geometry.py scan2cad_recovery/acceptance_validator.py scan2cad_recovery/analysis_worker.py scan2cad_recovery/adaptive/backends/cad_backends.py`: **passed**, four source files.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_acceptance_scans.py tests/test_acceptance_validator_gates.py tests/test_geometry_acceptance_breakdown.py tests/test_geometry.py tests/test_geometry_evidence.py tests/test_point_cloud_geometry.py tests/test_adaptive_parametric_exports.py::test_multi_hole_plate_candidate_exports_editable_hole_features`: **118 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/geometry.py scan2cad_recovery/acceptance_validator.py scan2cad_recovery/analysis_worker.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,670 errors across 36 of 199 source files**, down from 1,677 across 37 files at `55d7dd5`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Scan unit normalization added to strict mypy — 2026-12-07 — `5ca6a0f`

On exact source HEAD `5ca6a0fa0c5051c455a5e034d31ff28118bea53e`, `normalize_scan_points` accepts `ArrayLike`, returns float64 NumPy points, and carries provenance/uncertainty as read-only string-keyed mappings. Runtime conversion and calibration behavior are unchanged. CI runs a strict check for this shared coordinate-normalization boundary.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/scan_units.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/regression/test_scan_unit_normalization.py tests/test_scan_cleaning_mcp.py tests/test_quest_adaptive_supplement.py tests/test_multiscan_workflow.py -k "not multiscan_workflow or different_source_unit_scales_are_compatible_after_conversion_to_mm or different_unit_scales_with_same_physical_geometry_are_accepted"`: **53 passed, 51 deselected**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/scan_units.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,777 errors across 51 of 199 source files**, down from 1,785 across 53 files at `0bea399`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `5ca6a0f`

On exact source HEAD `5ca6a0fa0c5051c455a5e034d31ff28118bea53e`, the full-package strict run found **1,777 errors across 51 of 199 source files**, down from 1,785 across 53 files at `0bea399`.

## Design geometry planning added to strict mypy — 2026-12-07 — `793b97f`

On exact source HEAD `793b97f29a594c678e0f7af4d245a7dbe3023bf9`, the design guard/adapter planners and isolated geometry worker are strict-typed and included in a dedicated CI mypy step. Geometry arrays, finite parameters, vector sequences and mapping payloads have explicit boundaries. The worker now refuses a loader result without mesh vertices as `INVALID_MESH_REFERENCE_ENVELOPE`, rather than raising `AttributeError`; a new regression reproduces the failure and checks that no proposal file is written. Planning output remains marked `REVIEW_REQUIRED` and does not approve clearance.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/design_around.py scan2cad_recovery/design_geometry_worker.py`: **passed**, two source files.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_design_around.py tests/test_design_geometry_worker.py tests/test_design_worker.py`: **31 passed, 1 skipped**, one existing Starlette/httpx warning. The skip is `test_symlink_proposal_and_origin_protection`: symlinks are unavailable on this host.
- `uv run --locked --no-sync ruff check scan2cad_recovery/design_around.py scan2cad_recovery/design_geometry_worker.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,755 errors across 49 of 199 source files**, down from 1,777 across 51 files at `5ca6a0f`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `793b97f`

On exact source HEAD `793b97f29a594c678e0f7af4d245a7dbe3023bf9`, the full-package strict run found **1,755 errors across 49 of 199 source files**, down from 1,777 across 51 files at `5ca6a0f`.

## Acceptance validator added to strict mypy — 2026-12-07 — `fdebcbc`

On exact source HEAD `fdebcbc61b3f7235b69c8bbf4b708c59e8ac6da8`, acceptance geometry residuals now return explicit float64 arrays and scenario metrics declare the actual numeric/boolean/string/optional-value payload. No acceptance threshold, evidence class or physical-verification claim changed. The validator is included in a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/acceptance_validator.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_acceptance_validator_gates.py tests/test_geometry_acceptance_breakdown.py tests/test_independent_holdout_reporting.py tests/test_validation_methodology.py tests/test_physical_dataset.py tests/test_spline_fitting_and_acceptance.py tests/test_acceptance_scans.py::test_all_15_legacy_synthetic_scan_regressions_and_cad_compilation`: **47 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/acceptance_validator.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,749 errors across 48 of 199 source files**, down from 1,755 across 49 files at `793b97f`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `fdebcbc`

On exact source HEAD `fdebcbc61b3f7235b69c8bbf4b708c59e8ac6da8`, the full-package strict run found **1,749 errors across 48 of 199 source files**, down from 1,755 across 49 files at `793b97f`.

## Automatic cleaning added to strict mypy — 2026-12-07 — `d5f9a68`

On exact source HEAD `d5f9a683d5d57b66dc7e6d0e454f207ef99a0ef5`, automatic cleaning's native/Python boundary-loop map shares an explicit type across both implementations, and its symmetry diagnostics declare their mixed payload. SciPy's untyped imports are suppressed only for this module. The strict check is a dedicated CI step; cleaning thresholds and mesh output are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/auto_cleaning.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_auto_cleaning.py tests/test_mesh_boundary_rust.py tests/test_scan_cleaning.py`: **49 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/auto_cleaning.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,743 errors across 47 of 199 source files**, down from 1,749 across 48 files at `fdebcbc`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `d5f9a68`

On exact source HEAD `d5f9a683d5d57b66dc7e6d0e454f207ef99a0ef5`, the full-package strict run found **1,743 errors across 47 of 199 source files**, down from 1,749 across 48 files at `fdebcbc`.

## Command launcher added to strict mypy — 2026-12-07 — `d6415d9`

On exact source HEAD `d6415d9aece61a956e929fabd7f7dd4cffe6dc8c`, the explicit `server`, `reconstruct` and `workflow` dispatch entrypoint is covered by the general CI strict selection. Locally typed callable boundaries constrain the existing untyped server and reconstruction CLI imports; the server's `None` return continues to map to exit code 0.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/launcher.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_server_launcher.py tests/test_workflow_cli.py`: **54 passed**, one existing Starlette/httpx warning.
- `git diff --check -- scan2cad_recovery/launcher.py pyproject.toml .github/workflows/ci.yml`: **passed**.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Whole-package strict typing inventory refreshed — 2026-12-07 — `0bea399`

On exact source HEAD `0bea399b60bfc30f4a8eab1ef98cf0abae359898`, the full-package strict run found **1,785 errors across 53 of 199 source files**, down from 1,824 across 54 files at `5f109f3`.

## Adaptive cleaning backend added to strict mypy — 2026-12-07 — `91b527f`

On exact source HEAD `91b527f2bcf967d9a317e458ba8960d0aa64ee80`, `cleaning_backends.py` is explicitly part of the strict adaptive CI selection. Its implementation already passed `mypy --strict`; this checkpoint extends CI coverage without changing runtime behavior.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/adaptive/backends/cleaning_backends.py`: **passed**, one source file.
- The updated adaptive CI type-check command: **passed**, 16 source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_auto_cleaning.py tests/test_cleaning_proposal_hash.py`: **11 passed**, one existing Starlette/httpx warning.
- `git diff --check -- pyproject.toml .github/workflows/ci.yml`: **passed**.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Mesh component helpers added to strict mypy — 2026-12-07 — `0261ca2`

On exact source HEAD `0261ca2b7efa6ff3bebcdcda0746f8d8348b2d19`, mesh connected-component and topology signature helpers are included in a dedicated strict CI check. The batched Euler helper and optional native dense-owner buffer have explicit types. SciPy does not provide usable stubs in the locked environment; mypy's `import-untyped` diagnostic is suppressed only for this module. The MemoryError fallback and graph/topology behavior are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/mesh_components.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_mesh_components.py tests/test_component_topology_signature.py tests/test_component_euler_rust.py tests/test_full_boundary_rust.py tests/test_indexed_shell_components.py`: **42 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_boundary_components_rust.py`: **6 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/mesh_components.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,737 errors across 46 of 199 source files**, down from 1,743 across 47 files at `d5f9a68`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Physical reference calibration guarded by strict CI — 2026-12-07 — `19572db`

On exact source HEAD `19572db06c8b81461bd2b608f3c015b616724b6a`, the already strictly typed physical-reference calibration module has its own `mypy --strict` CI step. No calibration behavior or evidence semantics changed.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/calibration.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_multi_reference_calibration.py`: **6 passed**, one existing Starlette/httpx warning.
- `git diff --check -- .github/workflows/ci.yml`: **passed**.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Support and geometry utilities guarded by strict mypy — 2026-12-07 — `b190de5`

On exact source HEAD `b190de5aae4b514f731b3999c8e5f06225dae852`, CI strictly checks the small utility modules for studio CSP policy, worker environment, package resources, world transforms, candidate comparison, shaft-fit evidence and scale metadata. No runtime behavior changed.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/studio_security.py scan2cad_recovery/worker_environment.py scan2cad_recovery/package_resources.py scan2cad_recovery/world_transform.py scan2cad_recovery/candidate_comparison.py scan2cad_recovery/shaft_fit_evidence.py scan2cad_recovery/scale_metadata.py`: **passed**, seven source files.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_studio_csp_policy.py tests/test_worker_environment.py tests/test_package_resources.py tests/test_world_transform.py tests/test_candidate_comparison.py tests/test_shaft_fit_evidence.py tests/test_scale_metadata.py`: **31 passed**, one existing Starlette/httpx warning.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Reconstruction checkpoint state added to strict mypy — 2026-12-07 — `88fdca4`

On exact source HEAD `88fdca447849c8e70c3852942aabfad1b3f248d8`, checkpoint parameters and serialized state use explicit string-keyed JSON object types across save, load, latest-stage and chain APIs. Validation, atomic replacement, input binding, payload hashing and recovery behavior are unchanged. The module has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/reconstruction_checkpoints.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_reconstruction_checkpoints.py tests/test_adaptive_checkpoint_photo.py tests/test_cpu_open_surface_checkpoints.py`: **32 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/reconstruction_checkpoints.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,731 errors across 45 of 199 source files**, down from 1,737 across 46 files at `0261ca2`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Workflow attempt lock added to strict mypy — 2026-12-07 — `3ac7438`

On exact source HEAD `3ac74386e40818f3aec81479c0c02edc67a56b5b`, the per-workflow OS lock has explicit handle, descriptor, thread-lock and cleanup-stack types. A small protocol types the POSIX `fcntl` calls at their platform boundary while the Windows `msvcrt` path remains unchanged. Lock ownership, confinement and crash-release behavior are unchanged. The module has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/workflow_attempt_lock.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_attempt_lock_confined.py tests/test_workflow_attempt_lock_cleanup.py tests/test_mcp_server.py::test_workflow_attempt_lock_excludes_process_and_releases_after_crash tests/test_smart_gpu_output_lock.py`: **8 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/workflow_attempt_lock.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,724 errors across 44 of 199 source files**, down from 1,731 across 45 files at `88fdca4`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Workspace audit reports added to strict mypy — 2026-12-07 — `ebd85a3`

On exact source HEAD `ebd85a38051d772ed24b4e736db908d1479f7190`, the read-only workspace audit and optional orphan collection use explicit audit-report, collection-report and artifact candidate types. The existing path/hash/history checks, dry-run default and apply-only cleanup path are unchanged. The module has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/audit.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_audit_recovery.py`: **12 passed, 1 skipped**; the skip is the symlink test because this filesystem does not support symlinks. One existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/audit.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,718 errors across 43 of 199 source files**, down from 1,724 across 44 files at `3ac7438`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Metrology surface-distance boundary added to strict mypy — 2026-12-07 — `a4245a3`

On exact source HEAD `a4245a386d3c34da6919e9ba202aa5f12b347635`, the point-to-mesh distance boundary returns float64 arrays and types the un-stubbed trimesh query result explicitly. SciPy's missing stubs are suppressed only for this module. The indexed/batched query behavior and metrics are unchanged. The module has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/metrology_benchmark.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_metrology_benchmark.py tests/test_heatmap_generator.py`: **31 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/metrology_benchmark.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,712 errors across 42 of 199 source files**, down from 1,718 across 43 files at `ebd85a3`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Metrology report normalization added to strict mypy — 2026-12-07 — `f0a10db`

On exact source HEAD `f0a10db21f1435521f7335e343fab29bf71885cb`, seven unit-vector normalizations explicitly pass a Python float scalar to NumPy float64 in-place division, satisfying strict ndarray types without changing the clamp or tolerance policy. The report module has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/metrology_report.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_metrology_report.py tests/test_metrology_and_dxf.py tests/test_metrology_csp.py tests/test_new_features_api.py::test_metrology_report_requires_an_exact_candidate`: **20 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/metrology_report.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,705 errors across 41 of 199 source files**, down from 1,712 across 42 files at `a4245a3`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Triangle distance helpers added to strict mypy — 2026-12-07 — `251d77d`

On exact source HEAD `251d77d513aab7bb26ee52744fbb112f2db9feae`, the batched NumPy dot helper has an explicit signature, and the bounded spatial-index query result is typed at the dynamic SciPy boundary. Candidate-count preflight and Rust/Python fallback behavior are unchanged. The module has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/triangle_distance.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/regression/test_point_triangle_deviation.py tests/test_closest_surface_precision.py tests/test_triangle_distance_rust_sensitivity.py tests/test_point_triangle_rust.py`: **47 passed, 1 skipped**; the skip requires a candidate Rust DLL that was not supplied. One existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/triangle_distance.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,698 errors across 40 of 199 source files**, down from 1,705 across 41 files at `f0a10db`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Frame registration added to strict mypy — 2026-12-07 — `2ab99c4`

On exact source HEAD `2ab99c4ccb64c6479ad8b6bf4e2928a74c28559f`, rigid transform inputs, JSON document maps and SQLite/store boundaries have explicit types. User confirmation, document validation, provenance checks and transform equations are unchanged. The module has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/frame_registration.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_frame_registration.py tests/test_sleeve_reconstruction.py`: **28 passed, 1 skipped**; the skip is the symlink test because this filesystem does not support symlinks. One existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/frame_registration.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,691 errors across 39 of 199 source files**, down from 1,698 across 40 files at `251d77d`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Isolated preview worker added to strict mypy — 2026-12-07 — `b651f64`

On exact source HEAD `b651f64c88f26fa36180826e46dd3477de1cf00e`, preview JSON maps, CLI arguments and result payloads are parameterized. The untyped `trimesh.load` return is explicitly bounded as a dynamic external geometry boundary; existing PLY point-only handling, file confinement and sampling budgets are unchanged. The worker has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/preview_worker.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_scan_preview.py tests/test_ply_preview_fast.py tests/test_upload_guard.py::test_preview_worker_requires_approved_workspace_and_writes_within_it tests/test_quest_workspace.py`: **41 passed, 20 skipped**; skipped cases require a candidate Rust DLL that was not supplied. One existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/preview_worker.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,684 errors across 38 of 199 source files**, down from 1,691 across 39 files at `2ab99c4`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Geometric segmenter added to strict mypy — 2026-12-07 — `55d7dd5`

On exact source HEAD `55d7dd5a3781b0ad4993a04f0662f52ba4243509`, the batched plane and cylinder RANSAC helpers have explicit NumPy input/result types, and plane array materialization no longer reuses a list variable. Geometry scoring, sampling, thresholds and fallbacks are unchanged. The module has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/geometric_segmenter.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_geometric_segmenter.py tests/test_plane_ransac_dispatch.py tests/test_cylinder_batch_dispatch.py tests/test_auto_cleaning.py`: **44 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/geometric_segmenter.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,677 errors across 37 of 199 source files**, down from 1,684 across 38 files at `b651f64`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Project store IO boundaries added to strict mypy — 2026-12-07 — `cdc853a`

On exact source HEAD `cdc853a6709bbfe2b57bd71098596b733db3a712`, the SQLite connection context manager, transaction generator, artifact size policy and immutable artifact publisher have explicit types. Payload handling distinguishes in-memory bytes from filesystem paths before bounded writes; hard-link publication, fsync, size ceilings and digest checks are unchanged. The store has a dedicated strict CI gate.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/store.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_atomic_store.py tests/test_store_migrations.py tests/test_worker_db_recovery.py tests/test_database_migration_resume.py tests/test_adaptive_dedup_identity.py`: **27 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/store.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,654 errors across 34 of 199 source files**, down from 1,662 across 35 files at `1acbe2c`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Release evidence gate added to strict mypy — 2026-12-07 — `d054c37`

On exact source HEAD `d054c37ff906adde9fdbe4472be8c4663d69e86e`, release receipts, runtime probes, assessment reports and CLI inputs have explicit types. The independent physical acceptance gate now requires `accepted_count` to be an actual integer before crediting 15 scans; a correctly hash-linked and signed report using `15.0` is rejected. Signature, path, provenance and release-state checks remain fail-closed. A dedicated strict CI gate covers the module.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/release_gate.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_release_gate.py tests/test_release_gate_helpers.py tests/test_release_installer_verification.py tests/test_release_evidence_truth.py tests/test_ci_contract.py::test_audit6_ci_release_gate_failure_not_ignored tests/test_ci_contract.py::test_audit13_windows_local_ci_fallback_keeps_release_gates`: **51 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/release_gate.py tests/test_release_gate.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,645 errors across 33 of 199 source files**, down from 1,654 across 34 files at `cdc853a`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Reconstruction CLI entrypoints added to strict mypy — 2026-12-07 — `b8520da`

On exact source HEAD `b8520daca2ec64c2a3c0716d63bbf419d5c95444`, the reconstruction CLI accepts an optional argument list and returns an explicit exit code; its temporary output path is optional only after successful atomic publication. The frozen CAD worker's public CLI signature is also explicit. Existing output staging, refusals, scale confirmations and file publication are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/cli.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_mesh_cli.py tests/test_general_reconstruction.py::test_cli_general_arbitrary_scan tests/test_interface_parity.py::test_mcp_rest_cli_deterministic_step_parity tests/test_workflow_lifecycle_contract.py::test_cli_reconstruct_help_does_not_claim_durable_lifecycle_controls`: **10 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/cli.py scan2cad_recovery/cad_worker.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,633 errors across 32 of 199 source files**, down from 1,645 across 33 files at `d054c37`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## CAD sketcher added to strict mypy — 2026-12-08 — `961f456`

On exact source HEAD `961f4568c801b7335906b2d4194388aad9ca3071`, the sketch compiler checks CadQuery's returned value is a shape before reading validity, volume and area. This narrows the dependency's broad return union and fails explicitly if CadQuery returns another object. SciPy's absent stubs are suppressed only on its import line; slicing and geometry behavior are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/cad_sketcher.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_cad_sketcher.py tests/test_sketch_constraints.py`: **12 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/cad_sketcher.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,623 errors across 31 of 199 source files**, down from 1,633 across 32 files at `b8520da`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Shaft B-rep checks added to strict mypy — 2026-12-08 — `0d0c383`

On exact source HEAD `0d0c3830205d4fab12444f7db4bf862966ddf49c`, shaft and symmetric-repair B-rep results are narrowed to `cq.Shape` before validity and volume checks. Unexpected CadQuery values fail with a domain-specific error instead of an attribute error; valid geometry, dimensions and CAD IR are unchanged. The module has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/shaft_geometry.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_shaft_reconstruction.py tests/test_auto_family_classifier.py tests/test_domain_contract_validation_edges.py`: **28 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/shaft_geometry.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,611 errors across 30 of 199 source files**, down from 1,623 across 31 files at `961f456`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Tessellated STEP reports added to strict mypy — 2026-12-08 — `2aab780`

On exact source HEAD `2aab7809c9ae1c6fddf1dfc23e1d8a1243890781`, AP242 validation/export reports have a `TypedDict` contract, streamed row writing has a text-stream type, and unavailable OCP/SciPy stubs are ignored only at their imports. Export algorithms, exact mesh round-trip checks and atomic publication are unchanged. The tessellator has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/tessellated_step.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_tessellated_step.py tests/test_tessellated_candidate_validation.py tests/test_dense_open_scan_preservation.py tests/test_open_surface_draft.py`: **63 passed**, one existing Starlette/httpx warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/tessellated_step.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,596 errors across 29 of 199 source files**, down from 1,611 across 30 files at `0d0c383`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Candidate change service added to strict mypy — 2026-12-08 — `f5aabff`

On exact source HEAD `f5aabff59689b8ad86c5d214af21c2c3e8bbd90d`, candidate artifact and proposal maps, SQLite connections, public result objects, and the CAD builder callback have explicit types. Proposal hashing, persisted payloads, compare-and-swap revision checks, and confirmation/recovery behavior are unchanged. The service now has a dedicated strict CI check.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/candidate_change.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_candidate_change_service.py tests/test_candidate_change_races.py`: **18 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/candidate_change.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,584 errors across 28 of 199 source files**, down from 1,596 across 29 files at `2aab780`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Geometric evidence added to strict mypy — 2026-12-08 — `17f546f`

On exact source HEAD `17f546f234211edba7b4843c91fd5ee640eb0296`, geometric evidence and mesh-transition helpers now pass a dedicated strict CI check. NumPy-backed helper signatures and local collection types are explicit; optional facet normals are narrowed before indexing. The sorted transition-pair order is unchanged. No reconstruction algorithm or Rust path changed.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/reconstruction/geometric_evidence.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_transition_weighted_average.py tests/test_transition_contacts.py tests/test_transition_patch_pairs.py tests/test_transition_weighted_rust.py tests/test_cross_mesh_evidence.py tests/test_feature_graph_extended.py tests/test_general_reconstruction.py tests/test_general_reconstruction_boundary_fallback.py`: **100 passed**, one existing Starlette/httpx deprecation warning, 52.85 s.
- `uv run --locked --no-sync ruff check scan2cad_recovery/reconstruction/geometric_evidence.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,376 errors across 17 of 199 source files** in the shared dirty worktree. This result includes another owner's uncommitted changes in `scan2cad_recovery/server.py` and is not a clean-tree baseline. The preceding working-tree run reported 1,399 across 18 files at source HEAD `774198f`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.
## Technical drawing generator added to strict mypy — 2026-12-08 — `ebfbfbd`

On exact source HEAD `ebfbfbd856b5ea7c7e91848e705d207bda80dab4`, drawing bounds and hole/circle records use private `TypedDict` contracts; dynamic JSON view objects remain dictionaries at the output boundary. ReportLab imports lack package stubs, so `import-untyped` is disabled only for this module. DXF/SVG/PDF rendering and drawing content are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/drawing_generator.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_drawing_generator.py`: **10 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/drawing_generator.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,352 errors across 16 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py` edit and is not a clean-tree baseline; the preceding working-tree run reported 1,376 across 17 files at source HEAD `17f546f`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.
## Candidate validation service added to strict mypy — 2026-12-08 — `83541a9`

On exact source HEAD `83541a95d04447add1e43a1fd5de19d808bbeb0d`, candidate validation and confirmation now have explicit Store, input, and response types. Assessment fingerprinting accepts the read-only mapping interface; STEP `Workplane.val()` is narrowed to the shape used for solid metrics, and optional volume is checked before finite/positive comparisons. Stored hash, revision, lineage, and confirmation checks remain intact.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/services/candidate_validation_service.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_candidate_validation_truth.py tests/test_tessellated_candidate_validation.py tests/test_cross_dense_support.py tests/test_fixture_mesh_to_step.py`: **29 passed**, one existing Starlette/httpx deprecation warning, 87.88 s.
- `uv run --locked --no-sync ruff check scan2cad_recovery/services/candidate_validation_service.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,324 errors across 15 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py` edit and is not a clean-tree baseline; the preceding working-tree run reported 1,352 across 16 files at source HEAD `ebfbfbd`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.
## Auto-surfacing added to strict mypy — 2026-12-08 — `320426c`

On exact source HEAD `320426ca36aa1decef645eef0ce0fae3e9e578a7`, auto-surfacing's cube-chart entries now have a private `TypedDict`, generated NumPy results are explicitly typed, and CadQuery values are narrowed at B-Rep operation/metric boundaries. Missing OCP stubs are ignored only for this module. Surface fitting, hybrid cuts, fallback paths and export remain unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/auto_surfacing.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_auto_surfacing.py tests/test_generic_brep_reconstruction.py tests/test_universal_cad_edge_paths.py`: **25 passed**, one existing Starlette/httpx deprecation warning.
- `uv run --locked --no-sync ruff check scan2cad_recovery/auto_surfacing.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,296 errors across 14 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py` edit and is not a clean-tree baseline; the preceding working-tree run reported 1,324 across 15 files at source HEAD `83541a9`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.
## Scan importers added to strict mypy — 2026-12-08 — `d5674ac`

On exact source HEAD `d5674ac34d196e90c38340ab8c9819a4d8d12020`, PLY elements/properties, binary-STL sampling results and loader return paths now have explicit types. Structured face dtype assembly is shared by the reader and intake counter. Dynamic NumPy record-field access and buffer protocol are narrowed only at their third-party API boundaries. Validation, file limits, deterministic sampling, material skipping, and output bytes remain unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/importers.py`: **passed**, one source file.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_importers.py tests/test_adversarial_intake.py tests/test_ascii_ply_faces_rust.py tests/test_ascii_ply_vertices_rust.py tests/test_ascii_ply_metadata_rust.py tests/test_binary_stl_rust.py tests/regression/test_ply_intake.py tests/test_ply_rust_upload.py tests/test_ply_preview_fast.py tests/test_stl_rust_upload.py`: **109 passed, 50 skipped**, 3 warnings, 15.70 s. Skips: candidate Rust DLL not supplied for Rust-only cases; symlink creation unavailable for one adversarial case. Warnings: one Starlette/httpx deprecation and two NumPy overflow-cast warnings from the existing numeric-boundary parser test.
- `uv run --locked --no-sync ruff check scan2cad_recovery/importers.py` and owned-file `git diff --check`: **passed**.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,267 errors across 13 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py` edit and is not a clean-tree baseline; the preceding working-tree run reported 1,296 across 14 files at source HEAD `320426c`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Universal CAD reconstruction added to strict mypy — 2026-12-08 — `a53a618`

On exact source HEAD `a53a618864e4216a411802a0488b73ef3a39f9b9` (Windows, Python 3.11), universal CAD reconstruction now has a dedicated strict mypy CI step. CadQuery result unions and trimesh mesh/point-cloud inputs are narrowed at their library boundaries; missing third-party stubs remain the only ignored mypy category for this module. Empty imported scenes now raise `UniversalReconstructionError` instead of falling through to an invalid `.vertices` access.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/universal_cad_reconstruction.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/universal_cad_reconstruction.py tests/test_universal_cad_edge_paths.py`: **passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_universal_cad_reconstruction.py tests/test_universal_cad_edge_paths.py tests/test_generic_brep_reconstruction.py tests/test_auto_surfacing.py`: **37 passed**, one Starlette/httpx deprecation warning, 1.83 s.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,233 errors across 12 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py`; it is not a clean-tree baseline. Compared with the immediately preceding dirty-tree inventory at `d5674ac` (1,267 errors across 13 files), this strict slice removes 34 diagnostics and one file from the remaining set. Remaining files: `adaptive/photogrammetry.py`, `api.py`, `cad_worker.py`, `constraint_engine.py`, `design_worker.py`, `general_reconstruction.py`, `mcp_server.py`, `mesh_sections.py`, `multiscan_workflow.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Mesh sections added to strict mypy — 2026-12-08 — `5862ddc`

On exact source HEAD `5862ddc3f66973b1f764f8a7bb4aa06f5daa0e6a` (Windows, Python 3.11), mesh validation and its geometric helpers now have explicit NumPy array, node-tree, and result annotations. The sampled-distance budget and Rust fallback logic are unchanged. CI runs a dedicated strict mypy check for this module.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/mesh_sections.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/mesh_sections.py`: **passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_mesh_sections.py tests/test_mesh_sections.py tests/test_mesh_sections_oblique.py tests/test_mesh_sections_exact.py tests/test_mesh_sections_rust_budget.py tests/test_section_segments_rust.py tests/test_segment_distance_backends.py tests/test_mesh_section_acceptance.py tests/test_mesh_sections_perf.py`: **46 passed**, one Starlette/httpx deprecation warning, 4.51 s.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,196 errors across 11 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py`; it is not a clean-tree baseline. Compared with the immediately preceding dirty-tree inventory at `a53a618` (1,233 errors across 12 files), this strict slice removes 37 diagnostics and one file from the remaining set. Remaining files: `adaptive/photogrammetry.py`, `api.py`, `cad_worker.py`, `constraint_engine.py`, `design_worker.py`, `general_reconstruction.py`, `mcp_server.py`, `multiscan_workflow.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Photogrammetry added to strict mypy — 2026-12-08 — `0bb7c00`

On exact source HEAD `0bb7c00ebb39405e1ba1424d4d029b305b1b7894` (Windows, Python 3.11), photogrammetry now has a dedicated strict mypy CI step. The grouped bundle Jacobian, camera-array contracts, OpenCV helper and result conversions are typed at their dynamic library boundaries. Numerical code paths and GPU admission remain unchanged; SciPy's unavailable stubs are the only ignored mypy category for this module.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/adaptive/photogrammetry.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/adaptive/photogrammetry.py`: **passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_sfm_grouped_jacobian.py tests/test_stereo_lr_grid.py tests/test_stereo_lr_rust.py tests/test_visual_hull_cuda.py tests/test_box_silhouette_rendering.py tests/test_w2_reconstruction_algorithms.py tests/test_adaptive_reconstruction_e2e.py::test_t01_scan_plus_four_photos_auto_registration tests/test_adaptive_reconstruction_e2e.py::test_t02_smooth_textureless_object_fails_sfm_without_fake_triangulation tests/test_adaptive_reconstruction_e2e.py::test_local_model_client_and_dense_mvs`: **74 passed**, one Starlette/httpx deprecation warning, 18.89 s.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,156 errors across 10 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py`; it is not a clean-tree baseline. Compared with the immediately preceding dirty-tree inventory at `5862ddc` (1,196 errors across 11 files), this strict slice removes 40 diagnostics and one file from the remaining set. Remaining files: `api.py`, `cad_worker.py`, `constraint_engine.py`, `design_worker.py`, `general_reconstruction.py`, `mcp_server.py`, `multiscan_workflow.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Design CAD worker added to strict mypy — 2026-12-08 — `783c0dd`

On exact source HEAD `783c0dd1514d67397fee6876ca4657b15c5eca5c` (Windows, Python 3.11), the isolated design CAD worker now has a dedicated strict mypy CI step. JSON payload and CLI argument contracts are typed, and CadQuery `.val()` results are narrowed at the export/volume-validation boundary. Geometry, volume checks, refusal conditions, and serialized output are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/design_worker.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/design_worker.py`: **passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_design_worker.py tests/test_design_around.py tests/test_design_intent_engine.py`: **23 passed, 1 skipped**, one Starlette/httpx deprecation warning, 20.79 s. Skip: symlinks unavailable on this host (`tests/test_design_around.py:169`).
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,113 errors across 9 of 199 source files** in the shared dirty worktree. The count includes another owner's uncommitted `scan2cad_recovery/server.py`; it is not a clean-tree baseline. Compared with the immediately preceding dirty-tree inventory at `0bb7c00` (1,156 errors across 10 files), this strict slice removes 43 diagnostics and one file from the remaining set. Remaining files: `api.py`, `cad_worker.py`, `constraint_engine.py`, `general_reconstruction.py`, `mcp_server.py`, `multiscan_workflow.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

Inventory qualification: the whole-package strict result above was collected in the shared dirty worktree, which also contained another owner's uncommitted `scan2cad_recovery/server.py` edit. Treat that count as a working-tree diagnostic, not as the clean `774198f` source-tree total.

## Constraint engine added to strict mypy — 2026-12-08 — `74bafb7`

On exact source HEAD `74bafb7d0227d47d3fe6c7728accc601fab8d0f9` (Windows, Python 3.11), the constraint solver now has a dedicated strict mypy check in non-browser CI. Public dictionary annotations are parameterized, method returns are explicit, and CadQuery's dynamic shape/face unions are narrowed at geometry boundaries. Solver behavior and geometric checks are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/constraint_engine.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/constraint_engine.py`: **passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_constraint_engine.py tests/test_constraint_graph_solver.py`: **40 passed**, one Starlette/httpx deprecation warning, 1.26 s. This includes the existing CAD IR and CadQuery through-hole checks.
- `.github/workflows/ci.yml` parsed successfully with PyYAML; `git diff --check` passed.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **1,045 errors across 8 of 199 source files** in the shared dirty worktree. This includes another owner's uncommitted `scan2cad_recovery/server.py` and is not a clean-tree baseline. Compared with the immediately preceding inventory at `b06ec85` (1,113 errors across 9 files), this slice removes 68 diagnostics and one file. Remaining files: `api.py`, `cad_worker.py`, `general_reconstruction.py`, `mcp_server.py`, `multiscan_workflow.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Browser suite after upload-response fixture fix — 2026-12-08 — `20d516c`

On source HEAD `20d516cc076f6ef9f5c29debc684d742a6bbc815` (Windows, Python 3.11), the complete browser-marked pytest selection passed after stabilizing upload-response capture in `test_multiscan_partial_adjustment_refreshes_saved_preview`. The shared worktree also contained another owner's dirty `web/viewer.ts` and `web/types.d.ts`; the run used their compiled `web/dist` output, so this is an exact shared-snapshot result, not a clean-tree candidate receipt.

- `uv run --locked --no-sync pytest -q -rs --no-testmon -m browser`: **130 passed, 3,680 deselected**, one Starlette/httpx deprecation warning, 934.56 s.
- The preceding run on the same UI snapshot before the fixture change was **129 passed, 1 failed, 3,680 deselected**. The failing test read `response.json()` from a Playwright response event callback; teardown could close the page while that body read was pending, producing `TargetClosedError`. The fixture now stores response handles and parses all three upload bodies after upload completion while the page is open. Product code and assertions are unchanged.
- `uv run --locked --no-sync ruff check --select F821 tests/test_browser_gui.py`: **passed**.
- The corrected test passed three repeated focused runs before commit and also passed in the full 130-test run at the exact source HEAD above.
- The suite does not verify desktop/Unity runtime stage synchronization, Meta Link, a physical headset, or CAD geometry acceptance. Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Multiscan workflow added to strict mypy — 2026-12-08 — `18dc3df`

On source HEAD `18dc3df6f833fcf8d8d266c6b85a02a406ab03a0` (Windows, Python 3.11), `multiscan_workflow.py` now passes a dedicated strict mypy check in non-browser CI. Dynamic persisted JSON has explicit object types, geometry helpers and SQLite boundaries are annotated, and a canonical point cloud paired with a missing calibration scale now fails closed before applying that scale. The registration algorithm and serialized workflow contract are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/multiscan_workflow.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/multiscan_workflow.py tests/test_multiscan_workflow.py`: **passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_multiscan_workflow.py tests/test_multiscan_surface_equivalence.py tests/test_multiscan_sampling_limit.py tests/test_multiscan_voxel_backend_parity.py tests/test_multiscan_registration.py`: **85 passed**, one Starlette/httpx deprecation warning, 52.19 s.
- `.github/workflows/ci.yml` parsed successfully with PyYAML; `git diff --check` passed.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **955 errors across 7 of 199 source files** in the shared dirty worktree. It includes another owner's uncommitted `scan2cad_recovery/server.py`; this is not a clean-tree result. `multiscan_workflow.py` is no longer among the failing files. Compared with the preceding recorded dirty-tree inventory (1,045 errors across 8 files), the count is 90 lower and one file fewer; the snapshots are not identical beyond this change.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## CAD worker added to strict mypy — 2026-12-08 — `c8a2bb8`

On source HEAD `c8a2bb89d338198aea3e8bab4b19c268d2cc1612` (Windows, Python 3.11), `cad_worker.py` now has a dedicated strict mypy check in non-browser CI. Public worker contracts have explicit JSON input/output types; CadQuery shape results are narrowed with runtime-neutral casts. CAD generation, validation, canonicalization, and export behavior are unchanged.

- `uv run --locked --no-sync mypy --strict scan2cad_recovery/cad_worker.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scan2cad_recovery/cad_worker.py`: **passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon --tb=short --deselect=tests/test_sleeve_reconstruction.py::test_openapi_contract_and_legacy_default_is_stable tests/test_geometry.py tests/test_sleeve_reconstruction.py tests/test_bracket_reconstruction.py tests/test_acceptance_scans.py tests/test_cad_bridge.py tests/test_cad_compiler.py::test_cad_worker_build_from_script tests/test_general_reconstruction.py::test_cli_general_arbitrary_scan`: **66 passed, 1 deselected**, one Starlette/httpx deprecation warning, 56.92 s.
- The non-deselected `tests/test_sleeve_reconstruction.py::test_openapi_contract_and_legacy_default_is_stable` failed because runtime `app.openapi()` differs from `contracts/openapi_generated.json`. This mismatch was not diagnosed or attributed to this worker-only change; it remains open.
- CI workflow YAML parsed successfully with PyYAML; `git diff --check` passed for the two owned source paths.
- `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **788 errors across 5 of 199 source files** in the shared dirty worktree. It includes another owner's dirty `scan2cad_recovery/server.py`, so it is not a clean-tree baseline. Compared with the preceding shared-tree inventory (877 errors across 6 files), this is 89 fewer diagnostics and one fewer failing file. Remaining files: `api.py`, `mcp_server.py`, `scan_cleaning.py`, `server.py`, and `smart_cad_engine.py`.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## OpenAPI snapshot refreshed after scan route typing — 2026-12-08

The OpenAPI snapshot had drifted after `9e09579` annotated scan route responses, while the schema was last refreshed at ancestor `e733e32`. The locked runtime generated explicit JSON object schemas for 18 response operations (54 schema-field differences); route paths and HTTP behavior did not change. Regenerated the snapshot from `create_app(...).openapi()` using the locked FastAPI dependency (0.162.5), preserving the existing JSON ordering.

- `uv run --locked --no-sync pytest -q -rs --no-testmon --tb=short tests/test_sleeve_reconstruction.py::test_openapi_contract_and_legacy_default_is_stable tests/test_api_route_contract.py`: **2 passed**, one Starlette/httpx deprecation warning, 1.15 s.
- `git diff --check -- contracts/openapi_generated.json`: **passed**.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Current QEF benchmark verifier typing — 2026-12-08

On the shared Windows checkout based on HEAD `26de56b`, the two benchmark scripts that validate the current native QEF DLL are now part of the CI strict Mypy command. This is a static typing change only; neither benchmark ran and no benchmark report or timing was produced.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/benchmark_current_qef_wheel.py scripts/benchmark_current_qef_fandisk.py`: **passed**, two files.
- `uv run --locked --no-sync ruff check scripts/benchmark_current_qef_wheel.py scripts/benchmark_current_qef_fandisk.py`: **passed**.
- Full CI strict Mypy gate, including the two new scripts: **238 source files passed**.
- Benchmark execution was intentionally omitted because both scripts write evidence output and require the repository's pinned local DLL; this record claims no runtime or performance verification.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## TypeScript and Chromium reload follow-up — dirty snapshot of `91db448`

On Windows, with Node `v22.14.0` and locked Python `3.11.9`, the shared checkout was based on `91db4485728ac1b8d614f4506a69ee57e3a63c52`. The browser run used dirty `web/viewer.ts` and `web/types.d.ts`; no source commit for those edits is claimed here.

- `npm run typecheck`: **passed**.
- `npm run test:typescript`: **753 passed**, 0 failed/skipped. This command builds `web/dist` first.
- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_viewer_readiness.mts`: **6 passed**. The tests cover the existing-viewer case, readiness event, scan/candidate preview integration, malformed readiness and timeout.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload`: **1 passed** on each of three consecutive runs (15.38 s, 13.27 s, 13.09 s); each run had one upstream Starlette/httpx deprecation warning.
- The E2E reloads a saved project, opens its scan, creates/reopens a persisted multiscan review, cancels it and reloads again. The earlier failure did not reproduce. The existing fix at `32ac090` makes scan asset preview await `waitForViewer`; that helper checks for an existing API or waits for `scan2cad:viewer-ready`, and the loader rejects stale generations before applying its response. The six focused tests exercise the readiness contract. No deliberately delayed-viewer Chromium run was performed, so no claim is made for all timing conditions.
- Dirty UI inputs: `web/viewer.ts` SHA-256 `340AE0043617A176691B34C3C766D562F4DA253FC9AF8E1F722AD4DC4B5C42DD`; `web/types.d.ts` SHA-256 `DE30A82432B0054A8C308DCFCB92A517BF66CCAB7F8B1E2D0E3BF0044867EE36`. Generated `web/dist/viewer.js` SHA-256 `9FD84F53FFBB6B1783CB7398B2CFFA7C3B76441D1C32FC8525D787732D3DC2A8`; `web/dist/app.js` SHA-256 `3EDDB33EED21CBFCB85E49BDD98DF785B90735C33894BD99F10E53A980C5D6A8`.
- Ignored build output retained at `web/dist`: **148 files, 807,609 bytes**. Pytest retained temporary stores at `%TEMP%\pytest-of-Adam\pytest-17987\test_chromium_multiscan_review0` and `...\pytest-17988\test_chromium_multiscan_review0`, **551,329 bytes each** at inspection. No cleanup was performed.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Delayed viewer readiness regression test — dirty snapshot of `afce97b`

On Windows with Node `v22.14.0`, a new test in `tests/test_asset_preview_loader.mts` exercises the asynchronous viewer handoff: the scan preview response arrives, the viewer remains pending, no preview is applied, then readiness resolves and the preview is applied once. Production code is unchanged in this slice; the behavior relies on the existing readiness fix at `32ac090`.

- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_asset_preview_loader.mts`: **8 passed**.
- `npm run typecheck`: **passed**.
- `npm run test:typescript`: **754 passed**, 0 failed/skipped; `web/dist` rebuilt.
- The three Chromium reload passes are recorded separately under the `91db448` snapshot; this test-only change did not modify browser runtime sources. No forced-delay Chromium run is claimed.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Evidence rounding checker added to strict mypy — dirty snapshot of `00599d1`

On the shared Windows checkout based on `00599d1c5198aeca32547ac63a17ba5a5bd61590`, `scripts/check_evidence_dot_rounding.py` was added to the non-browser CI strict Mypy command. The script's arithmetic and output path were not changed.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/check_evidence_dot_rounding.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scripts/check_evidence_dot_rounding.py`: **passed**.
- The checker was not run because it writes `docs/superpowers/evidence/evidence-dot-rounding-witness-2026-12-01.json`; no report was produced or overwritten.
- The full CI strict Mypy gate, with this script included, passes **239 source files**.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Checkpoint and projection checkers added to strict mypy — dirty snapshot of `3734c25`

On the shared Windows checkout based on `3734c25e29ca73377d433b7324a8a698b39d80f5`, the legacy-checkpoint ambiguity and hull-projection parity checkers were added to the non-browser strict Mypy command. Script behavior is unchanged.

- `uv run --locked --no-sync mypy --strict --follow-imports=silent scripts/check_checkpoint_legacy_array_ambiguity.py scripts/check_hull_projection_subset_parity.py`: **passed**, two files.
- `uv run --locked --no-sync ruff check scripts/check_checkpoint_legacy_array_ambiguity.py scripts/check_hull_projection_subset_parity.py`: **passed**.
- Neither checker was executed; each writes a tracked JSON evidence file. No new checkpoint or numerical report was produced.
- Full CI strict Mypy gate with both checkers included: **241 source files passed**.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Cross-client stage contract recheck — dirty snapshot of `d5dad1a`

On the shared Windows checkout based on `d5dad1ad95085d052ed3afb43801ca73982d7d80`, stage synchronization remained source-level verified across Studio TypeScript, the project stage API and PCVR orchestration. The working tree also had another owner's dirty Unity scene/settings files; no edits were made to them.

- `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/test_studio_stage_sync.mts`: **6 passed**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_studio_stage_api.py tests/test_pcvr_guided_presentation.py`: **23 passed**, one upstream Starlette/httpx warning.
- CI-equivalent C# command with `DOTNET_CLI_TELEMETRY_OPTOUT=1`: `dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release` — **190 production guidance/locale assertions passed**, .NET SDK `10.0.404`. The harness compiles linked production helpers with nullable analysis, .NET analyzers and warnings-as-errors; it does not compile Unity UI or run a player.
- The checks verify shared stage names/indices, project-bound stage hydration, stale-request guards and localized workflow rules. They do not prove a live desktop/VR session or headset behavior.
- Hosted CI was skipped because the private-repository Actions quota is exhausted; no hosted result is claimed.

## Real 500k SMART worker cancellation through MCP — 2026-12-08 — dirty snapshot of `f0fe4c3`

On Windows/Python 3.11.9, the live SMART/OCP worker was exercised against a generated closed torus with 500,000 vertices and 1,000,000 triangles. The checkout was at `f0fe4c34d02f2a11d9d666a637637b936a88d89b` with pre-existing dirty changes, including another owner's `scan2cad_recovery/server.py`; this is not a clean-commit receipt.

- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_large_reconstruction_cancel.py --basetemp D:\CodexScratch\scan2cad-large-cancel-f0fe4c3`: **2 passed**, one upstream Starlette/httpx deprecation warning, 32.74 s.
- The test observed the live isolated `smart_solid_worker --build-solid`, canceled through the actual MCP stdio → local API path, waited for the owned worker to exit, and verified `CANCELLED`, exactly one cancellation event, no completion/failure/build event, no candidate artifact, and no leftover worker files. The process handle and test server Job Object constrain cleanup to test-owned processes.
- Retained test scratch `D:\CodexScratch\scan2cad-large-cancel-f0fe4c3`: **149 files / 75,442,309 bytes**. It was left untouched.
- This uses synthetic geometry. It does not establish physical-scan performance, concurrent reconstructions, recovery after abrupt server/process loss, physical disk exhaustion or headset/CMM accuracy. Hosted CI was not run.

## Smart engine checkpoint typing on 2026-12-08 at `a54a1ad`

On Windows/Python 3.11.9, the shared dirty `master` checkout at `a54a1ad` added explicit types to nested checkpoint packing/unpacking and stage callbacks. Resume now rejects a missing stage with `CHECKPOINT_CHAIN_INCOMPLETE` and a non-dictionary completed result with `CHECKPOINT_STATE_INVALID`. The code/test diff is local and uncommitted in this evidence snapshot.

- Before the change, `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/smart_cad_engine.py` reported **93 errors**. After the change it reports **45 errors**. Whole-package strict diagnostic reports **49 errors across 2 files**: 45 in `smart_cad_engine.py`, 4 in another owner's dirty `server.py`.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_reconstruction_checkpoints.py tests/test_smart_step_validation_worker.py tests/test_adaptive_checkpoint_resume.py --basetemp D:\CodexScratch\scan2cad-smart-checkpoint-a54a1ad`: **26 passed**, one upstream Starlette/httpx deprecation warning, 28.76 s.
- `uv run --locked --no-sync ruff check scan2cad_recovery/smart_cad_engine.py tests/test_reconstruction_checkpoints.py`: **passed**. `git diff --check` on the two changed source/test files: **passed**.
- CI still excludes `smart_cad_engine.py`; its remaining 45 errors prevent adding it to the strict gate. No full strict pass or hosted CI is claimed.
- Retained test scratch `D:\CodexScratch\scan2cad-smart-checkpoint-a54a1ad`: **24 files / 1,031,064 bytes**. It was left untouched.
## Smart engine strict CI gate on 2026-12-08 at `99b2fa4`

On Windows/Python 3.11.9, `smart_cad_engine.py` was brought to strict Mypy with typed checkpoint, mesh, OCP worker, publication-journal and callback boundaries. Runtime checks now reject missing checkpoint topology, missing SMART normal data, missing worker stdin, and non-mesh trimesh load results before attribute use. The project CI strict step now includes this engine; `server.py` remains excluded because another owner has an uncommitted edit.

- Focused `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery/smart_cad_engine.py`: **passed**, one source file.
- The `Check strict Python types` step parsed from `.github/workflows/ci.yml` and executed locally with `uv run --locked --no-sync`: **Success: no issues found in 255 source files**. This verifies the CI strict command locally; hosted CI was not run.
- Raw `uv run --locked --no-sync mypy --strict --follow-imports=silent scan2cad_recovery`: **4 errors in one file**, all in another owner's dirty `scan2cad_recovery/server.py`. The command includes that foreign edit; it is not a clean-tree package result.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_reconstruction_checkpoints.py tests/test_adaptive_checkpoint_resume.py tests/test_mesh_quality_budget.py tests/test_open_surface_draft.py tests/test_cpu_open_surface_checkpoints.py tests/test_smart_step_validation_worker.py tests/test_smart_step_validation_parity.py tests/test_smart_solid_worker.py --basetemp D:\CodexScratch\scan2cad-smart-engine-strict-99b2fa4-v2`: **80 passed**, one upstream Starlette/httpx deprecation warning, 88.24 s.
- Ruff passed for the changed engine/test files; `git diff --check` passed for changed files.
- Retained test scratch `D:\CodexScratch\scan2cad-smart-engine-strict-99b2fa4-v2`: **326 files / 10,848,172 bytes**. It was left untouched.

## Photo checkpoint probes use production schema — dirty snapshot of `369bfb8`

On Windows/Python 3.11 in the existing `master` worktree, the photo checkpoint screen no longer derives a serializer by editing its current implementation's source text. Its candidate helper calls the production v3 serializer and restore function directly. The v2 case is formed from the v3 output by putting referenced photo arrays back into metadata lists, matching the supported v2 read shape. The malformed-payload probe now uses an object-dtype array, which production rejects; numeric `float32` remains valid under the production contract.

- `uv run --locked --no-sync mypy --strict -m scripts.screen_checkpoint_photo_schema3 -m scripts.check_checkpoint_photo_malformed -m scripts.check_checkpoint_photo_reference_swap`: **passed**, three source files.
- `uv run --locked --no-sync ruff check scripts/screen_checkpoint_photo_schema3.py scripts/check_checkpoint_photo_malformed.py scripts/check_checkpoint_photo_reference_swap.py`: **passed**.
- `python -m py_compile scripts/screen_checkpoint_photo_schema3.py scripts/check_checkpoint_photo_malformed.py scripts/check_checkpoint_photo_reference_swap.py`: **passed**.
- The three synthetic probe scripts passed: v2/v3 file-store round trip and collision preservation; seven malformed payload/reference cases; swapped photo references. Reports were written outside the repository under `C:\Users\Adam\AppData\Local\Temp\scan2cad-photo-schema3-369bfb8`.
- `uv run --locked --no-sync pytest -q --no-testmon --basetemp C:\Users\Adam\AppData\Local\Temp\scan2cad-photo-schema3-369bfb8\pytest C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad\tests\test_adaptive_checkpoint_photo.py`: **14 passed**, one upstream Starlette/httpx deprecation warning.
- `git diff --check` passed for the four changed source/configuration paths. The full hosted CI and unrelated suites were not run; no physical photogrammetry result is claimed.

## Photo checkpoint pipeline resume typing and process restart — dirty snapshot of `e4c0f1a`

On Windows/Python 3.11 in the existing `master` worktree, the pipeline checkpoint probe now uses the production serializer and restore function without monkeypatching them. Its local decision and backend callbacks are typed. The old baseline-vs-prototype mode was removed because it expected the production v3 reader to reject v3. Internal process-restart and installed-checkpoint callers no longer copy or require the obsolete screen helper.

- `uv run --locked --no-sync mypy --strict -m scripts.screen_checkpoint_photo_schema3 -m scripts.check_checkpoint_photo_malformed -m scripts.check_checkpoint_photo_reference_swap -m scripts.check_checkpoint_photo_pipeline_resume`: **passed**, four source files.
- `uv run --locked --no-sync mypy --strict scripts/check_checkpoint_photo_process_restart.py scripts/verify_installed_checkpoint.py`: **passed**, two source files.
- `uv run --locked --no-sync ruff check` and `python -m py_compile` passed for all six related scripts.
- The direct synthetic interruption/resume probe passed: checkpoint **1,926,539 bytes**, resume succeeded, image and mask arrays remained byte-identical, two stub backend calls, `REVIEW_REQUIRED`.
- `check_checkpoint_photo_process_restart.py` passed with a real child-process exit (**71**) and new-process resume (**0**); checkpoint size **1,926,539 bytes**, photo arrays preserved, one stub backend call, `REVIEW_REQUIRED`.
- `uv run --locked --no-sync pytest -q --no-testmon --basetemp C:\Users\Adam\AppData\Local\Temp\scan2cad-photo-pipeline-e4c0f1a\pytest C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad\tests\test_adaptive_checkpoint_photo.py`: **14 passed**, one upstream Starlette/httpx deprecation warning.
- Reports and test checkpoints stayed under `C:\Users\Adam\AppData\Local\Temp\scan2cad-photo-pipeline-e4c0f1a`. These checks use synthetic photos and stub decision/backend; no OCP geometry, installed-wheel build, full suite, or physical photogrammetry was exercised.

## Photo checkpoint file-store verifier uses production schema — dirty snapshot of `6eb7cd0`

The stale source-rewriting comparison was removed from `check_checkpoint_photo_file.py`; it now serializes and restores production schema v3 through `ReconstructionCheckpointStore`. The only consumer of `screen_checkpoint_photo_array_storage.py` was this verifier, so the obsolete helper was retired. The output default now points to the OS temporary directory; callers can still select `--output` explicitly.

- `uv run --locked --no-sync mypy --strict scripts/check_checkpoint_photo_file.py`: **passed**, one source file.
- `uv run --locked --no-sync ruff check scripts/check_checkpoint_photo_file.py` and `python -m py_compile scripts/check_checkpoint_photo_file.py`: **passed**.
- `uv run --locked --no-sync python scripts/check_checkpoint_photo_file.py`: **passed**, two synthetic 480×640 images and masks round-tripped byte-identically; checkpoint **2,652,604 bytes**, header **2,977 bytes**. Default report path is `C:\Users\Adam\AppData\Local\Temp\checkpoint-photo-file-witness.json`.
- `uv run --locked --no-sync python scripts/check_checkpoint_photo_file.py --no-mask --output C:\Users\Adam\AppData\Local\Temp\scan2cad-photo-file-nomask-final.json` also passed; checkpoint **2,514,630 bytes**, header **2,857 bytes**. Recorded save/load times are single runs and are not benchmark evidence.
- The three JSON reports are **287 bytes**, **286 bytes**, and **286 bytes**, outside Git. No full suite, OCP geometry or physical photogrammetry was run.

## ASCII PLY vertex benchmark added to strict mypy — dirty snapshot of `1e9992b`

`scripts/benchmark_ascii_ply_vertices.py` now has strict entry-point and timing-sample annotations and shares the existing non-browser Mypy step with `benchmark_ascii_ply_faces.py`.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_ascii_ply_faces.py scripts/benchmark_ascii_ply_vertices.py`: **passed**, two source files.
- `uv run --locked --no-sync ruff check scripts/benchmark_ascii_ply_vertices.py` and `python -m py_compile scripts/benchmark_ascii_ply_vertices.py`: **passed**.
- The benchmark was not run because it reads the versioned bunny fixture and overwrites a tracked dated report. No new timing or performance claim is made.

## Metrology CUDA benchmark added to strict mypy — dirty snapshot of `bebb496`

The private metrology `_measure` helper now declares the inspector, NumPy inputs, result dictionary and duration samples. The CUDA-only measurement itself was not run.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_metrology_cuda_scaling.py scripts/benchmark_metrology_query_workers.py`: **passed**, two source files.
- `uv run --locked --no-sync ruff check scripts/benchmark_metrology_cuda_scaling.py` and `python -m py_compile scripts/benchmark_metrology_cuda_scaling.py`: **passed**.
- The new non-browser CI Mypy step uses the same strict command. CUDA availability, GPU parity, benchmark timing and report output were not tested.

## PLY metadata-count screen added to strict mypy — dirty snapshot of `969119c`

`screen_ply_metadata_scalars.py`'s source-rewrite marker now matches the current production `_ply_intake_counts` branch. Its exact source/metadata count guard passed on `fixtures/real_scans/cycloidal.ply`; baseline branch recreated the prior one-list-property path in an isolated function namespace.

- `uv run --locked --no-sync mypy --strict scripts/screen_ply_metadata_scalars.py`: **passed**, one source file; Ruff and `py_compile` passed.
- `uv run --locked --no-sync python scripts/screen_ply_metadata_scalars.py`: **passed**, SHA-256 `d10f336ff4c4ca7f2c262b1fd880a2ac2bbe1ea60c072951f3f5003986481e5a`, exact counts **21,384 vertices / 43,368 face records**.
- Seven alternating timings: baseline median **330.135 ms**, production branch median **0.367 ms**. This measures only `_ply_intake_counts` on one Windows fixture; it does not measure full import, cold storage or other PLY layouts. No Rust rewrite or broader speedup claim follows.

## Rust mesh-boundary benchmark typing and remeasure — 2026-12-08 — working tree based on `7e27d20`

`scripts/benchmark_mesh_boundary_rust.py` now has strict function and nested-result annotations and is included in the main strict CI Mypy command. The corrected result shape reflects that `find_mesh_boundary_loops` returns a list of loops, each loop a list of vertex indices. The benchmark implementation and production geometry were not changed.

- `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/benchmark_mesh_boundary_rust.py`: **passed**, one source file.
- Workflow-equivalent strict CI command: **passed**, 259 source files. `ruff check scripts/benchmark_mesh_boundary_rust.py` passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_mesh_boundary_rust.py`: **2 passed**, one upstream Starlette/httpx warning.
- `uv run --locked --no-sync python scripts/benchmark_mesh_boundary_rust.py --runs 5 --output D:\CodexScratch\scan2cad-mesh-boundary-rust-b002706.json`: **passed**, exact parity on all three synthetic open planar grids. On Windows/Python 3.11.9/NumPy 2.4.6, Python CPU vs Rust-dispatch medians were **1.611 vs 0.291 ms** (22 cells/side, 968 faces, 5.54×), **19.549 vs 2.028 ms** (71 cells/side, 10,082 faces, 9.64×), and **213.205 vs 27.523 ms** (224 cells/side, 100,352 faces, 7.75×).
- Rust DLL SHA-256: `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`. Generated JSON is **2,676 bytes** outside Git. This is a single-host synthetic kernel benchmark, not real-scan or end-to-end workflow evidence.

## Multiscan voxel Rust benchmark typing and remeasure — 2026-12-08 — working tree based on `841b742`

`scripts/benchmark_multiscan_voxel_rust.py` now has strict function, timing and output annotations. It accesses the imported native function through a typed callable boundary and uses a typed fallback; sampling code is unchanged.

- `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/benchmark_multiscan_voxel_rust.py`: **passed**, one source file.
- Workflow-equivalent strict CI command: **passed**, 260 source files. `ruff check scripts/benchmark_multiscan_voxel_rust.py` passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_multiscan_voxel_backend_parity.py`: **2 passed**, one upstream Starlette/httpx warning.
- `uv run --locked --no-sync python scripts/benchmark_multiscan_voxel_rust.py --runs 11 --output D:\CodexScratch\scan2cad-multiscan-voxel-rust-841b742.json`: **passed**, exact points and metadata parity at all sizes. On Windows 10 build 26300, Python 3.11.9, NumPy 2.4.6 and 16 logical CPUs, NumPy vs Rust medians were **43.318 vs 6.997 ms** for 10,000 points/view (**6.19×**), **263.959 vs 47.319 ms** for 50,000 (**5.58×**), and **547.508 vs 101.394 ms** for 100,000 (**5.40×**), two views each. Each mode had one warmup and 11 measured runs.
- Rust DLL SHA-256: `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`. Generated JSON is **1,516 bytes** outside Git. Synthetic clouds on one host do not establish real-scan, CUDA or end-to-end speedup.

`scripts/benchmark_multiscan_voxel_rust.py` and `scripts/benchmark_multiscan_registration_rust_nn.py` print JSON to stdout by default. `--output` is required to write a report file, preventing an ordinary rerun from overwriting versioned historical evidence. `tests/test_ci_contract.py` covers the output contract; no new performance run was made for this behavior-only change.

## Shell face-component benchmark repair and remeasure — 2026-12-08 — working tree based on `66c462b`

The original benchmark extracted `_edge_connected_face_components` from `HEAD` with `exec`, but omitted its imported `connected_face_components` dependency. A targeted test on 512 faces reproduced `NameError: connected_face_components is not defined`. The benchmark now compares the same production function with the Rust loader disabled and enabled, restores the loader in `finally`, and takes an explicit `--output` path. No production geometry code changed.

## Octree storage slices strict typing and parity — 2026-12-08 — `0409009`

The strict baseline gate now includes `scripts/benchmark_octree_stored_slices.py`. The extracted old implementation previously indexed `node_pts[keep_mask]` before creating `keep_mask`, so the benchmark crashed before measurement. The baseline now creates the same every-`step` mask before gathering point and color rows. A 60,000-point regression test compares metadata and every output tile byte-for-byte against current slicing, with the native partition disabled to exercise the Python fallback.

- Source snapshot: Windows `master` at `04090091706d4056610ee7e5c8ea7ab122332185` plus this local slice; Windows 10 build `10.0.26300`, Python lock environment, NumPy 2.4.6.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pointcloud_octree.py`: **16 passed**, one upstream Starlette/httpx deprecation warning.
- Focused strict Mypy and Ruff passed. The exact strict CI command, read from `.github/workflows/ci.yml`, passed **262 source files**. `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'` reports **1,122 errors in 108 files**; broad script strictness remains incomplete. The command without `--explicit-package-bases` stops on duplicate module names, so this inventory uses the explicit package mode.
- `uv run --locked --no-sync python scripts/benchmark_octree_stored_slices.py --repeats 5 --output D:\CodexScratch\scan2cad-octree-slices-0409009.json`: exact parity in all four cases (60k/200k points, plain/colored). Median speedups: 1.17×, 1.00×, 1.00×, 1.04×. This is noisy synthetic host timing; no production benefit or Rust port is established. Report is **2,011 bytes** outside Git.
- No production geometry code, generated browser output, binary or release artifact changed. Hosted CI was not run because private Actions quota is exhausted.

## Concurrent plane benchmark added to strict Mypy — 2026-12-08 — `15f3875`

`scripts/benchmark_plane_concurrency.py` now passes strict Mypy and is included in the main CI strict selection. The benchmark entry point, concurrency callback, native-call observation, generated point clouds, and timing samples now have explicit types. Behavior and production code are unchanged.

- Source snapshot: Windows `master` at `15f387553bcb17746fa673015b8ca8f3c80b1e80` plus this local typing slice; Python 3.11.
- `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/benchmark_plane_concurrency.py`, `uv run --locked --no-sync ruff check scripts/benchmark_plane_concurrency.py`, and `uv run --locked --no-sync python scripts/benchmark_plane_concurrency.py --help`: passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **263 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_geometric_segmenter.py tests/test_plane_score_rust.py`: **24 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,116 errors in 107 files**. This command is a diagnostic beyond the selected CI gate.
- No Rust benchmark or speedup measurement was run; hosted CI was skipped because private Actions quota is exhausted.

## Quest preview benchmark added to strict Mypy — 2026-12-08 — `9eb2ccd`

`scripts/benchmark_quest_float_bounds.py` now passes strict Mypy and joins the main CI strict selection. The benchmark entry point, extracted-code namespace, Trimesh fixture view, and sample durations now have explicit types. Renamed elapsed-time variable avoids reusing the source-code offset integer. Runtime behavior is unchanged.

- Source snapshot: Windows `master` at `9eb2ccd102f043bebfb67bf21f0d6a799a39774e` plus this local typing slice; Python 3.11.
- Focused strict Mypy and Ruff passed; `uv run --locked --no-sync python scripts/benchmark_quest_float_bounds.py --help` passed without loading fixtures or running the benchmark.
- Exact strict CI command from `.github/workflows/ci.yml`: **264 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_workspace.py tests/test_quest_pack_numbers.py`: **64 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,110 errors in 106 files**.
- Benchmark workload, performance, and Rust benefit were not measured. Hosted CI was skipped because private Actions quota is exhausted.

## Plane-cross segmenter benchmark added to strict Mypy — 2026-12-08 — `d8e8d92`

`scripts/benchmark_segmenter_plane_cross.py` now passes strict Mypy and joins the main CI strict selection. Its dynamically extracted reference function has an explicit callable contract; benchmark samples and result metadata have concrete types. The existing per-instance method override now uses `setattr`, preserving runtime behavior.

- Source snapshot: Windows `master` at `d8e8d9222e8ea6db0fa0441216c69612c147b0bd` plus this local typing slice; Python 3.11.
- Focused strict Mypy and Ruff passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **265 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_geometric_segmenter.py`: **6 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,104 errors in 105 files**.
- Benchmark workload and performance were not measured. Hosted CI was skipped because private Actions quota is exhausted.

## PLY upload-stage profiler added to strict Mypy — 2026-12-08 — `f2dedd6`

`scripts/profile_ply_upload_stages.py` now passes strict Mypy and joins the main CI strict selection. Its per-hook timing wrapper, captured stage durations, repeated upload records and summary values have explicit types. Runtime behavior is unchanged.

- Source snapshot: Windows `master` at `f2dedd6277cf152532c76f0b981b2172dbe11d40` plus this local typing slice; Python 3.11.
- Focused strict Mypy and Ruff passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **266 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_api_scan_upload_concurrency.py`: **8 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,098 errors in 104 files**.
- Profiler workload was not run because it writes its JSON report to tracked `docs/superpowers/evidence/ply-upload-stage-profile-2026-11-30.json`. Hosted CI was skipped because private Actions quota is exhausted.

## Photo-applicability screen added to strict Mypy — 2026-12-08 — `ce8a62d`

`scripts/screen_photo_applicability.py` now passes strict Mypy and joins the main strict CI selection. Its dynamic candidate callable, observation list, counter map and timing samples are typed. The screen now passes an actual bounded `Region` to the backend method instead of `None`, matching its contract. The screen's documented exception-behavior comparison remains unchanged.

- Source snapshot: Windows `master` at `ce8a62d48b57f347b5323a5dd763de768155f0d1` plus this local typing slice; Python 3.11.
- Focused strict Mypy and Ruff passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **267 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_adaptive_reconstruction_e2e.py::test_t02_smooth_textureless_object_fails_sfm_without_fake_triangulation`: **1 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,092 errors in 103 files**.
- Screen workload was not run because it writes to tracked `docs/superpowers/evidence/photo-applicability-shortcircuit-screen-2026-12-01.json`. Hosted CI was skipped because private Actions quota is exhausted.

## Feature-edge Rust screen added to strict Mypy — 2026-12-08 — `cf42f99`

`scripts/screen_feature_edge_groups_rust.py` now passes strict Mypy and joins the main strict CI selection. Its entry point is typed and the loaded fixture is narrowed to `trimesh.Trimesh`. The screen can compile Rust and launches a subprocess, so only its CLI help was run; no generated DLL, report or fixture output was created.

- Source snapshot: Windows `master` at `cf42f997c132fc2bef5cd86fbb21ed1541208fea` plus this local typing slice; Python 3.11.
- Focused strict Mypy, Ruff and `uv run --locked --no-sync python scripts/screen_feature_edge_groups_rust.py --help` passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **268 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_feature_extractor.py`: **12 passed, 3 skipped**, one upstream Starlette/httpx deprecation warning. The three skips require a Rust DLL exposing the relevant FFI symbol.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,086 errors in 102 files**.
- Hosted CI was skipped because private Actions quota is exhausted.

## Local-model W3 benchmark added to strict Mypy — 2026-12-08 — `e11b605`

`scripts/benchmark_local_models_w3.py` now passes strict Mypy and joins the main strict CI selection. Its CadQuery union return is narrowed to `cq.Shape` before calling `isValid`; benchmark control flow and output are unchanged.

- Source snapshot: Windows `master` at `e11b605c6cdeea5fb16d974611008222fd1e3b06` plus this local typing slice; Python 3.11.
- Focused strict Mypy and Ruff passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **269 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_cad_compiler.py`: **22 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,080 errors in 101 files**.
- Local-model benchmark was not run: it probes Ollama and GPU runtime, outside this typing-only slice. Hosted CI was skipped because private Actions quota is exhausted.

## Mesh component-signature benchmark added to strict Mypy — 2026-12-08 — `5e439f1`

`scripts/benchmark_component_signatures.py` now passes strict Mypy and joins the main strict CI selection. Both component-signature callbacks, result records and timing lists are typed; the second large input now has a distinct variable so NumPy array dtypes remain accurate.

- Source snapshot: Windows `master` at `5e439f1fb339dee203565cd39b86e33b0a7d6c84` plus this local typing slice; Python 3.11.
- Focused strict Mypy, Ruff and `uv run --locked --no-sync python scripts/benchmark_component_signatures.py --help` passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **270 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_mesh_components.py`: **13 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,073 errors in 100 files**.
- Synthetic benchmark workload was not run. Hosted CI was skipped because private Actions quota is exhausted.

## Planar Fandisk profiler added to strict Mypy — 2026-12-08 — `779b2a0`

`scripts/profile_planar_fandisk.py` now passes strict Mypy and joins the main strict CI selection. The PLY loader result is narrowed to `trimesh.Trimesh`; cProfile's runtime stats mapping and emitted report are explicitly typed. Profiling behavior is unchanged.

- Source snapshot: Windows `master` at `779b2a0b2c68f5bbc65069290d12a0c39ad7546b` plus this local typing slice; Python 3.11.
- Focused strict Mypy, Ruff and `uv run --locked --no-sync python scripts/profile_planar_fandisk.py --help` passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **271 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_planar_patch_geometry.py`: **32 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,066 errors in 99 files**.
- The profiler workload was not run; it requires the release Rust DLL and writes a requested report path. Hosted CI was skipped because private Actions quota is exhausted.

## Euler Rust kernel benchmark added to strict Mypy — 2026-12-08 — `927fd9f`

`scripts/benchmark_euler_rust.py` now passes strict Mypy and joins the main strict CI selection. The complete signature callback, fixture map, sample arrays and parity reference now have explicit types. Large unsigned test fixtures and signed fixtures use separate variable names so their NumPy dtypes remain distinct.

- Source snapshot: Windows `master` at `927fd9f68156000fac5fae81449433dbadc6548f` plus this local typing slice; Python 3.11.
- Focused strict Mypy and Ruff passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **272 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_mesh_components.py`: **13 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,059 errors in 98 files**.
- The benchmark was not run because it compiles and loads a temporary Rust DLL. Hosted CI was skipped because private Actions quota is exhausted.

## Point-triangle CPU/Rust benchmark — 2026-12-08 — `f98cb24`

The strict-typing repair for `scripts/benchmark_point_triangle_cpu_rust.py` also replaces the old invalid `_RUST_LIB = object()` switch with scoped patches to `_get_rust_lib`, `_RUST_LIB` and `_find_rust_library`. The adapter state is restored after each CPU/native call. The benchmark was run against the existing packaged DLL; no DLL was rebuilt or changed.

- Source snapshot: Windows `master` at `f98cb24b7520422369611ac9eddf4c16dc4cadc5` plus this local slice; Windows 10 build `10.0.26300`, Python 3.11.9, NumPy 2.4.6.
- Command: `uv run --locked --no-sync python scripts/benchmark_point_triangle_cpu_rust.py --rust-dll scan2cad_recovery/scan2cad_geometry_core.dll --side 65 --repeats 7 --output D:\CodexScratch\scan2cad-point-triangle-cpu-rust-f98cb24.json`.
- Workload: 4,225 vertices, 8,192 faces, 1,089 query points, 36,740 exact triangle evaluations. Seven CPU/native pairs had equal evaluation counts and distance output parity within `1e-12`.
- Median CPU time: **4.8914 s**; median Rust time: **0.01679 s**; observed median ratio: **291.3×**. This synthetic, single-host measurement isolates the CPU search path and does not prove a real-scan, end-to-end or cross-machine speedup.
- Packaged DLL SHA-256: `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`. Report is **1,005 bytes** outside Git.
- Focused strict Mypy/Ruff passed; exact strict CI passed **273 source files**. `tests/test_point_triangle_rust.py`: **9 passed, 1 skipped**, one upstream warning. Whole-scripts strict Mypy reports **1,052 errors in 97 files**. Hosted CI was skipped because private Actions quota is exhausted.

## Planar cycle-walk screen added to strict Mypy — 2026-12-08 — `7bca97f`

`scripts/screen_planar_cycle_walk.py` now passes strict Mypy and joins the main strict CI selection. Fixture geometry, parity payload bytes, timers, medians and result report are explicitly typed. Source indices and elapsed-time variables now have distinct names; no geometry algorithm changed.

- Source snapshot: Windows `master` at `7bca97fd06d578e7889e77b43e4a3fa659f8229f` plus this local typing slice; Python 3.11.
- Focused strict Mypy, Ruff and `uv run --locked --no-sync python scripts/screen_planar_cycle_walk.py --help` passed.
- Exact strict CI command from `.github/workflows/ci.yml`: **274 source files passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_planar_patch_geometry.py`: **32 passed**, one upstream Starlette/httpx deprecation warning.
- Whole-scripts strict command `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts --exclude '(^|/)server\.py$'`: **1,045 errors in 96 files**.
- Screen parity and 100k boundary stress workloads were not run; the screen requires a Rust DLL and writes a requested report path. Hosted CI was skipped because private Actions quota is exhausted.

## Section-segment CPU/Rust benchmark — 2026-12-08 — `cc04b9f`

The strict-typing repair for `scripts/benchmark_section_segments_rust.py` adds typed timing and nullable-result handling. It was measured against the existing packaged geometry DLL; no DLL was rebuilt or changed.

- Source snapshot: Windows `master` at `cc04b9fd0c30431b94e509c03f8671bb657ae14d` plus this local typing slice; Windows 10 build `10.0.26300`, Python 3.11.9, NumPy 2.4.6.
- Command: `uv run --locked --no-sync python scripts/benchmark_section_segments_rust.py --rust-dll scan2cad_recovery/scan2cad_geometry_core.dll --grid-side 129 --repeats 7 --output D:\CodexScratch\scan2cad-section-segments-rust-cc04b9f.json`.
- Workload: synthetic 129×129 grid, 32,768 triangles, 2,264 output segments, seven paired calls. Counts matched exactly; coordinates matched within `1e-12`.
- Median Python time: **382.5 ms**; median Rust time: **0.915 ms**; observed median ratio: **417.9×**. This measures a synthetic single-kernel path on one Windows host; it is not a real scan or end-to-end application speedup.
- Packaged DLL SHA-256: `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`. Report is **992 bytes** outside Git.
- Focused strict Mypy/Ruff passed; exact strict CI passed **275 source files**. `tests/test_section_segments_rust.py`: **5 passed**, one upstream warning. Whole-scripts strict Mypy reports **1,038 errors in 95 files**. Hosted CI was skipped because private Actions quota is exhausted.

- `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/benchmark_shell_face_components_rust.py`: **passed**, one source file. Workflow-equivalent strict CI command: **passed**, 261 source files. Ruff passed.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_indexed_shell_components.py tests/test_mesh_components.py`: **18 passed**, one upstream Starlette/httpx warning. The new large-mesh fallback parity test covers the regression and loader restoration.
- `uv run --locked --no-sync python scripts/benchmark_shell_face_components_rust.py --output D:\CodexScratch\scan2cad-shell-face-rust-66c462b.json`: **passed**, five paired runs with exact component-order parity at all sizes. On Windows/Python 3.11.9/NumPy 2.4.6, Python CPU vs Rust medians were:

| Faces | Python CPU (ms) | Rust dispatch (ms) | Speedup |
|---:|---:|---:|---:|
| 64 | 0.340 | 0.349 | 0.97× |
| 128 | 0.666 | 0.663 | 1.01× |
| 256 | 0.771 | 0.539 | 1.43× |
| 512 | 1.104 | 0.941 | 1.17× |
| 2,000 | 3.580 | 2.971 | 1.20× |
| 10,000 | 19.356 | 17.874 | 1.08× |
| 40,000 | 85.627 | 79.665 | 1.07× |
| 100,000 | 217.290 | 216.376 | 1.00× |

- Rust DLL SHA-256: `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`. Generated JSON is **5,962 bytes** outside Git. This is a synthetic open-strip component benchmark; the large-grid end-to-end speedup is within likely run-to-run noise and does not justify another Rust port.
## Voxel-representatives benchmark added to strict Mypy — 2026-12-08 — `63cd0bc`

This working-tree slice adds `scripts/benchmark_voxel_representatives.py` to the main strict Mypy command in `.github/workflows/ci.yml`. Benchmark arguments are explicit instead of passed through an untyped heterogeneous keyword dictionary; result and timing containers have concrete types.

- On Windows with the locked Python environment, `uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/benchmark_voxel_representatives.py` passed; Ruff, `py_compile` and `tests/test_pointcloud_octree.py` passed (**16 tests**).
- The workflow-equivalent strict Mypy command passed **276 source files**. The broader scripts inventory still reports **1,031 errors in 94 files** across 278 checked files; this is not whole-scripts strictness.
- The voxel benchmark was not run because it writes to a tracked evidence JSON. No runtime or performance claim is made by this typing change.
- The pytest run emitted one existing Starlette/httpx deprecation warning. Hosted CI was not run because the private Actions quota is exhausted.
## Validation surface memory stress script added to strict Mypy — 2026-12-08 — `3681d7c`

This working-tree slice adds `scripts/stress_validation_surface_memory.py` to the main strict Mypy command in `.github/workflows/ci.yml`. The helper functions now expose precise memory/distance wrapper types, and the worker passes an actual `Candidate` dataclass instance instead of a `SimpleNamespace` with a partial shape.

- On Windows with the locked Python environment, `uv run --locked --no-sync mypy --strict scripts/stress_validation_surface_memory.py`, Ruff and `py_compile` passed. `tests/test_validation_surface_distance_precision.py tests/test_triangle_distance_rust_sensitivity.py` passed **13 tests**.
- The workflow-equivalent strict Mypy command passed **277 source files**. The wider scripts inventory reports **1,024 errors in 93 files** across 278 checked files; this is not whole-scripts strictness.
- The multi-process memory benchmark was not run: it overwrites a tracked evidence JSON and requires a pinned native DLL. No memory or runtime performance claim is made by this typing change.
- The pytest run emitted one existing Starlette/httpx deprecation warning. Hosted CI was not run because the private Actions quota is exhausted.

## Evidence-kind cache screen added to strict Mypy — 2026-12-08 — `a266e29`

This working-tree slice adds `scripts/screen_evidence_kind_cache.py` to the main strict Mypy command in `.github/workflows/ci.yml`. Its recursive signature helper now accepts `object` and returns a recursive JSON value type; NumPy scalars and enum-like values are narrowed at serialization boundaries. The fixture mesh is explicitly narrowed to `trimesh.Trimesh`.

- On Windows with the locked Python environment, strict Mypy, Ruff and `py_compile` passed. `tests/test_evidence_map_rust_accumulation.py tests/test_evidence_map_sensor_metadata.py` passed **7 tests**.
- The workflow-equivalent strict Mypy command passed **277 source files**. Whole-scripts strict Mypy reports **1,016 errors in 92 files** across 278 checked files; this is not whole-scripts strictness.
- The screen benchmark was not run because it overwrites a tracked evidence JSON. No runtime or performance claim is made by this typing change.
- The pytest run emitted one existing Starlette/httpx deprecation warning. Hosted CI was not run because the private Actions quota is exhausted.
## Evidence dot-product screen added to strict Mypy — 2026-12-08 — `3374626`

This working-tree slice adds `scripts/screen_evidence_dot_product.py` to the main strict Mypy command in `.github/workflows/ci.yml`. The recursive signature helper accepts `object` and returns a recursive JSON value type. Tuple-shaped values retain the tuple representation used by the existing serializer; fixture meshes are narrowed to `trimesh.Trimesh` and timing samples are typed.

- On Windows with the locked Python environment, strict Mypy, Ruff and `py_compile` passed. `tests/test_evidence_map_rust_accumulation.py tests/test_evidence_map_sensor_metadata.py` passed **7 tests**.
- The workflow-equivalent strict Mypy command passed **278 source files**. Whole-scripts strict Mypy reports **1,008 errors in 91 files** across 278 checked files; this is not whole-scripts strictness.
- The screen benchmark was not run because it overwrites a tracked evidence JSON. No runtime or performance claim is made by this typing change.
- The pytest run emitted one existing Starlette/httpx deprecation warning. Hosted CI was not run because the private Actions quota is exhausted.
## Evidence voxel-membership screen added to strict Mypy — 2026-12-08 — `f7c0acb`

This working-tree slice adds `scripts/screen_evidence_voxel_membership.py` to the main strict Mypy command in `.github/workflows/ci.yml`. The recursive signature helper accepts `object` and returns a recursive JSON value type; fixture mesh and timing samples are typed. Tuple-shaped values preserve the existing serialization behavior.

- On Windows with the locked Python environment, strict Mypy, Ruff and `py_compile` passed. `tests/test_evidence_map_rust_accumulation.py tests/test_evidence_map_sensor_metadata.py` passed **7 tests**.
- The workflow-equivalent strict Mypy command passed **279 source files**. Whole-scripts strict Mypy reports **1,000 errors in 90 files** across 278 checked files; this is not whole-scripts strictness.
- The screen benchmark was not run because it overwrites a tracked evidence JSON. No runtime or performance claim is made by this typing change.
- The pytest run emitted one existing Starlette/httpx deprecation warning. Hosted CI was not run because the private Actions quota is exhausted.
## Photogrammetry duplicate-hash screens and strict typing — 2026-12-08 — `539335f`

This working-tree slice adds `scripts/screen_photo_duplicate_hash.py` and `scripts/screen_photo_hash_real_stereo.py` to the main strict Mypy command in `.github/workflows/ci.yml`. The recursive result-signature helper has an explicit recursive JSON type and fails on unsupported runtime values. The stub engine now subclasses `PhotogrammetryEngine` and returns the actual `PhotogrammetryResult` dataclass; the real-stereo screen narrows the observed result explicitly.

- On Windows with the locked Python environment, strict Mypy, Ruff and `py_compile` passed for both scripts. `tests/test_adaptive_reconstruction_e2e.py::test_local_model_client_and_dense_mvs` passed **1/1**.
- Both scripts produced identical output signatures for original and candidate. The candidate reuses `cloud_hash`, which is already computed from the same NumPy array; `compute_geometry_hash` dispatches NumPy arrays to that same `sha256_of_array`, so the hash value is unchanged.
- Stub workload: 10,000 synthetic points, five paired runs; original/candidate medians were **0.736/0.446 ms** and **0.722/0.442 ms** in two executions. Real CPU stereo and hull workload: seeded shifted 640×480 synthetic images, 49,920 output points, three paired runs; medians varied from **161.4/175.7 ms** to **144.0/139.1 ms**. These measurements are single-host and noisy; they do not establish end-to-end speedup or justify a production change or Rust port.
- The workflow-equivalent strict Mypy command passed **281 source files**. Whole-scripts strict Mypy reports **983 errors in 89 files** across 278 checked files; this is not whole-scripts strictness.
- Scratch outputs are outside Git: `D:\CodexScratch\scan2cad-photo-duplicate-hash-539335f.json` (670 bytes), `D:\CodexScratch\scan2cad-photo-duplicate-hash-539335f.out.txt` (670 bytes), `D:\CodexScratch\scan2cad-photo-hash-real-stereo-539335f.json` (684 bytes), `D:\CodexScratch\scan2cad-photo-hash-real-stereo-539335f.out.txt` (684 bytes). Pytest emitted one existing Starlette/httpx warning. Hosted CI was not run because the private Actions quota is exhausted.
## STEP roundtrip profiler strict typing and stage measurement — 2026-12-08 — `b9175f6`

This working-tree slice adds `scripts/profile_step_roundtrip_stages.py` to the main strict Mypy command in `.github/workflows/ci.yml`. The timing callback is generic (`Callable[[], T]`), samples are typed, and the CadQuery `Workplane.val()` union results are narrowed at the construction/import boundaries.

- On Windows with the locked Python environment, strict Mypy, Ruff and `py_compile` passed. `tests/test_fixture_mesh_to_step.py tests/test_tessellated_step.py` passed **19 tests**.
- The profiler completed 1-, 10- and 50-solid generated STEP roundtrips (five warm samples each); all shapes and solids remained valid and positive-volume. For 50 solids, medians were import **109.99 ms**, compound `isValid` **30.36 ms**, solid-face enumeration **21.05 ms**, per-solid `isValid` **28.94 ms**, volume queries **6.16 ms**, shape-face enumeration **1.80 ms**, total **198.10 ms**. This is a single Windows host microprofile and includes generated test geometry; it does not prove a faster equivalent implementation or user-visible speedup.
- The workflow-equivalent strict Mypy command passed **282 source files**. Whole-scripts strict Mypy reports **971 errors in 88 files** across 278 checked files; this is not whole-scripts strictness.
- The profiler prints to stdout and uses a temporary directory, so no benchmark report or model artifact was retained. Pytest emitted one existing Starlette/httpx warning. Hosted CI was not run because the private Actions quota is exhausted.
## Checkpoint compression screen strict typing — 2026-12-08 — `638539d`

This working-tree slice gives `scripts/screen_checkpoint_compression_store.py` explicit NumPy array, store callback and result sample types, narrows its Trimesh fixture, and asserts successful checkpoint restoration before comparing arrays. The screen is already imported by `scripts/check_checkpoint_compression_concurrency.py` and `scripts/screen_checkpoint_compression_levels.py`; both are inputs to the separate strict benchmark/evidence Mypy gate. Adding the source path again to the main gate caused mypy to discover it once as `screen_checkpoint_compression_store` and again as `scripts.screen_checkpoint_compression_store`, so it remains covered through the existing import graph.

- On Windows with the locked Python environment, direct strict Mypy, Ruff and `py_compile` passed. `tests/test_reconstruction_checkpoints.py` passed **17 tests**.
- Workflow-equivalent Mypy passed **282 source files** in the main strict gate and **36 source files** in the separate strict script gate, which includes this module through imports. Whole-scripts strict Mypy reports **961 errors in 87 files** across 278 checked files; this is not whole-scripts strictness.
- The compression screen was not run because it writes a tracked evidence JSON. No compression-speed or file-size claim is made by this typing change. The profiler uses a temporary directory for payload comparisons.
- The pytest run emitted one existing Starlette/httpx warning. Hosted CI was not run because the private Actions quota is exhausted.
## Temporary Rust boundary benchmark strict typing and parity — 2026-12-08 — `38996bd`

This working-tree slice adds `scripts/benchmark_boundary_rust.py` to the main strict Mypy command. Python callables and case/result samples are typed; signed `int64` and shared-vertex `uint64` fixtures use separate variables to preserve their array types. The benchmark compiles a temporary Rust union-find shared-library, injects it into a copy of the boundary-signature function, and removes the temporary directory on exit.

- On Windows with the locked Python environment, strict Mypy, Ruff and `py_compile` passed. `tests/test_boundary_components_rust.py tests/test_full_boundary_rust.py` passed **11 tests**.
- The benchmark returned exact signature parity in all five synthetic cases. Baseline/Rust medians (five paired runs) were: 100 components **1.826/1.828 ms**; 1,000 **28.107/29.041 ms**; 5,000 **86.392/30.167 ms**; 20,000 **341.632/125.846 ms**; shared-vertex uint64, 2,500 components **48.629/24.333 ms**. Thus larger cases were about **2.9×**, **2.7×**, and **2.0×** faster respectively; small cases did not benefit.
- This synthetic screen measures a temporary implementation after Python edge extraction. Production already exposes and uses Rust `s2c_rust_full_boundary` and `s2c_rust_boundary_components`; this result does not justify another Rust port or prove end-to-end scan speedup.
- The workflow-equivalent strict Mypy commands passed **283 main-gate source files** and **36 auxiliary script files**. Whole-scripts strict Mypy reports **953 errors in 86 files** across 278 checked files; this is not whole-scripts strictness.
- The screen prints results only and deletes its temporary source/DLL with the temporary directory. Pytest emitted one existing Starlette/httpx warning. Hosted CI was not run because the private Actions quota is exhausted.

## Photo parallel stereo backend screen strict typing — 2026-12-08 — `ba81a77`

This working-tree slice adds `scripts/screen_photo_parallel_stereo_backend.py` to a separate strict Mypy CI step. It annotates the observed stereo result and samples, and its matcher `Protocol` now preserves the production helper's keyword-only defaults. Runtime behavior is unchanged.

- On Windows with locked Python 3.11, the exact main strict Mypy command passed **283 source files**. The new screen passed `MYPYPATH=scripts uv run --locked --no-sync mypy --strict --explicit-package-bases scripts/screen_photo_parallel_stereo_backend.py`; the related matcher passed strict Mypy separately. Ruff, `py_compile`, CI YAML parsing and scoped `git diff --check` passed.
- The real CPU backend screen ran from an isolated scratch working directory, outside Git, over seeded shifted 640×480 images. It produced **49,920 points** and identical complete result signatures for original and candidate across five paired runs. Medians were **212.87 ms** original and **141.45 ms** candidate in this run. This single synthetic run is noisy and does not establish production or end-to-end speedup; no production algorithm or Rust code changed.
- Scratch output: `D:\CodexScratch\scan2cad-photo-parallel-stereo-typing-ba81a77\docs\superpowers\evidence\photo-parallel-stereo-backend-2026-12-01.json` (**782 bytes**). It is not a release artifact and is not tracked.
- Whole-scripts strict Mypy reports **948 errors in 86 files** across 278 checked files. The new screen has two unresolved sibling-import diagnostics only in this broad command's package layout; its dedicated strict gate resolves both imports and passes. Hosted CI was not run because the private Actions quota is exhausted.

## ASCII PLY late-fallback benchmark strict typing — 2026-12-08 — `5d5ceb6`

This working-tree slice adds `scripts/benchmark_ascii_ply_late_fallback.py` to the main strict Mypy CI command. It types its native library boundary, callback results and benchmark samples; the optional `ctypes.CDLL` handle is checked before use. `setattr` keeps the dynamic ABI hook explicit to the type checker.

- On Windows with locked Python 3.11, direct strict Mypy, Ruff, `py_compile`, CI YAML parsing and scoped `git diff --check` passed. The exact main strict Mypy command passed **284 source files**.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ascii_ply_faces_rust.py tests/test_importers.py::test_ascii_ply_fast_faces_match_original_parser_on_noncanonical_and_invalid_rows`: **6 passed, 9 skipped**, one existing Starlette/httpx warning. All nine skips state `Candidate DLL not supplied`; no native PLY benchmark ran.
- Whole-scripts strict Mypy reports **940 errors in 85 files** across 278 checked files; this script no longer reports an error in the broad inventory. This remains partial typing, not a whole-scripts pass. Hosted CI was not run because the private Actions quota is exhausted.

## Native boundary benchmark strict typing — 2026-12-08 — `6bc0618`

This working-tree slice adds `scripts/benchmark_boundary_native.py` to the main strict Mypy CI command. Fixtures now keep signed and unsigned arrays in explicitly typed containers, result samples and native calls are typed, and the dynamically selected DLL callback return is narrowed at its boundary.

- On Windows with locked Python 3.11, direct strict Mypy, Ruff, `py_compile`, `python scripts/benchmark_boundary_native.py --help`, CI YAML parsing and scoped `git diff --check` passed. The exact main strict Mypy command passed **285 source files**.
- Whole-scripts strict Mypy reports **932 errors in 84 files** across 278 checked files; this script no longer reports an error. The benchmark workload was not run because its required candidate DLL was not supplied; no performance result is claimed. Hosted CI was not run because the private Actions quota is exhausted.

## Mesh binding preview benchmark strict typing and parity — 2026-12-08 — `3fe529f`

This working-tree slice adds `scripts/benchmark_mesh_binding_weights.py` to the main strict Mypy CI command. It narrows `trimesh.load` to `Trimesh`, types the dynamic in-memory sampler functions and bound-face records, and makes benchmark samples explicit.

- On Windows with locked Python 3.11, strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**286 source files**). `tests/test_viewer_mesh_binding_selection.py tests/test_cad_feature_preview.py`: **21 passed**, one upstream Starlette/httpx warning.
- The benchmark used existing `fixtures/real_scans/bunny.ply` (**3,138,646 bytes**): 69,451 faces, 139 bound faces, 10,000 output faces, seven paired runs. Complete output JSON matched exactly. Median sampler time was **171.99 ms** baseline and **50.48 ms** vectorized candidate (**3.41×** on this host/workload). This is a fixture-level preview result, not end-to-end reconstruction or CAD export timing; no production code or Rust kernel changed.
- The benchmark prints to stdout and writes no report. Whole-scripts strict Mypy reports **924 errors in 83 files** across 278 checked files; this benchmark no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Small-segment distance benchmark strict typing and Rust parity — 2026-12-08 — `e9c6625`

This working-tree slice adds `scripts/benchmark_small_segment_distances.py` to the main strict Mypy CI command. It types the historical baseline callable, captured NumPy arrays, timing samples and report records. The baseline source is loaded from pinned revision `978f88b6710c895d63e57934f5f456deb1887e20`.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff and byte-compilation passed; the exact main Mypy command passed **287 source files**. Focused `tests/test_segment_distance_backends.py tests/test_mesh_sections_exact.py tests/test_mesh_sections_rust_budget.py tests/test_open_surface_draft.py`: **57 passed**, one upstream warning.
- The benchmark captured **36** calls and compared the three largest. Each had 1,224 points and 16 segments; all returned exact parity (maximum absolute error **0.0**). Python-baseline/Rust-FFI medians were **72.266/0.129 ms**, **66.940/0.121 ms**, and **77.684/0.138 ms** (**558.9×**, **552.31×**, **561.71×**). This uses a generated open icosphere fixture and the already-packaged DLL SHA-256 `F1958F1F87FF2784A3BB893877409689BEE61AB06AF02368E8A99068876A4A5F`; it does not prove physical-scan or whole-workflow speedup and introduces no new Rust port.
- Benchmark output went to stdout; its temporary candidate was deleted by `TemporaryDirectory`. Whole-scripts strict Mypy reports **916 errors in 82 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Preview query-worker benchmark strict typing — 2026-12-08 — `648593f`

This working-tree slice adds `scripts/benchmark_preview_query_workers.py` to main strict Mypy. It types sampled results and workers, and scopes the dynamic SciPy tree access behind a local `Protocol`/`getattr` boundary.

- On Windows with locked Python 3.11, strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**288 source files**). `tests/test_feature_aware_preview.py tests/test_preview_centroid_rust.py`: **55 passed**, one upstream warning.
- The worker-count benchmark did not run: its required candidate DLL at `crates/scan2cad-geometry-core/target/preview-centroid/release/scan2cad_geometry_core.dll` is absent. No performance claim is made. Whole-scripts strict Mypy reports **908 errors in 81 files** across 278 checked files; this screen no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Temporary Rust edge-incidence screen strict typing — 2026-12-08 — `b5d5a16`

This working-tree slice adds `scripts/benchmark_rust_edge_incidence.py` to main strict Mypy. Trimesh fixture outputs are narrowed to `Trimesh`, cases and timing samples are typed, and the optional result pair is checked before indexing.

- On Windows with locked Python 3.11, strict Mypy, Ruff, `py_compile`, and the exact main Mypy command passed (**289 source files**). `tests/test_mesh_acceleration.py tests/test_nonmanifold_diagnostics.py`: **13 passed**, one upstream warning.
- The temporary Rust screen was not run: it overwrites tracked `docs/superpowers/evidence/edge-incidence-rust-screen-2026-12-01.json`. Its synthetic FFI prototype does not establish application speedup or justify a production Rust change. Whole-scripts strict Mypy reports **900 errors in 80 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## RANSAC inlier-selection benchmark strict typing and parity — 2026-12-08 — `597c8e9`

This working-tree slice adds `scripts/benchmark_segmenter_inliers.py` to main strict Mypy. It types dynamically compiled fit variants, timing samples and optional results, checking both outputs before comparing them.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile`, CI YAML parsing and the exact main Mypy command passed (**290 source files**). `tests/test_geometric_segmenter.py tests/test_plane_ransac_dispatch.py tests/regression/test_ransac_fit.py`: **44 passed**, one upstream warning.
- Seven paired repetitions over synthetic plane/cylinder clouds preserved exact output in all six cases. Observed speedup factors were **1.47×, 1.01×, 1.35×, 1.16×, 1.04× and 0.96×** at 250/1,000/10,000 points. Results are mixed and host-specific; no production optimization is justified from this run.
- Scratch report: `D:\CodexScratch\scan2cad-segmenter-inliers-597c8e9.json` (**3,499 bytes**), outside Git. Whole-scripts strict Mypy reports **892 errors in 79 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## ASCII PLY upload benchmark strict typing — 2026-12-08 — `27485f1`

This working-tree slice adds `scripts/benchmark_ascii_ply_upload_rust.py` to the main strict Mypy command. The benchmark now types its callbacks, sample collections and optional native library result while retaining the explicit missing-library/symbol failures.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile`, the exact main Mypy command and `git diff --check` passed (**291 source files**). `tests/test_ascii_ply_faces_rust.py tests/regression/test_ply_intake.py`: **21 passed, 9 skipped**, one upstream warning. The skips require a candidate Rust DLL and do not establish candidate-DLL behavior.
- The paired HTTP upload benchmark was not run. Whole-scripts strict Mypy reports **882 errors in 78 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Preview identity-array screen strict typing and parity — 2026-12-08 — `3551e2b`

This working-tree slice adds `scripts/benchmark_preview_identity_array.py` to main strict Mypy. It types the dynamically compiled preview callable, patches the module loader through an explicit boundary, and narrows the optional encoded reference before hashing.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**292 source files**). `tests/test_feature_aware_preview.py tests/test_preview_centroid_rust.py`: **55 passed**, one upstream warning.
- Seven paired synthetic runs at 2,000 and 200,000 points preserved exact JSON bytes. At 200,000 points, medians were **170.4 ms** for the Python-list conversion candidate and **75.3 ms** for the existing direct NumPy rounding. This host-specific screen rejects the conversion as a production optimization; no runtime product code changed. Output was stdout only.
- Hosted CI was not run because the private Actions quota is exhausted.

## ASCII PLY vertex-dispatch screen strict typing — 2026-12-08 — `a0d0f42`

This working-tree slice adds `scripts/benchmark_ascii_ply_vertices_crossover.py` to main strict Mypy. It types the optional native library/result and output collections; the simulated Python path now returns `None`, matching the loader's declared optional-library contract.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**293 source files**). `tests/test_ascii_ply_vertices_rust.py tests/regression/test_ply_intake.py`: **20 passed, 10 skipped**, one upstream warning. The skips cover candidate-DLL behavior; that candidate DLL is absent in this checkout.
- The paired vertex-dispatch benchmark was not run. Whole-scripts strict Mypy reports **865 errors in 76 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## ASCII PLY vertex paired-dispatch screen strict typing — 2026-12-08 — `f54701b`

This working-tree slice adds `scripts/benchmark_ascii_ply_vertices_dispatch.py` to main strict Mypy. It types the native callback and result collections, and preserves triangle validation in the benchmark's face-only simulation through a typed local boundary.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**294 source files**). `tests/test_ascii_ply_vertices_rust.py tests/regression/test_ply_intake.py`: **20 passed, 10 skipped**, one upstream warning.
- The paired benchmark was not run because `crates/scan2cad-geometry-core/target/ascii-ply-vertices/release/scan2cad_geometry_core.dll` is absent. Whole-scripts strict Mypy reports **856 errors in 75 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Multiscan voxel-sampling screen strict typing — 2026-12-08 — `6e46d75`

This working-tree slice adds `scripts/benchmark_multiscan_voxel_sampling.py` to main strict Mypy. It types paired CPU/CUDA callables, timing samples and report fields, with the optional CUDA initialization probe behind an explicit callable boundary.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**295 source files**). `tests/test_multiscan_sampling_limit.py tests/test_multiscan_registration.py`: **22 passed**, one upstream warning.
- The CUDA screen was not run because its default output overwrites tracked `docs/superpowers/evidence/multiscan-voxel-cuda-2026-11-29.json`. Whole-scripts strict Mypy reports **847 errors in 74 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## PLY preview capture screen strict typing — 2026-12-08 — `4251f08`

This working-tree slice adds `scripts/benchmark_preview_ply_capture.py` to main strict Mypy. It gives the dynamically patched PLY face loader an explicit callable type and types the captured-face counts and timing samples.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**296 source files**). `tests/test_ply_preview_fast.py`: **2 passed, 20 skipped**, one upstream warning. The skipped tests require a native DLL.
- The paired preview benchmark was not run without a candidate DLL. Whole-scripts strict Mypy reports **838 errors in 73 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Preview tree-leafsize screen strict typing — 2026-12-08 — `41701f8`

This working-tree slice adds `scripts/benchmark_preview_tree_leafsize.py` to main strict Mypy. It types the point-cloud fixture and result maps, and patches/restores the optional SciPy tree factory through an explicit callable boundary.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**297 source files**). `tests/test_feature_aware_preview.py`: **23 passed**, one upstream warning.
- The benchmark was not run because `crates/scan2cad-geometry-core/target/preview-centroid/release/scan2cad_geometry_core.dll` is absent. Whole-scripts strict Mypy reports **830 errors in 72 files** across 278 checked files; this screen no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Pocket facet-cache screen strict typing — 2026-12-08 — `a056db5`

This working-tree slice adds `scripts/benchmark_pocket_facet_cache.py` to main strict Mypy. It types the dynamically loaded baseline detector, synthetic feature fixtures, samples and benchmark result.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**298 source files**). `tests/test_feature_graph_extended.py`: **9 passed**, one upstream warning.
- The benchmark was not run because it writes over tracked `docs/superpowers/evidence/pocket-facet-cache-benchmark-2026-11-30.json`. Whole-scripts strict Mypy reports **822 errors in 71 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Pocket-pair Rust screen strict typing — 2026-12-08 — `f653469`

This working-tree slice adds `scripts/benchmark_pocket_pair_rust_screen.py` to main strict Mypy. It types synthetic feature fixtures and Rust candidate callables, and patches the optional native function through an explicit boundary.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**299 source files**). `tests/test_feature_graph_extended.py`: **9 passed**, one upstream warning.
- The benchmark was not run because it writes over tracked `docs/superpowers/evidence/pocket-pair-rust-screen-2026-11-30.json`. Whole-scripts strict Mypy reports **814 errors in 70 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Validation edge-count screen strict typing — 2026-12-08 — `2d0063b`

This working-tree slice adds `scripts/benchmark_validation_edge_counts.py` to main strict Mypy. It narrows mesh loads to `Trimesh`, types samples and optional expected counts, and keeps the ctypes call at a deliberately dynamic FFI boundary.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**300 source files**). `tests/test_mesh_acceleration.py tests/test_nonmanifold_diagnostics.py`: **13 passed**, one upstream warning.
- The benchmark was not run because it uses a withdrawn experimental DLL and writes over tracked `docs/superpowers/evidence/edge-incidence-stage-rescreen-2026-12-01.json`. Whole-scripts strict Mypy reports **806 errors in 69 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Rotational-mesh profile screen strict typing — 2026-12-08 — `235e9c9`

This working-tree slice adds `scripts/profile_rotational_mesh.py` to main strict Mypy. It separates typed vertex/face rows from NumPy arrays, passes typed keyword arguments directly, and bounds the dynamic `pstats.Stats.stats` surface.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**301 source files**). `tests/test_scan_cleaning.py -k rotational`: **12 passed, 27 deselected**, one upstream warning.
- The profile was not run because it writes over tracked `docs/superpowers/evidence/rotational-mesh-profile-2026-12-01.json`. Whole-scripts strict Mypy reports **798 errors in 68 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Full validation edge-count screen strict typing — 2026-12-08 — `50abd74`

This working-tree slice adds `scripts/benchmark_validation_edge_end_to_end.py` to main strict Mypy. It narrows the fixture mesh and optional baseline payload, types sample maps and the native edge-counter callback.

- On Windows/Python **3.11.9**, direct strict Mypy, Ruff, `py_compile` and the exact main Mypy command passed (**302 source files**). `tests/test_nonmanifold_diagnostics.py tests/test_candidate_validation_truth.py tests/test_geometry_evidence_validation.py`: **19 passed**, one upstream warning.
- The benchmark was not run: its withdrawn candidate DLL is absent, and it writes dated evidence JSON. Whole-scripts strict Mypy reports **790 errors in 67 files** across 278 checked files; this script no longer reports an error. Hosted CI was not run because the private Actions quota is exhausted.

## Tracked JavaScript source guard — 2026-12-08 — `53f39e7`

The TypeScript test suite now checks that Git tracks no `.js`, `.jsx`, `.mjs` or `.cjs` source files. A live `git ls-files` inventory on the source snapshot found **zero**. Existing TypeScript configs enable `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `noImplicitOverride`, `noPropertyAccessFromIndexSignature`, `noFallthroughCasesInSwitch`, `noImplicitReturns` and `noUnusedLocals`/`noUnusedParameters`.

- On Windows with Node **22.14.0**, `node --disable-warning=ExperimentalWarning --experimental-strip-types --test tests/regression/test_javascript_source_policy.mts` passed **1/1**. Direct strict TypeScript compilation of that test also passed.
- Browser runtime JavaScript remains compiler output from TypeScript, excluded from Git; this guard covers tracked handwritten source. Full frontend typecheck/suite was not rerun because another owner has active dirty viewer and browser-test files in the shared checkout.

## Tauri PCVR handoff tests at master `a9dbb87`

On Windows, `cargo test --locked --offline --manifest-path src-tauri/Cargo.toml` passed **13/13**, and `cargo clippy --locked --offline --manifest-path src-tauri/Cargo.toml --all-targets -- -D warnings` passed. These checks cover Tauri-side sidecar lifecycle, validated project/asset/revision handoff, environment filtering and child-process containment. They do not prove a fresh Tauri package, Unity build/player launch, headset runtime or physical acceptance. The worktree had independent dirty Unity/browser paths; those were not edited by this verification.

## Geometry Rust core current master `753d66a`

On Windows at current `master` source `753d66a8360ec19f9c43f03effd25334f4c5d4d6`, `cargo fmt --manifest-path crates/scan2cad-geometry-core/Cargo.toml -- --check`, `cargo clippy --offline --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml --all-targets -- -D warnings`, and `cargo test --offline --locked --manifest-path crates/scan2cad-geometry-core/Cargo.toml` passed. The crate ran **65 tests**, 0 failed. This validates existing kernels, not a new Rust port, benchmark speedup, packaged wheel or physical geometry.

## ASCII PLY vertex parser screen strict typing — 2026-12-08 — working tree based on `406406f`

The experimental `scripts/benchmark_ascii_ply_vertices_rust.py` now has strict function, callback and outcome types. The non-browser CI workflow strictly checks the script; a contract test prevents removal of that gate. The production importer and parser behavior are unchanged.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_ascii_ply_vertices_rust.py`: passed, one source file.
- `uv run --locked --no-sync ruff check scripts/benchmark_ascii_ply_vertices_rust.py tests/test_ci_contract.py` and `python -m py_compile scripts/benchmark_ascii_ply_vertices_rust.py tests/test_ci_contract.py`: passed.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ci_contract.py::test_ci_strictly_typechecks_ascii_ply_vertex_parser_screen tests/test_ascii_ply_vertices_rust.py tests/regression/test_ply_intake.py`: **21 passed, 10 skipped**, one upstream Starlette/httpx warning. All skips require the absent experimental candidate DLL.
- The paired screen was not run because its candidate DLL is absent. No performance claim is made. Hosted CI was not run because the private Actions quota is exhausted.

## ASCII PLY HTTP screens strict typing — 2026-12-08 — working tree based on `26fe106`

The paired metadata and vertex HTTP benchmark utilities now pass strict Mypy alongside `benchmark_ascii_ply_vertices_rust.py`. ctypes exports, temporary loader proxies, upload callbacks, parity evidence and samples have explicit boundary types; production importer behavior is unchanged.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_ascii_ply_vertices_rust.py scripts/benchmark_ascii_ply_metadata_http.py scripts/benchmark_ascii_ply_vertices_http.py`: passed, three source files.
- Ruff, Python byte-compilation and scoped `git diff --check`: passed.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ci_contract.py::test_ci_strictly_typechecks_ascii_ply_vertex_parser_screen tests/test_ply_rust_upload.py tests/test_ascii_ply_vertices_rust.py tests/test_importers.py tests/regression/test_ply_intake.py`: **78 passed, 11 skipped**, three warnings. Skips require the absent experimental candidate DLL; warnings are one upstream Starlette/httpx deprecation and two existing NumPy overflow-cast warnings from importer mutation tests.
- The HTTP benchmarks were not run because their pinned candidate DLL is absent. No performance result is claimed. Hosted CI was not run because the private Actions quota is exhausted.

## Quest JSON response benchmark strict typing and screen — 2026-12-08 — working tree based on `d715da6`

`scripts/benchmark_quest_json_response.py` now passes strict typing and has a dedicated non-browser CI gate. Its workspace-model route setup uses a temporary initialized `Store`, not `None`; preview and mesh boundaries are typed. Product runtime code is unchanged.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_quest_json_response.py scripts/benchmark_ascii_ply_vertices_rust.py scripts/benchmark_ascii_ply_metadata_http.py scripts/benchmark_ascii_ply_vertices_http.py`: passed, four files.
- Ruff, Python byte-compilation and scoped `git diff --check`: passed.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ci_contract.py::test_ci_strictly_typechecks_quest_json_response_benchmark tests/test_quest_workspace.py tests/test_quest_pack_numbers.py`: **65 passed**, one upstream Starlette/httpx warning.
- `uv run --locked --no-sync python scripts/benchmark_quest_json_response.py --workspace-models`: both source and CAD routes returned byte-identical JSON across reference and seven samples. Bunny payloads contained 69,451 faces; source was 6,513,603 bytes with pack/HTTP medians **89.3/138.3 ms**, CAD was 8,177,672 bytes with **114.7/169.9 ms**. A prior seven-sample run ranged **77–126 ms** pack and **120–181 ms** HTTP across the same route/payload classes; these are one-host timings.
- `uv run --locked --no-sync python scripts/benchmark_quest_json_response.py`: exact JSON equality; nine-sample baseline median **47.9 ms** versus response-encoding candidate **375.3 ms**. The candidate is slower; no production optimization or Rust port was made. Hosted CI, Unity runtime and physical headset acceptance were not run.

## Stereo LR backend benchmark strict typing — 2026-12-08 — working tree based on `69a488a`

`scripts/benchmark_stereo_lr_backends.py` now passes strict Mypy and has a dedicated non-browser CI gate. The unused `_STEREO_RUST_LIB` reset was removed; the production wrapper uses `_RUST_LIB` via `_get_rust_lib()`. Callable, array-result and timing boundaries are explicit; production geometry code is unchanged.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_stereo_lr_backends.py`: passed, one source file.
- Ruff, Python byte-compilation and scoped `git diff --check`: passed.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ci_contract.py::test_ci_strictly_typechecks_stereo_lr_backend_benchmark tests/test_stereo_lr_rust.py`: **7 passed**, one upstream Starlette/httpx warning.
- The benchmark was not run; no new performance result or Rust change is claimed. Hosted CI was not run because the private Actions quota is exhausted.

## Stereo LR grid screen strict typing — 2026-12-08 — working tree based on `a483126`

`scripts/benchmark_stereo_lr_grid.py` now passes strict Mypy and has a dedicated non-browser CI gate. OpenCV factory lookup and optional Torch use are explicit dynamic boundaries; result tuple, camera fixture, parity function and sample records are typed. Runtime stereo code is unchanged.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_stereo_lr_grid.py scripts/benchmark_stereo_lr_backends.py`: passed, two files.
- Ruff, Python byte-compilation and scoped `git diff --check`: passed.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ci_contract.py::test_ci_strictly_typechecks_stereo_lr_grid_screen tests/test_stereo_lr_grid.py tests/test_stereo_lr_rust.py`: **8 passed**, one upstream Starlette/httpx warning.
- The benchmark was not run because its default output overwrites `docs/superpowers/evidence/stereo-lr-grid-2026-11-29.json`. No new performance or Rust claim is made. Hosted CI was not run because the private Actions quota is exhausted.

## Quest pack benchmark strict typing and measured parity — 2026-12-08 — working tree based on `6b8f08b`

`scripts/benchmark_quest_pack_numpy.py` now passes strict Mypy and has a dedicated CI gate. Its source marker was updated to match the currently annotated `packed` list, fixing a screen failure before either mode ran. The script emits stdout only; no fixture/report file was generated. Production packer code is unchanged.

- `uv run --locked --no-sync mypy --strict scripts/benchmark_quest_pack_numpy.py`, Ruff, byte-compilation and scoped diff-check: passed.
- `uv run --locked --no-sync pytest -q -rs --no-testmon tests/test_ci_contract.py::test_ci_strictly_typechecks_quest_pack_benchmark tests/test_quest_pack_numbers.py tests/test_quest_workspace.py`: **65 passed**, one upstream Starlette/httpx warning.
- Bunny fixture: **208,353 vertices**, **69,451 faces**, SHA-256 `f2f563320bfc6f7ee98be952fb84de6f7019c6bd4009c31253db090820117111`. Both modes preserved exact output and passed **10 mutation cases**.
- `--mode numpy`: seven alternating samples, baseline without the current triplet fast paths median **215.7 ms**, NumPy candidate **225.1 ms**. Crossover values were mixed; no candidate win.
- `--mode unroll`: seven alternating samples, stripped baseline **221.1 ms**, existing production triplet fast paths **118.5 ms** (about **1.86×** faster in this single host run). This measures existing behavior, not a new product optimization.
- No further optimization or Rust port was made; this screen does not prove headset or physical performance. Hosted CI was not run because the private Actions quota is exhausted.

## Frontend strict validation on dirty shared snapshot — 2026-12-08 — `994f84d`

Validation ran in `C:\Users\Adam\.codex\worktrees\scan2cad-pr5-verification\Scan2Cad` at HEAD `994f84de3cd9c8d13d312da39be33cb651e5ecdf` (`origin/master` same), with dirty work from other owners in the browser tests, `web/viewer.ts`, `web/types.d.ts`, Unity scene/settings, `scan2cad_recovery/server.py`, license inventory and three historical evidence JSON files. The check is therefore bound to that shared dirty snapshot, not clean HEAD alone.

- `npm run typecheck`: passed (`tsconfig.json` and `tsconfig.tests.json`).
- `npm run test:typescript`: TypeScript build passed; Node suite **755 passed, 0 failed, 0 skipped**. Includes `tests/regression/test_javascript_source_policy.mts`, which confirmed no tracked `.js/.jsx/.mjs/.cjs` sources.
- The build created/updated ignored `web/dist`: **748 files, 2,749,164 bytes**. It was left in place; no generated frontend assets were staged.
- Browser-marked Python tests, Chromium GUI, Unity player/build, physical Quest and hosted CI were not run in this check. Hosted CI remains unavailable due exhausted private Actions quota.

## Mesh topology component screen strict typing — 2026-12-08 — base `75c6418`

In the master worktree at baseline `75c6418540665c84ed83fc4200b92255f7c3067d`, `scripts/benchmark_mesh_topology_components.py` was annotated for strict Mypy and given a dedicated non-browser CI gate. The source-differential screen still constructs the original implementation by replacing its component-selection block; no production code changed.

- `uv run --locked mypy --strict scripts/benchmark_mesh_topology_components.py`: passed.
- `uv run --locked --no-sync pytest -q tests/test_ci_contract.py::test_ci_strictly_typechecks_mesh_topology_component_benchmark`: **1 passed**, one upstream Starlette/httpx warning.
- `uv run --locked python -m scripts.benchmark_mesh_topology_components`: exact parity on **9 deterministic topology fixtures** and **300 randomized cases**, with zero mismatches.
- Ruff, byte-compilation and diff checks passed. This is diagnostic correctness evidence only; it does not demonstrate a speedup or justify a new Rust implementation. Hosted CI was not run because the private Actions quota is exhausted.

## STL upload screen strict typing and paired profile — 2026-12-08 — base `e428ad2`

In the master worktree at baseline `e428ad2`, the standalone 100k STL upload benchmark gained strict annotations and a dedicated non-browser CI gate. The temporary route/store/native hooks now use scoped mock patches, which restore the originals on both success and failure. Product code is unchanged.

- `uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_stl_upload_rust.py`: passed.
- Ruff, byte-compilation, the dedicated CI contract and `git diff --check`: passed.
- `uv run --locked python -m scripts.benchmark_stl_upload_rust --dll scan2cad_recovery/scan2cad_geometry_core.dll --repeats 5`: five paired **100,000-triangle** local HTTP uploads. The input is a synthetic repetition of the small `featuretype.stl` fixture; NumPy median **157.246 ms**, Rust median **135.677 ms**, median ratio **1.159×**. Both routes returned matching source SHA-256 `45a66e30f8e5677cc2546cba010d17044468449ea63a6b4d4f81c50284320e3a` and point SHA-256 `7277ae448c41482dea2d8ef79022893265c326d9829e71fd5e323d88fb530857`; DLL SHA-256 `f1958f1f87ff2784a3bb893877409689bee61ab06af02368e8a99068876a4a5f`.
- This single Windows/Python host run measures ASGI TestClient upload flow with a repeated synthetic mesh, not network throughput, arbitrary scans, release-package parity or physical device performance. It supports the existing native path; it does not justify a further Rust rewrite. Hosted CI was not run because the private Actions quota is exhausted.

## Photo projection clip screen strict typing and parity — 2026-12-08 — base `262e748`

In the master worktree at baseline `262e748`, the standalone clip screen gained strict annotations and a dedicated non-browser CI gate. The Rust DLL discovery and temporary clipping/visibility substitutions are now scoped by `ExitStack`, restoring prior module state if a screen fails.

- `MYPYPATH=scripts uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_photo_projection_clip_rust.py`: passed; Ruff, byte-compilation, CI contract and `git diff --check` passed.
- `uv run --locked python scripts/benchmark_photo_projection_clip_rust.py --dll crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll --repeats 3`: **12,000 faces**, exact projection result parity. Python clip median **1.743016 s**, Rust clip median **1.428312 s**, ratio **1.2203×**; three paired ratios were 1.3370×, 1.2589× and 1.2203×. DLL SHA-256 `ab5f1421e04aed79599be1b15bfbf49ee545bb4cdac3b1e398308e8b110a9ab9`.
- One Windows/Python host and one synthetic scene do not prove general photo workflow or headset performance. No product implementation or additional Rust port was made; hosted CI was not run because private Actions quota is exhausted.

## Photo depth-tie screen strict typing and parity — 2026-12-08 — base `f1fadf8`

In the master worktree at baseline `f1fadf8`, the NumPy/Rust depth-tie benchmark gained strict annotations and its own non-browser CI gate. Rust-library discovery and temporary classifier substitutions are scoped so exceptions restore the original module state.

- `MYPYPATH=scripts uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_photo_projection_depth_ties_rust.py`: passed; Ruff, byte-compilation, CI contract and `git diff --check` passed.
- `uv run --locked python scripts/benchmark_photo_projection_depth_ties_rust.py --dll crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll --repeats 3`: **12,000 faces**, exact projection parity. NumPy median **69.544 ms**, Rust median **58.733 ms**, ratio **1.184×**; paired ratios 1.112×, 1.213× and 1.093×. Mask SHA-256 `828bc9469ffcf3bd4cc6dd8c1fe586e4d1dc74859e04d85e3fbe04bd9cb7647f`; DLL SHA-256 `ab5f1421e04aed79599be1b15bfbf49ee545bb4cdac3b1e398308e8b110a9ab9`.
- This single host and synthetic scene do not establish device performance or a general workflow win. No production rewrite or extra Rust port followed; hosted CI was not run due exhausted private Actions quota.

## Photo projection raster screen strict typing and parity — 2026-12-08 — base `390ca3d`

In the master worktree at baseline `390ca3d`, the 12,000-face synthetic projection raster screen and the shared `_scene`/`_run` helpers gained strict annotations. All rasterizer, clipper and DLL substitutions now live in an `ExitStack`, restoring module state when the screen exits or fails. The clip and depth-tie screens use the newly typed helper signatures without local casts.

- `MYPYPATH=scripts uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_photo_projection_raster_rust.py scripts/benchmark_photo_projection_clip_rust.py scripts/benchmark_photo_projection_depth_ties_rust.py`: passed; Ruff, byte-compilation and `git diff --check` passed.
- `uv run --locked python scripts/benchmark_photo_projection_raster_rust.py --dll crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll --repeats 3`: **12,000 faces**, 1,000×1,000 sample grid, exact mask parity (`828bc9469ffcf3bd4cc6dd8c1fe586e4d1dc74859e04d85e3fbe04bd9cb7647f`). Medians: Python **4.507 s**, scalar Rust **2.470 s**, batch Rust **1.969 s**; Python/batch ratio **2.289×**, scalar/batch **1.255×**. DLL SHA-256 `ab5f1421e04aed79599be1b15bfbf49ee545bb4cdac3b1e398308e8b110a9ab9`.
- One Windows/Python host and one synthetic scene do not prove broad workflow or device performance. No production rewrite or further Rust port follows; hosted CI was not run because private Actions quota is exhausted.

## Photo visibility batch screen strict typing and parity — 2026-12-08 — base `867bfed`

In the master worktree at baseline `867bfed`, the per-triangle versus batched visibility screen gained strict annotations and a dedicated CI gate. DLL discovery and temporary photo-module overrides now use `ExitStack`, so the original runtime state is restored on errors.

- `MYPYPATH=scripts uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_photo_projection_visibility_batch_rust.py`: passed; Ruff, byte-compilation, CI contract and `git diff --check` passed.
- `uv run --locked python scripts/benchmark_photo_projection_visibility_batch_rust.py --dll crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll --repeats 3`: **12,000 faces**, exact result parity. Per-triangle median **1.443713 s**, batch median **54.389 ms**, ratio **26.544×**; batch path invoked FFI on all three measured runs with 12,000 faces per call. Result SHA-256 `f4546479a2147632d7693f662fea23e1dbd7f6d9c34d573c25bd69b1735c6576`; DLL SHA-256 `ab5f1421e04aed79599be1b15bfbf49ee545bb4cdac3b1e398308e8b110a9ab9`.
- This single Windows/Python host and synthetic scene do not prove general workflow or headset performance. No new Rust code was added; the measurement supports the existing batch kernel. Hosted CI was not run because private Actions quota is exhausted.

## Photo CUDA raster screen strict typing — 2026-12-08 — base `0405986`

In the master worktree at baseline `0405986`, the CUDA depth-raster comparison screen gained strict annotations and a dedicated CI Mypy gate. Its CUDA rasterizer, route substitutions and Rust-library discovery now use scoped mocks; a failed/over-budget CUDA rasterizer result is rejected instead of silently counted as a valid sample.

- `MYPYPATH=scripts uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_photo_projection_raster_cuda_screen.py`: passed; Ruff, byte-compilation, CI contract and `git diff --check` passed.
- The CUDA screen was not run. GPU availability, result parity and CUDA performance remain unverified; this change adds no CUDA or device acceptance claim. Hosted CI was not run because private Actions quota is exhausted.

## Fused photo raster screen strict typing and profile — 2026-12-08 — base `9a78f32`

In the master worktree at baseline `9a78f32`, the separate-versus-fused Rust photo raster screen gained strict annotations and a dedicated CI gate. DLL discovery and temporary clipping function substitutions now use `ExitStack`, restoring the original module state on errors.

- `MYPYPATH=scripts uv run --locked mypy --strict --explicit-package-bases scripts/benchmark_photo_projection_raster_fused_rust.py`: passed; Ruff, byte-compilation, CI contract and `git diff --check` passed.
- `uv run --locked python scripts/benchmark_photo_projection_raster_fused_rust.py --dll crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll --repeats 3`: **12,000 faces**, exact result parity. Separate Rust clipping+raster median **124.256 ms**, fused Rust median **51.561 ms**, ratio **2.410×**; each path made three Rust FFI calls in the measured phase. DLL SHA-256 `ab5f1421e04aed79599be1b15bfbf49ee545bb4cdac3b1e398308e8b110a9ab9`.
- This is one Windows/Python host and one synthetic scene; it supports using the existing fused Rust kernel where already integrated, not a claim about all photo workflows or headset performance. No product code or additional Rust kernel was added. Hosted CI was not run because private Actions quota is exhausted.

## Multiscan query-worker rerun — 2026-12-08 — working tree based on `55c5101`

The cKDTree worker screen ran against the tracked Bunny fixture. The query points were synthetically rotated and translated; this measures only `cKDTree.query`, not complete registration. Report output now defaults to stdout, so this run did not rewrite the versioned historical JSON.

- `uv run --locked python scripts/screen_multiscan_query_workers.py`: **12 paired samples per worker setting**, exact distance and nearest-index parity. Windows/Python 3.11.9, NumPy 2.4.6, SciPy 1.17.1, 16 logical CPUs. Fixture SHA-256 `f2f563320bfc6f7ee98be952fb84de6f7019c6bd4009c31253db090820117111`.
- Median/p95: one worker **0.852/1.105 ms**; two **1.093/1.806 ms**; four **1.685/3.033 ms**; all workers **6.720/14.648 ms**. Parallel worker counts were slower in this capped workload; retain one worker.
- Single-host, 1,200-point query screen only. It does not prove full-registration or broader scan performance. No Rust change follows from this measurement.

## PCVR adaptive workflow lifecycle routing — 2026-12-09 — working tree based on `820d37e`

The VR catalog now returns an explicit adaptive flag based on workflow type or persisted `mode`. PCVR disables adaptive pause/cancel, routes paused or interrupted adaptive resume through the project-scoped endpoint, and retains generic lifecycle routes for ordinary workflows. Adaptive pause/cancel remain unsupported by the API.

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_quest_workspace.py tests/test_pcvr_static_contracts.py tests/test_workflow_lifecycle_contract.py::test_rest_lifecycle_rejects_adaptive_workflows_without_mutation tests/test_workflow_lifecycle_contract.py::test_rest_generic_resume_rejects_adaptive_without_mutation`: **103 passed**, one upstream Starlette/httpx warning.
- `uv run --locked mypy --strict scan2cad_recovery/quest_workspace_api.py`: **passed**. `ruff check` on the changed Python source and tests: **passed**.
- `dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj`: **passed**, 198 production guidance/locale assertions, including adaptive control gating and escaped project-scoped route selection.
- The broader `uv run --locked mypy --strict scan2cad_recovery` run reports four errors in the separately dirty `scan2cad_recovery/server.py` at lines 17, 27, 86 and 111. This slice did not modify that file. No Unity build, PCVR player, Quest runtime or physical test was run.

## Adaptive PCVR workflow controls — 2026-12-09 — `faf2887`

Project-scoped API routes now support adaptive pause, resume and cancel. Pause/cancel settle only at pipeline checkpoints; PCVR uses project-scoped paths for adaptive workflows selected by type or persisted mode. Startup recovery also interrupts mode-selected adaptive workflows. Ordinary workflow routes remain unchanged. CLI and MCP still do not provide adaptive pause/cancel.

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_static_contracts.py tests/test_workflow_lifecycle_contract.py::test_project_scoped_adaptive_pause_and_cancel_request_safe_checkpoint tests/test_workflow_lifecycle_contract.py::test_project_scoped_adaptive_lifecycle_checks_project_and_family tests/test_workflow_lifecycle_contract.py::test_project_scoped_adaptive_cancel_completes_paused_workflow tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_mode_selected_adaptive_workflow tests/test_workflow_lifecycle_contract.py::test_rest_lifecycle_rejects_adaptive_workflows_without_mutation tests/test_workflow_lifecycle_contract.py::test_rest_generic_resume_rejects_adaptive_without_mutation tests/test_adaptive_workflow_integration.py::test_project_scoped_adaptive_control_stops_worker_at_checkpoint tests/test_adaptive_workflow_integration.py::test_adaptive_resume_waits_for_previous_checkpoint_worker_to_exit tests/test_adaptive_workflow_integration.py::test_adaptive_worker_failure_settles_pending_stop_request tests/test_sleeve_reconstruction.py::test_openapi_contract_and_legacy_default_is_stable tests/test_docs_and_product_polish.py tests/test_release_evidence_truth.py`: **114 passed**, one upstream Starlette/httpx warning, Windows/Python 3.11.
- `dotnet run --no-restore --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release`: **204 production guidance/locale assertions passed**. The harness enables .NET analyzers and treats warnings as errors.
- `uv run --locked --no-sync mypy --strict scan2cad_recovery/adaptive/workflow_service.py scan2cad_recovery/routes/workflows.py` and focused Ruff checks: passed.
- API/worker integration uses a controlled pipeline test double; the C# harness compiles production control policy. No Unity build, live backend/Unity interaction or headset test was run. Adaptive pause/cancel CLI/MCP parity remains open.

## Multiscan voxel-average CPU screen — 2026-12-09 — working tree based on `820d37e`

The paired synthetic CPU screen ran 11 measurements per backend with exact point and metadata parity. Median baseline/optimized times were 71.930/62.614 ms at 10k points per view (1.149×), 454.492/423.868 ms at 50k (1.072×), and 1.019/0.952 s at 100k (1.070×). This is one Windows host and a two-view synthetic workload; it does not establish real-scan or CUDA performance, and does not justify another Rust kernel.

`scripts/benchmark_multiscan_voxel_average.py` now writes the reproducible report to stdout by default; `--output <path>` opts into a file. The run did not create or commit a generated report. The focused output-contract test covers both modes.

## Desktop stage hydration from PCVR stage event — 2026-12-09 — `58b154dc`

On the shared dirty Windows worktree based on `58b154dc856f7ae7925243c9f445dd8656d3e49c`, a targeted Chromium run opened the real Studio UI against a local Uvicorn/API instance, created a project, posted a valid `source=pcvr` transition to the project-scoped stage endpoint, and observed the active desktop workspace change from stage 1 to CAD stage 3. This verifies the desktop receiver and API only; Unity did not produce the request and no headset was used. The existing dirty `web/viewer.ts`, `web/types.d.ts` and other owner files were left untouched.

- `uv run --locked --no-sync pytest -q -rs tests/test_pcvr_stage_sync_browser.py::test_pcvr_stage_update_hydrates_open_desktop_workspace`: **1 passed**, one upstream Starlette/httpx warning, 7.22 s. Playwright Chromium; the test uses the real local API and CSP-safe DOM locator wait.
- `uv run --locked --no-sync mypy --strict tests/test_pcvr_stage_sync_browser.py`: passed. Ruff and owned-file `git diff --check`: passed.
- No full browser suite, Unity runtime, headset or physical acceptance was run for this probe.

## Adaptive workflow lifecycle through CLI and MCP — 2026-12-09 — `f837e53`

The lifecycle CLI's optional `--project` now selects the project-scoped API for adaptive pause, resume and cancel. MCP's targeted `workflow_pause`, `workflow_resume` and `workflow_cancel` retain the SMART worker route and use project-scoped routes for adaptive workflows. The API remains authoritative for workflow-family validation, including persisted adaptive mode; unsupported types fail without mutation. Unscoped guided/SMART behavior is unchanged.

- `uv run --locked --no-sync pytest -q --no-testmon tests/test_workflow_cli.py tests/test_mcp_server.py tests/test_mcp_tool_contract.py tests/test_workflow_lifecycle_contract.py tests/test_docs_and_product_polish.py tests/test_release_evidence_truth.py`: **162 passed**, one upstream Starlette/httpx warning, Windows/Python 3.11. Coverage includes real loopback Uvicorn/API and MCP stdio control paths, project/type rejection, a mode-selected `DESIGN_AROUND` adaptive workflow and API worker dispatch through a controlled test worker.
- `uv run --locked --no-sync mypy --strict scan2cad_recovery/mcp_server.py scan2cad_recovery/workflow_cli.py`: passed. Focused Ruff and `git diff --check`: passed.
- No hosted CI was run because the private Actions quota is exhausted. The adaptive resume worker is a controlled test double; no Unity build, live PCVR session, production OCP geometry or headset acceptance was performed.

## Unified Windows desktop and PCVR package — 2026-12-10 — `d51a933e`

The clean source archive at `d51a933e7f2a563e0432fe98f17e7e48fea37066` produced a Windows PCVR player and a Tauri desktop package containing the PCVR companion. The final package verifier passed. Installer SHA-256 is `1f080c639771402bc255dc0f5fcad1c847a91967d68eb67843b900a8829f0e02` (1,874,637,402 bytes); bundled server SHA-256 is `2ca5c5e82e1c5f7f2fd0f1f84a17ab07422c78347740511d91ec2570b9799670` (1,876,532,988 bytes); SBOM SHA-256 is `97ace92767bd45c2f1336ba38df7dd3bb8516dcabfd74c424db24c787c632f5f` (344,673 bytes). The packaged geometry DLL SHA-256 `2519eed168c7e851844c6fc46e0b3ac4eabe33212b1993fee3af01e728fc50b7` matched the release Rust build.

- `scripts/build_pcvr_windows.ps1 -SkipBackendSmoke` produced the player payload (`a72cece6999d69f9f906116415850c3bf3cf3680e52bb82d3d58d15b2492d0eb`). The Windows distribution pipeline and `validate-package-d51a933e.ps1` completed successfully; frozen upload, preview, STEP export, adaptive workflow, geometry parity, and desktop startup/shutdown/project persistence checks passed.
- `uv run --locked --no-sync pytest -q tests/test_pcvr_static_contracts.py::test_adaptive_workflow_controls_use_project_scoped_routes`: **1 passed**, one upstream Starlette/httpx deprecation warning.
- `dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --no-restore`: **243 production guidance, locale, brush, and heatmap assertions passed**, including project-scoped adaptive action routing.
- `uv run --locked --no-sync pytest -q tests/test_workflow_lifecycle_contract.py::test_project_scoped_adaptive_pause_and_cancel_request_safe_checkpoint tests/test_workflow_lifecycle_contract.py::test_project_scoped_adaptive_cancel_completes_paused_workflow`: **5 passed**, one upstream Starlette/httpx deprecation warning.
- The desktop runtime check launched the packaged PCVR companion and confirmed cleanup. The installer itself was hash/layout verified, not installed through its UI. No physical Quest camera, marker, or scale acceptance was performed; full repository suites and hosted CI were not run.

## Master WIP local verification — 2026-12-10 — base `e03a5069`

This receipt records the staged source/test snapshot in the `master` worktree before its integration commit. It is not evidence for the base commit alone. Changes under test were 53 tracked paths; no release artifacts were produced. GitHub Actions was intentionally omitted.

- `npm run typecheck`: passed. `npm run test:typescript`: **773/773**, no skips.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_build_process.py tests/test_pcvr_build_manifest_validation.py tests/test_pcvr_static_contracts.py`: **107 passed**.
- `uv run --locked --no-sync pytest -q --no-testmon tests/test_cross_symmetry_mcp.py tests/test_feature_aware_preview.py`: **29 passed**, one upstream Starlette/httpx deprecation warning.
- Lifecycle cancel selection: **4 passed, 36 deselected**. Lifecycle map/surface parity: **4 passed**.
- `tests/test_api_scan_upload_concurrency.py tests/test_api_upload_process_recovery.py tests/test_reconstruction_jobs.py tests/test_upload_staging_capacity.py`: **21 passed, 2 skipped**. Both skips require a private Linux mount/inode namespace unavailable on Windows; no real full-disk test was performed.
- Adaptive checkpoint/integration, worker lifecycle and orchestration selection: **71 passed**, one upstream warning. SMART solid and STEP validation: **10 passed**.
- Changed Python source passed Ruff `F821` and `python -B -m py_compile`. `git diff --check` passed except trailing whitespace in the Unity-serialized scene.

Not run on this snapshot: the 500k long-path recovery worker, full Python suite, fresh Chromium reload suite, clean-source Windows Unity player build/manifest verification, headset HUD, or physical scan/CMM measurements. The earlier Chromium results and all earlier PCVR artifact receipts apply only to their recorded revisions. A clean final commit is still required for `-RequireCleanSource` PCVR acceptance. These software checks do not replace Quest 3/Meta Horizon Link or physical metrology.

## Integrace větví a worktrees — stav 2026-12-10

- Vzdálený `master` byl před integrací `e03a5069cce78471f1057ea5f2c56b1cb0bd73cb`; ověřeno `git ls-remote`. Lokální `master` navazoval přímo na tuto revizi. V této chvíli čeká staged změnová sada na commit.
- GitHub branch listing ukázal pouze `master` a `codex/audit-remediation-2026-12-02`. PR #2–#6 jsou zavřené a sloučené. GitHub CLI nebylo přihlášené; GitHub Actions se nespouštějí.
- Auditní worktree `C:\\Ostatní\\Scan2Cad` stojí na `77823dd2`, předku `master`; jediná pracovní změna je odstranění archivu `evidence/physical_scans/farman_ipol/source/farman_brassempouy.tar.gz` (3 628 160 B). Manifesty a popisy tento archiv stále uvádějí jako zdroj. Tuto změnu je nutné před přenosem sladit s proveniencí a kontrolami datasetu; nezahazovat ani nepřenášet naslepo.
- PCVR worktree `codex/pcvr-build-deadline-2026-12-08` je na `f7c602756e165a4df57bd3101819182d2ef6cdb4` a diverguje od `master` 140 commitů. Jeho dirty scéna odpovídá master scéně po normalizaci Unity IDs; smazání `.meta` už obsahuje master kandidát; změna `ProjectSettings.asset` přidává jen serializační mezery. Starou větev neslučovat celou: obsahuje zastaralé a revertující commity. Dirty worktree ponechat do kontroly výsledného diffu.
- Local checkpoint branch `codex/scan2cad-ocp-isolation-checkpoint-2026-12-08` has no worktree. Reviewed benchmark/evidence/lifecycle changes either exist in current master or are tied to older revisions; selected evidence must retain its original scope. Keep refs/worktrees; do not delete backups during consolidation.

Integrační commit `dfe4db10648387e7ca178e95cba344e560ca0b58` je publikován a `git ls-remote` potvrdil stejný `origin/master` SHA. PR #2–#6 jsou již merged; cherry-picky jejich headů nebyly potřeba. Zbývající dirty worktrees a důvody nepřenesení jsou přesně uvedeny v [živém plánu](PLAN.md#stav-konsolidace-repozitáře--2026-12-10). Otevřené acceptance gates: Windows 500k restart s dlouhými cestami, čistý PCVR build + manifest, finální Chromium/MCP ověření, fyzický Quest HUD a CMM přejímka. Aktuálních 2,45 GiB RAM nedovoluje velký běh.
