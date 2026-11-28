# PCVR HUD Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the default Scan2CAD PCVR HUD readable, centered, and visually consistent while keeping passthrough useful.

**Architecture:** Keep the generated Unity world-space HUD and its existing controller/event bindings. Adjust the scene builder's panel layout and shared text/button styling, then localize the HUD's dynamic labels and routine status copy.

**Tech Stack:** Unity 6, C#, UnityEngine.UI, Meta XR / OVRInput.

**Spec:** [2026-11-28-pcvr-gui-polish-design.md](../specs/2026-11-28-pcvr-gui-polish-design.md)

## Global Constraints

- Keep the physical work area and passthrough visible in compact mode.
- Keep all existing button callbacks, OVRInput bindings, workflow actions, error codes, and safety prompts.
- Add no dependencies and do not change reconstruction geometry or semantics.
- Use concise Czech for user-facing phases, buttons, and routine statuses.
- Preserve existing uncommitted changes in both target source files.

## Review Focus

- Compact HUD text and buttons do not overlap; verify the visible bounds at the configured world scale.
- All four workflow stages still map to the same orchestrator callbacks.
- Error/status details remain available when capture, workspace, or orchestrator services are absent.
- Export, review acceptance, and workflow cancellation labels remain distinct and their existing callbacks are unchanged.
- The full cockpit remains usable after compact-mode layout changes.

---

### Task 1: Polish the generated PCVR HUD and cockpit

**Files:**
- Modify: `pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs`
- Modify: `pcvr/Assets/Scan2CAD/QuestCaptureHud.cs`
- Validate: Unity PCVR editor preflight and simulator screenshot

**Interfaces:**
- Consumes: Existing `QuestCaptureHud` and `QuestStudioOrchestrator` callbacks; existing workspace/capture status properties.
- Produces: Same generated Unity scene and public callbacks with clearer compact and full-panel presentation.

- [ ] Record the current `QuestPcvrBuild.Validate` result before the UI edits.
- [ ] Update the compact HUD dimensions, position, typography, and button spacing in `QuestPcvrSceneBuilder.BuildHud`; remove compact-panel/text/button overlap.
- [ ] Give generated buttons consistent readable text and visible interaction states while retaining every current callback.
- [ ] Translate user-facing stage, workflow, action, and routine status strings in `QuestCaptureHud` and the scene builder; keep technical error codes intact.
- [ ] Run `Scan2CAD > Validate Quest PCVR Project` in Unity Editor and confirm it passes.
- [ ] Rebuild and launch `dist/pcvr/Scan2CAD_VR.exe`; inspect a Meta XR Simulator screenshot for readable compact and full-panel states. If GUI input remains unavailable, record that limitation and retain source/build evidence.
