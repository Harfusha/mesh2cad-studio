# Scan2CAD Goal Objective Implementation Plan

> **For agentic workers:** Follow the approved design in `docs/superpowers/specs/scan2cad-goal-objective-2026-11-27-design.md`. Work one task at a time and preserve the existing dirty worktree.

**Goal:** Complete all five remaining priorities from the active Codex goal with honest verification and external blockers recorded.

**Architecture:** Fix PCVR frame diagnostics at stereo readback and expose them through the existing HUD. Align Unity output and metadata around one distribution path. Extend the drawing model to vector PDF, add validated-move CNC serializers, and add provenance-gated real-scan intake while retaining synthetic fixtures as synthetic.

**Tech Stack:** Unity 6000 / C#, PowerShell 5.1, Python 3.11, ReportLab, pytest, existing scan/CMM validators.

**Spec:** `docs/superpowers/specs/scan2cad-goal-objective-2026-11-27-design.md`

## Global Constraints

- Keep the existing `master` worktree changes; do not reset, clean, or overwrite unrelated files.
- Use `uv run` and registered pytest markers.
- Never infer a physical CMM pass from synthetic data or fabricated certificates.
- A Unity build receipt does not prove headset passthrough, camera accuracy, or CAD accuracy.
- CNC output requires validated bounded moves; dimensions-only toolpaths remain rejected.

## Review Focus

- Camera readback that is uncreated, zero-length, wrong-sized, stale, or entirely black must give actionable Link advice and not erase older queued pairs.
- Unity build failures, missing executable/data directory, or absent metadata must fail the script before issuing a successful receipt.
- Drawing metadata with XML/PDF special characters, missing holes, and unsupported geometry must not produce false dimensions or a false section claim.
- CAM moves with NaN/Inf, out-of-bounds coordinates, invalid feeds, raw command injection, or unsupported arcs must be rejected before any file is written.
- Physical dataset entries with synthetic provenance, missing scale uncertainty, missing certificate identity, or mismatched hashes must remain blocked/unverified.

---

### Task 1: PCVR passthrough failure advice

**Files:**
- Modify: `pcvr/Assets/Scan2CAD/QuestCaptureBridge.cs`
- Modify: `pcvr/Assets/Scan2CAD/QuestCaptureHud.cs`
- Test: `tests/test_pcvr_static_contracts.py`

**Interfaces:** Keep stereo camera acquisition in `QuestCaptureBridge`; expose a stable status that the existing HUD can display.

- [x] Add static-contract cases for empty/uncreated buffers and black-frame detection; require the exact Meta Quest Link advice.
- [x] Verify the cases fail against current source.
- [x] Implement frame validation before encoding, preserve previously queued pairs, deduplicate the existing serialized HUD fields, and display the requested advice when capture is unavailable.
- [x] Run `uv run pytest -m unit tests/test_pcvr_static_contracts.py -q`.

### Task 2: Windows PCVR distribution build

**Files:**
- Modify: `scripts/build_pcvr_windows.ps1`
- Modify: `pcvr/Assets/Scan2CAD/Editor/QuestPcvrBuild.cs`
- Test: `tests/test_pcvr_static_contracts.py`

**Interfaces:** Unity's `BuildPlayerOptions.locationPathName` is the authoritative build target; PowerShell verifies the final package and emits its manifest.

- [x] Add static-contract tests for the required output path, metadata fields, executable/data-directory checks and truthful unverified hardware flags.
- [x] Verify tests fail against current paths.
- [x] Align Unity and PowerShell on `dist/pcvr/Scan2CAD_VR.exe`; set version, company and product metadata; hash the executable and package files.
- [x] Run focused tests and PowerShell parsing. Unity 6000.0.66f2 built the standalone package successfully; executable metadata, package hashes and 172 data files were verified. Quest 3/runtime acceptance remains unverified because no headset/runtime is available.

### Task 3: ISO technical drawing PDF

**Files:**
- Modify: `pyproject.toml`
- Modify: `scan2cad_recovery/drawing_generator.py`
- Test: `tests/test_drawing_generator.py`

**Interfaces:** Preserve `generate_json_drawing`, `render_svg` and `render_dxf`; add optional metadata and `render_pdf` without breaking existing callers.

- [x] Add failing tests for vector PDF output, required title-block fields, ISO 129-1 hole/pitch dimensions, and section view status.
- [x] Add ReportLab as a declared runtime dependency and lock it with the project tool.
- [x] Implement explicit metadata and dimensions in the common drawing model; render PDF vectors and preserve current exports.
- [x] Run focused pytest and render a sample PDF to PNG; inspect for clipping/overlap and confirm PDF paths/text are vector elements.

### Task 4: Selectable CNC postprocessors

**Files:**
- Modify: `scan2cad_recovery/cam_toolpath_generator.py`
- Test: `tests/test_cam_toolpath_generator.py`

**Interfaces:** Accept a typed validated move sequence, select a named postprocessor explicitly, and return/write one output per selected controller format.

- [x] Add failing tests for GRBL, LinuxCNC, Heidenhain and Fanuc output plus malformed, unbounded and injection attempts.
- [x] Implement strict move validation and deterministic formatters; never generate moves from extents alone.
- [x] Run `uv run pytest -m unit tests/test_cam_toolpath_generator.py -q`.

### Task 5: Provenance-gated real scan/CMM intake

**Files:**
- Add: `scan2cad_recovery/physical_dataset.py`
- Test: `tests/test_physical_dataset.py`, `tests/test_dataset_registry.py`

**Interfaces:** Intake copies/records scan hash, measured physical scale and uncertainty, source reference, instrument/certificate identity, CMM values and provenance; validation reports `UNVERIFIED` or `BLOCKED` until trusted evidence is complete.

- [x] Add failing tests for valid real intake, synthetic rejection as physical proof, hash mismatch, absent calibration evidence and malformed measurements.
- [x] Implement provenance-gated intake and integrity verification without changing legacy synthetic artifacts. Supplied CMM values/files remain unauthenticated and acceptance remains `NOT_RUN`.
- [x] Run focused pytest and verify the existing 15-scan manifest remains synthetic and unverified.
- [x] Archive the public Farman raw scans and published physical scale as `real-unmeasured`; keep the legacy 15-scenario acceptance unchanged.
- [ ] Keep object-level physical acceptance blocked until independent contact-probe CMM measurements and authentic calibration/certificate records are supplied and inspected.

### Task 6: Cross-scope validation and evidence

**Files:**
- Review all changed files from Tasks 1–5.

- [x] Run the focused target tests across PCVR, metrology, sketch constraints, machining standards, Studio API, drawing, CAM and dataset intake.
- [x] Run focused Ruff format/lint checks for changed Python files and PowerShell parsing.
- [x] Review the goal-scoped diff and retain unrelated dirty worktree changes.
- [x] Record Unity Editor and real physical evidence blockers explicitly; do not mark those acceptance criteria complete without direct receipts.
