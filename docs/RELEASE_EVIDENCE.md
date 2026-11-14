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
| Live browser, native MCP, clean Windows 11 installer, and physical accuracy | `BLOCKED` | No live acceptance evidence collected in this audit |
| Real Ferret multi-scan acceptance | `AWAITING_REAL_SCANS` | No real Ferret scans or independent measurement artifacts are registered; synthetic registration tests do not satisfy live acceptance |
| Pairwise registration and partial-surface synthetic cases | `TESTED_SYNTHETIC` | `tests/test_multiscan_registration.py` and `tests/test_multiscan_partial_surface.py`: 11 passed on 2026-11-13 |
| Reconstruction routing and geometry-evidence contract | `TESTED_SYNTHETIC` | Isolated dependency-enabled Python 3.13 run: `tests/test_geometry_evidence.py` and `tests/test_geometry_evidence_validation.py`, 17 passed for route selection, observed/inferred/unknown regions, confidence, residual, and fail-closed validation. Broad reconstruction and GPU runtime remain unverified |
| Project-backed multi-scan workflow suite | `TESTED_SYNTHETIC` | Isolated Python 3.13 environment with FastAPI, trimesh, and CadQuery: `tests/test_multiscan_workflow.py`, `tests/test_multiscan_registration.py`, and `tests/test_importers.py`: 39 passed; `tests/test_multiscan_partial_surface.py`: 4 passed. MCP stdio and HTTP tests are included. No real Ferret scans or browser visual acceptance were run |
| Official Windows release strategy | `SOURCE_PARTIAL` | `scripts/build_windows_dist.ps1` selects Tauri 1 with a bundled Python sidecar and fails closed when Tauri is unavailable; no clean-room build or install has been run |
| Desktop session isolation | `TESTED_SYNTHETIC` | `src-tauri/src/main.rs` generates a 256-bit OS-CSPRNG token, requests port 0, accepts only a `127.0.0.1` ready message, and checks authenticated health; `tests/test_windows_packaging.py` checks the launcher contract. Native Rust build remains unverified |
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
