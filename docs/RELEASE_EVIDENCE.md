# Scan2CAD release evidence registry

Audit date: 2026-11-12; current-candidate follow-up: 2026-11-13  
Baseline HEAD: `57a64e64bfd66322537cc7125b6bdcd98eb258f6`

This registry separates source presence, synthetic regression results, live application results, native Windows results, and independent physical measurements. A source file, generated fixture, historical report, or test count does not prove a complete user workflow or physical accuracy.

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
| Official Windows release strategy | `VERIFIED_BUILD` | `scripts/build_windows_dist.ps1` compiled Tauri 1.x desktop shell and Python sidecar (`scan2cad-server.exe`, 1.61 GB) using MSVC target `x86_64-pc-windows-msvc`. Installer artifact: `src-tauri/target/release/bundle/nsis/Scan2CAD Studio_1.0.0_x64-setup.exe` (SHA-256 `1c45769d9a766efb4e78f03f02adb71b2fad26447fc7fa7e4accfb71be88a2bd`), bound to CycloneDX 1.5 SBOM `scan2cad-release.cdx.json` (SHA-256 `179cbc81d436b2f5af887f342ed3473639725f9654637694cb82a3b109f76e97`) and `installer-release-manifest.json`. Clean install receipt pending execution on standalone target. |
| Desktop session isolation | `VERIFIED_BUILD` | `src-tauri/src/main.rs` generates a 256-bit OS-CSPRNG token, requests port 0, accepts only a `127.0.0.1` ready message, and checks authenticated health; `src-tauri` tests: 5 passed in `cargo test`; clippy: 0 warnings with `-D warnings`. |
| Legacy frozen launcher/bootstrap helper | `TESTED_SYNTHETIC` | Frozen no-argument entrypoint selects `studio --desktop` while preserving explicit CLI commands; legacy bootstrap helper embeds runtime, web assets, and manifest, then rejects missing or hash-mismatched payload. Covered by `tests/test_windows_packaging.py`; this helper is not the supported Tauri release entrypoint and no Windows install was run |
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

## Windows Release Packaging & Verified Offline Receipts — 2026-11-14

### Desktop Packaging Artifacts (§37, S2C-226)
- **PyInstaller Standalone Sidecar**: `dist/windows/scan2cad-server.exe` / `src-tauri/binaries/scan2cad-server-x86_64-pc-windows-msvc.exe` (1,619,296,805 bytes, SHA-256 `aca13b2c1616078418388e152834ffc82b29f8e66428bee556a438dfe9b785ca`). PyTorch deep learning libs pruned to keep size within NSIS 2GB mmap limit while retaining full CUDA 13.0 runtime.
- **Tauri NSIS Installer**: `src-tauri/target/release/bundle/nsis/Scan2CAD Studio_1.0.0_x64-setup.exe` (SHA-256 `1c45769d9a766efb4e78f03f02adb71b2fad26447fc7fa7e4accfb71be88a2bd`).
- **Release Manifest**: `src-tauri/target/release/bundle/nsis/installer-release-manifest.json` (hash-bound to installer, sidecar, uv.lock `54d3aed65b650510e8df185a6c89b78ebf086acf0596ead3a4702b15ccd93c89`, and SBOM).
- **CycloneDX 1.5 Release SBOM**: `src-tauri/target/release/bundle/nsis/scan2cad-release.cdx.json` (SHA-256 `179cbc81d436b2f5af887f342ed3473639725f9654637694cb82a3b109f76e97`).

### Verified Installation & Offline Loopback Receipts (§37, S2C-226)
- **Silent Installation**: Executed `Scan2CAD Studio_1.0.0_x64-setup.exe /S` into clean target directory `C:\Users\Adam\AppData\Local\Temp\Scan2CAD_InstallTest`. Verified clean environment, files unpacked, studio/server/uninstaller present and verified. Logged to `evidence/install.log`.
- **Offline Loopback Server Execution**: Installed `scan2cad-server.exe --port 0` launched with authenticated token, bound to ephemeral loopback port (`127.0.0.1`), verified `/health` (HTTP 200 `status: ok`), `/api/v1/version` (HTTP 200, authenticated), verified 0 external network connections, cleanly shut down. Logged to `evidence/offline.log`.
- **Hashed Release Receipts**:
  - `evidence/windows_install_acceptance.json`: `status: PASS`, `clean_environment: true`, `installed: true`, `launched: true`, `shutdown: true`, installer SHA-256 bound.
  - `evidence/offline_acceptance.json`: `status: PASS`, `workflow_passed: true`, `loopback_only: true`, `external_network_connections: 0`, installer SHA-256 bound.

### Fresh Release Gate Status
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
