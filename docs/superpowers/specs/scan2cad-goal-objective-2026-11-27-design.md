# Scan2CAD Goal Objective Completion Design

## Goal

Complete the five priorities in the active Codex goal while preserving the existing worktree changes and keeping all physical evidence truthful.

## Current State

- PCVR capture obtains left and right pixel buffers in `QuestCaptureBridge`; `QuestCaptureHud` displays capture status, but missing/black frames do not give the requested Link setting advice. The current dirty HUD also has duplicate serialized-field declarations that prevent compilation.
- `build_pcvr_windows.ps1` invokes Unity and records a hash manifest, while `QuestPcvrBuild` emits `pcvr/Builds/Scan2CAD-PCVR.exe`; the requested `dist/pcvr/Scan2CAD_VR.exe` and consistent Windows product metadata are absent. Unity 6000.0.66f2 is not installed on this host.
- `TechnicalDrawingGenerator` emits JSON, DXF and SVG. It lacks vector PDF, complete drawing metadata, ISO 129-1 hole/pitch dimensions and an isometric section. `reportlab` is not currently installed or declared.
- CNC export intentionally fails closed because dimensions alone cannot prove a safe path. The new postprocessors must serialize explicitly validated toolpath moves and must not turn extents into executable machining paths.
- The 15 files under `evidence/physical_scans` are explicitly synthetic, with no independent measurements or calibration certificates. `acceptance_validator` distinguishes synthetic from real evidence. Real physical CMM acceptance therefore needs operator-supplied source scans, reference measurements and calibration/CMM records.

## Design

1. Detect unusable camera data at the point of stereo readback. Distinguish an uncreated/empty buffer and an all-black frame, retain a bounded status code, and let the HUD show the exact requested Meta Quest Link instruction. Keep prior queued pairs intact on failure.
2. Use one canonical Unity Windows output path at `dist/pcvr/Scan2CAD_VR.exe`. Set product/company/version metadata in the Unity build entry point, verify the executable and companion data directory, and record hashes plus metadata in the PowerShell manifest. The manifest must state that headset and physical-camera acceptance were not run.
3. Extend the current drawing model with explicit title-block metadata and ISO-style dimension entities. Render the same vector geometry to PDF using ReportLab, preserving existing SVG/DXF interfaces. Add an isometric section for supported parametric features; explicitly report unsupported source geometry rather than label an approximation as a verified section. Require the generated PDF to remain vector-based.
4. Introduce a typed, validated toolpath input and three selectable postprocessors: GRBL/LinuxCNC ISO G-code, Heidenhain Klartext `.H`, and Fanuc `.NC`. Validate all coordinates, feeds, spindle values, bounds, tool changes and commands before serialization. Keep geometry-based toolpath generation fail-closed until it can prove a safe path.
5. Add a real-scan intake/receipt path that preserves source files, records SHA-256, physical scale source and uncertainty, CMM instrument/certificate references, measured values and provenance. Reject synthetic manifests as physical proof. Keep the existing 15-scan synthetic dataset unchanged and labeled synthetic.

## Acceptance

- Every software behavior has focused positive and negative unit/static-contract coverage.
- Drawing PDF opens, includes all required views/metadata/dimensions, remains vector content, and is visually inspected after rendering.
- CAM format tests cover deterministic output, format selection, bounds/finite validation and rejection of malformed or unvalidated paths.
- Dataset tests prove that current synthetic records remain unverified and that real intake requires immutable source/hash and calibration/CMM provenance.
- Unity compilation/build is verified only if a compatible Editor is available. Physical headset and CMM acceptance remain unverified until directly performed with real hardware and supplied evidence.

## Constraints

- Preserve current worktree changes; never run destructive Git cleanup/reset.
- Do not fabricate physical scans, CMM reports, calibration certificates or certification claims.
- Use `uv` for Python commands and pytest markers from `pyproject.toml`.
- Keep source changes narrow and inspect the full target diff before validation.
