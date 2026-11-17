# Scan2CAD audit baseline — 2026-11-16

Snapshot for S2C-001. Captured from `C:\Ostatní\Scan2Cad`; the checkout was already dirty, so this is an inventory, not a clean-base comparison. Preserve all listed changes.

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
