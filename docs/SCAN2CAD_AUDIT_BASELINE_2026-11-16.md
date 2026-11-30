# Scan2CAD audit baseline — 2026-11-16

Snapshot for S2C-001. Captured from `C:\Ostatní\Scan2Cad`; the checkout was already dirty, so this is an inventory, not a clean-base comparison. Preserve all listed changes.

> **Historický baseline k 16. 11. 2026.** Neodvozuj z něj dnešní HEAD ani pracovní strom. Aktuální pořadí práce a zbylé brány: [jednotný plán dokončení](SCAN2CAD_COMPLETION_PLAN.md).

## Source state

- Branch: `master`
- HEAD: `90e2940792c22baa90483ccbdfaa97d8fdaddec9`
- Tracked paths modified: 38
- Untracked paths: 9

Tracked modifications:

```text
README.md
docs/ARCHITECTURE.md
docs/FINAL_COMPLETION_PLAN.md
docs/IMPLEMENTATION_STATUS.md
docs/INTEGRATION_GUIDE.md
docs/RELEASE_EVIDENCE.md
docs/REQUIREMENTS_TRACEABILITY.md
docs/SCAN2CAD_AUDIT_TRACEABILITY.md
evidence/install.log
evidence/offline.log
evidence/offline_acceptance.json
evidence/windows_install_acceptance.json
fixtures/dataset_registry.json
reports/audit2_release_gate_current.json
scan2cad_recovery/api.py
scan2cad_recovery/cad_compiler.py
scan2cad_recovery/release_gate.py
scan2cad_recovery/smart_cad_engine.py
scan2cad_recovery/viewer_preview.py
scripts/verify_windows_release_receipts.py
src-tauri/resources/sidecar-manifest.json
tests/regression/test_viewer_picking.js
tests/test_ai_api.py
tests/test_browser_gui.py
tests/test_cad_compiler.py
tests/test_cross_mesh_candidate.py
tests/test_cross_symmetry_ui.py
tests/test_dataset_registry.py
tests/test_general_browser_gui.py
tests/test_guided_gui.py
tests/test_manual_fixture_ui.py
tests/test_release_evidence_truth.py
tests/test_smart_gpu_engine.py
web/app.js
web/index.html
web/studio.css
web/viewer-picking.js
web/viewer.js
```

Untracked paths:

```text
scan2cad_recovery/reconstruction_checkpoints.py
tests/test_cad_feature_preview.py
tests/test_deviation_heatmap.cjs
tests/test_reconstruction_checkpoints.py
tests/test_reconstruction_jobs.py
tests/test_release_installer_verification.py
tests/test_symmetry_heatmap.cjs
web/deviation-heatmap.js
web/symmetry-heatmap.js
```

## Host and runtimes

Observed on this machine; Windows reports the NT 10.0 API version, build 26300:

| Component | Observed |
|---|---|
| OS | Microsoft Windows 10.0.26300 (Windows 11 family) |
| PowerShell | 7.6.9 |
| `uv` | 0.11.30 |
| Project Python (`uv run`) | 3.11.9 |
| System `python` | 3.13.2 |
| Node.js | v22.14.0 |
| GPU | NVIDIA GeForce RTX 5070 Ti, 16,303 MiB |
| NVIDIA driver | 621.14 |
| PyTorch CUDA | 2.12.1+cu130; CUDA 13.0; `torch.cuda.is_available()` and `cuda_is_usable()` true |

Project environment packages: FastAPI 0.162.5, Starlette 1.10.0, NumPy 2.4.6, SciPy 1.17.1, trimesh 5.2.1, CadQuery 2.8.0, Pydantic 2.14.3, PyMeshLab 2025.7.post1, pytest 9.2.0, Playwright 1.65.1. The local project package is run from the checkout, not installed as a wheel.

## Test evidence

Executed with `--no-testmon`:

| Command | Result |
|---|---|
| `uv run pytest -m "not browser" --no-testmon --tb=short` | 1,607 passed, 6 skipped, 86 deselected; 1 Starlette/httpx deprecation warning; 1,033.37 s |
| `uv run pytest -m browser --no-testmon --tb=short` | 85 passed, 1 skipped, 1,613 deselected; 1 Starlette/httpx deprecation warning; 580.01 s |
| `uv run pytest -m browser tests/test_general_browser_gui.py tests/test_browser_gui.py::test_chromium_gui_with_same_origin_session --no-testmon -q --tb=short` | 2 passed after the capability-discovery race fix |

The non-browser full run preceded the final JavaScript-only capability-discovery race fix. The full browser run and the focused browser rerun followed it. `node --check web/app.js`, Python `py_compile` for the changed API/engine/checkpoint modules, and `git diff --check` passed after the final edit. Browser/HTTP tests report an existing Starlette warning recommending `httpx2`.

## Evidence limits

- These are local source/test results, not clean-room installer acceptance or a fresh CI run.
- Physical Ferret multi-view scans, a registered reference photo, and 15 traceable independent CMM measurements were not available; no physical-accuracy claim follows from these tests.
- CUDA was detected and usable, but no separate GPU-marked full command or sustained VRAM benchmark was run in this snapshot.
- The current working tree is not clean; this baseline intentionally records rather than resolves its unrelated modifications.

## Current snapshot — 2026-11-18

Fresh S2C-001 inventory. This supplements the historical snapshot above; it does not replace its test receipts.

| Field | Observed |
|---|---|
| Root / branch / HEAD | `C:\Ostatní\Scan2Cad` / `master` / `0874351b83273ae7830bc3afa873ff1426968647` |
| Git state | 68 tracked paths modified, 2 untracked, 0 staged, 0 conflicts; shared dirty baseline preserved |
| OS / PowerShell | Windows NT 10.0.26300.0 (Windows 11 family) / 7.6.9 |
| Toolchain | uv 0.11.30; project Python 3.11.9; Node.js 22.14.0 |
| GPU | NVIDIA GeForce RTX 5070 Ti, 16,303 MiB; driver 621.24 |
| CUDA | PyTorch 2.12.1+cu130, CUDA 13.0; `torch.cuda.is_available()` and `cuda_is_usable()` true |
| Project packages | FastAPI 0.162.5; Starlette 1.10.0; NumPy 2.4.6; SciPy 1.17.1; trimesh 5.2.1; CadQuery 2.8.0; Pydantic 2.14.3; PyMeshLab 2025.7.post1; pytest 9.2.0; Playwright 1.65.1 |

Fresh focused runs on this snapshot:

| Scope | Result |
|---|---|
| S2C-100–107 MCP: six named MCP/cleaning/symmetry modules, marker-selected | 118 passed, one Starlette deprecation warning, 259.02 s |
| S2C-010/011 and S2C-055/058/060/063/065/066: eleven named unit/integration modules | 162 passed, 55 deselected, one Starlette deprecation warning, 160.48 s |
| Adversarial AI reply, surface question, cleaning undo, symmetry adjustment: four named Chromium cases | 4 passed, one Starlette deprecation warning, 56.77 s |

The 1,719 non-browser and 88 browser full-suite runs remain historical (2026-11-17), not a full run on this snapshot. No fresh CI run, clean Windows install, or physical CMM acceptance was performed. Physical acceptance remains 0/15.

Current changed-path inventory (68 tracked):

```text
.github/workflows/ci.yml
README_STAGE6_HANDOFF.md
docs/AUDIT10_AGENT_REMAINING.md
docs/AUDIT11_AGENT_REMAINING.md
docs/AUDIT12_AGENT_REMAINING.md
docs/AUDIT13_AGENT_REMAINING.md
docs/AUDIT14_AGENT_REMAINING.md
docs/AUDIT15_AGENT_REMAINING.md
docs/AUDIT16_AGENT_REMAINING.md
docs/AUDIT17_AGENT_REMAINING.md
docs/AUDIT5_AGENT_REMAINING.md
docs/AUDIT8_AGENT_REMAINING.md
docs/AUDIT9_AGENT_REMAINING.md
docs/FINAL_COMPLETION_PLAN.md
docs/archive/plans/IMPLEMENTATION_PLAN_UNCHANGED.md
docs/IMPLEMENTATION_STATUS.md
docs/RELEASE_EVIDENCE.md
docs/REQUIREMENTS_TRACEABILITY.md
docs/S2C-053_GENERIC_SCAN_FEATURE_GRAPH_DESIGN.md
docs/SCAN2CAD_AUDIT_BASELINE_2026-11-16.md
docs/SCAN2CAD_AUDIT_TRACEABILITY.md
docs/SCAN2CAD_PRODUCT_SPEC.md
docs/TEST_REPORT.md
docs/TEST_REPORT_STAGE2.md
docs/TEST_REPORT_STAGE3.md
docs/TEST_REPORT_STAGE4.md
docs/TEST_REPORT_STAGE5.md
docs/TEST_REPORT_STAGE6.md
docs/TEST_REPORT_STAGE8.md
docs/superpowers/plans/2026-11-08-scan2cad-product-improvement.md
plán.md
pyproject.toml
scan2cad_recovery/api.py
scan2cad_recovery/cad_copilot.py
scan2cad_recovery/conpty_terminal.py
scan2cad_recovery/general_reconstruction.py
scan2cad_recovery/geometry_evidence.py
scan2cad_recovery/gpu_pointcloud.py
scan2cad_recovery/gpu_scheduler.py
scan2cad_recovery/mcp_server.py
scan2cad_recovery/model_manager.py
scan2cad_recovery/path_policy.py
scan2cad_recovery/scan_cleaning.py
scan2cad_recovery/worker_protocol.py
scripts/benchmark_performance.py
tests/regression/test_depth_map_visibility.py
tests/regression/test_fixture_thin_detail_protection.py
tests/regression/test_ply_intake.py
tests/regression/test_ransac_fit.py
tests/regression/test_scan_unit_normalization.py
tests/test_browser_gui.py
tests/test_cad_compiler.py
tests/test_conpty_terminal.py
tests/test_general_reconstruction.py
tests/test_gpu_knn.py
tests/test_importers.py
tests/test_mesh_topology_preservation.py
tests/test_model_manager.py
tests/test_multiscan_registration.py
tests/test_path_policy.py
tests/test_performance_and_scheduling.py
tests/test_photo_pose_ui.py
tests/test_photo_projection.py
tests/test_reference_comparison_browser.py
tests/test_scan_cleaning.py
tests/test_scan_feature_graph.py
uv.lock
web/app.js
```

Current untracked paths: `docs/S2C-054_AUTOMATIC_SECTION_VALIDATION_DESIGN.md`, `docs/SCAN2CAD_COMPLETION_PLAN.md`.
