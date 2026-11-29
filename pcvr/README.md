# Scan2CAD Quest 3 PCVR companion — guided real-time capture

This folder contains an **experimental Unity 6 Windows PCVR companion** for Quest 3 connected through **Meta Horizon Link**. It reuses the local Scan2CAD Python backend, never opens a LAN endpoint, and shows the real environment via passthrough rather than a virtual room.

The engineering code is present, but **a tested Windows executable is not supplied**. An actual Quest 3, a compatible Meta Horizon Link runtime, Unity 6 with Meta XR SDK and physical calibration samples are needed before this PR can be accepted.

## What is implemented

- **Passthrough workspace:** generate an OVRCameraRig-based Unity scene with colored original-scan point overlay (cyan), potential open-boundary warnings (red), a guidance target and a small world-space status HUD. This is a mixed-reality passthrough UNDERLAY, not an opaque VR room.
- **Stereo capture:** left and right RGB camera access, source timestamps, per-camera pose/intrinsics and bounded JPEG encoding.
- **Live connection:** authenticated WebSocket with per-pair guidance, optional OpenCV sparse stereo preview (unverified points), incremental immutable image storage and individual capture workflow IDs.
- **Rotating parts:** optional AprilTag 36h11 marker tracking using both cameras. Both must see the tag and agree on pose; otherwise that pair is rejected and the user sees a tracking warning.
- **Review:** source geometry never changes automatically. With a calibrated source, separate `QUEST_REVIEW_ONLY_OBSERVATIONS` PLY files preserve provisional points. Explicit hash-bound user confirmation can import that PLY as a **new, uncalibrated** source asset, never replacing the original scan or triggering CAD.

## Native VR workspace (new)

The physical Scan2CAD scan can stay on the desk while you switch into a separate **freeform 3D inspection viewer**. This is a world-space scene, not a 2D screenshot of the web preview.

- **Source scans AND CAD candidates** use Scan2CAD's existing authorized, bounded preview services. Real tessellated triangles are drawn as a shaded Unity mesh, and point-only scans stay point clouds. The source remains immutable.
- **Project picker inside Quest:** select your Scan2CAD project from `GET /api/v1/quest/projects`; project/asset/revision environment variables are optional. Browse actual scans, CAD candidates, and separate UNVERIFIED Quest observation clouds with the prev/next model controls.
- **Move, rotate and scale the preview in mid-air** using controller grips and joysticks. Hold one grip to drag the model; hold both grips to rotate and resize around the midpoint. Use index triggers to zoom and press the left thumbstick to reset view.
- **Inspect vs capture** with right-stick click or the cockpit button. Inspection transforms **never** propagate to `object_to_stage`, CAD units or marker registration. Capture requires a physically scaled source, shows the normal 1:1 MR overlay and keeps the inspection display hidden.
- **VR workflow controls:** start a real selected-source CAD analysis, browse the number of proposals, select an existing workflow and pause/resume/cancel it (double-confirm cancellation). Preview camera observations independently and double-confirm risk acknowledgement to import them as a NEW uncalibrated scan. Read-only CAD/source preview is still subordinate to the existing desktop review gates.
- **World-space controller UI ray:** aim the **right controller** at the panel and press its index trigger. The pointer is a real Unity `GraphicRaycaster`, independent of editor mouse. Hide the entire panel using the menu button.
- **All remaining desktop functionality:** the `Full Studio (PC)` button opens the existing locally hosted Scan2CAD Studio in the Windows browser; use **Meta Link Desktop** to see and operate that window in the headset. This is an explicit fallback rather than an untested embedded WebView.

**Not full native feature parity yet:** all of the advanced desktop CAD authoring, interactive feature editing, question forms, source upload, 2D photo annotation, GPU jobs and report controls have not been ported individually to Unity. Only the named VR workspace features above are implemented as native controls. Do not remove the desktop preview; it remains the compatibility/fallback path.

The new work lives in `QuestVrModelViewport.cs`, `QuestVrWorkspace.cs`, `QuestVrHudPointer.cs` and `scan2cad_recovery/quest_workspace_api.py`. Backend API coverage: `tests/test_quest_workspace.py`.

## Reproduce locally

### 1. Start the Scan2CAD server

Use **the same** 32+ character secret in both processes, and pin an explicit port so Unity does not guess (normal Scan2CAD otherwise chooses an OS-assigned ephemeral port).

PowerShell example:

```powershell
$env:SCAN2CAD_SESSION_TOKEN = '<32+-character-secret-from-a-safe-secret-manager>'
uv run --locked scan2cad-recovery --port 8765 --data-dir "$PWD\workspace"
```

Import an original 3D scan through the normal Scan2CAD Studio and calibrate its physical scale. You can select project and model directly in the headset; copying IDs is no longer mandatory.

### 2. Configure Unity

Install Unity editor **6000.0.66f2** and Meta XR SDK / Meta Horizon Link (Passthrough Camera API over Link, developer runtime features and camera permission enabled). Open `pcvr/` as a Unity project. The Unity Package manifest targets `com.meta.xr.mrutilitykit` **209.0.0**.

In Unity, use **Scan2CAD > Generate Quest PCVR Passthrough Scene**. The editor tool looks up your locally installed Meta **OVRCameraRig** prefab and creates a scene under `Assets/Scenes/Scan2CADQuestPCVR.unity` with the stereo cameras, passthrough, source overlay, controller control script, HUD and guidance.

Configure the XR/OpenXR loader and camera permissions with the Meta Project Setup tool, then use Play-in-Editor with Quest 3 connected through Horizon Link. The scene generator assumes a compatible Meta XR prefab and API version. On 2026-11-29, the generated scene and Windows player compiled successfully with Unity 6000.5.4f1 in explicit compatibility mode; the project targets 6000.0.66f2. Quest runtime, passthrough, controller flows, camera calibration and physical accuracy remain unverified.

Set the same local backend token in Unity's process environment. Project/source/revision are **optional**, because projects can now be selected in the headset:

```powershell
$env:SCAN2CAD_SESSION_TOKEN = '<same-backend-secret>'
$env:SCAN2CAD_PCVR_SERVER   = 'http://127.0.0.1:8765'
# Optional project/source preselection:
# $env:SCAN2CAD_PCVR_PROJECT  = 'project-<24-hex-chars>'
# $env:SCAN2CAD_PCVR_ASSET    = 'asset-<24-hex-chars>'
# $env:SCAN2CAD_PCVR_REVISION = '2'
# Start Unity Hub / Unity Editor from this environment.
```

Only for optional preselection, provide the real current project revision; the backend rejects stale revisions. The headset's project browser handles this otherwise.

### 3. Scan through passthrough

1. Align the digital scan overlay with the *stationary* physical object using thumbsticks. This visual alignment is **not independent geometric calibration**.
2. **X** starts a live capture connection, **A** captures an individual synchronized stereo keyframe, **Y** finishes and saves any remaining batch; **Menu** shows/hides the HUD. In Unity Editor, the generated HUD also has buttons.
3. Automatic sampling defaults off, to prevent accidental recording of a moving untracked object.
4. For rotating parts, securely mount an accurately sized AprilTag 36h11 to the same moving fixture, position the virtual marker anchor to reflect its physical offset from the part, and explicitly enable **QuestMarkerConfig**. With successful two-camera tracking, the server adjusts the part's pose each frame and the Unity client can sample continuously.
5. Check the live status, sparse green experimental points and yellow next-view marker. **Red open edges are only candidates for incomplete scan boundaries, not confirmed missing geometry.**
6. Select **Captured points · unverified** in the VR workspace to inspect the new point cloud. Choose **Review captured points**, read the proposal pages, then choose **Import unverified points** to import a separate uncalibrated source. This explicit review is bound to the selected project, revision and capture. Use normal multiscan registration and independent dimensional validation before CAD export.

## Enable optional stereo geometry and AprilTag tracking on Windows

Install the project normally first (`uv sync --locked`). Then explicitly install the optional OpenCV runtime **into the existing virtual environment**, without modifying the shared locked Python requirements:

```powershell
.\scripts\install_pcvr_opencv.ps1
```

After this, launch using `uv run --no-sync scan2cad-recovery --port 8765 --data-dir "$PWD\workspace"`, so that `uv` does not remove the untracked optional OpenCV package. Check `python -c "import cv2; print(cv2.__version__, hasattr(cv2, 'aruco'))"` inside the virtual environment.

**Important:** installing OpenCV alone does not calibrate cameras or validate 3D reconstruction. The Ubuntu/Linux and Windows CI jobs remain unchanged; the optional module is not automatically added to `uv.lock`.

## Security and accuracy

- Unity processes **never put bearer tokens in scenes**. The server remains loopback-only.
- Every stereo image must pass SHA-256, resolution, rigid-pose and timestamp validation.
- Pair feedback is advisory. A tracked marker is not proof of calibrated accuracy; lost tracking rejects frames.
- No automated source replacement, hidden fusion, silent CAD export or metrology certification.

## Automated and hardware tests

Run the relevant Python tests with the locked Windows environment:

```powershell
uv run --locked pytest -q --no-testmon tests/test_quest_capture.py tests/test_quest_live.py tests/test_quest_geometry.py tests/test_quest_observations.py tests/test_quest_workspace.py
```

OpenCV contrib (`cv2.aruco`) is an **optional** host dependency not yet integrated into the Windows `uv.lock`; without it the server reports unavailable tracking/point preview rather than silently claiming reconstruction. The project CI and Unity compilation must pass before this draft PR is merged.

Full wire protocol, verification limits, geometry provenance and remaining real-device acceptance: [docs/QUEST_PCVR_REALTIME.md](../docs/QUEST_PCVR_REALTIME.md).

## Unity preflight and Windows PCVR build

The repo now includes `pcvr/Assets/Scan2CAD/Editor/QuestPcvrBuild.cs`:

1. In Unity 6000.0.66f2, import Meta XR SDK and generate the passthrough scene with **Scan2CAD > Generate Quest PCVR Passthrough Scene**.
2. Run **Scan2CAD > Validate Quest PCVR Project** to verify the Unity scene and Meta XR prefab dependency.
3. Run **Scan2CAD > Build Windows PCVR Companion**. Output: `pcvr/Builds/Scan2CAD-PCVR.exe`, gitignored. **This build has not been run or verified here.**
4. Verify cameras/passthrough/marker localization in physical Quest 3 via Meta Horizon Link. The captured intrinsics now account for MRUK's center crop and retain microsecond sensor timestamps. Actual JPEG orientation and physical geometry error remain device-calibration requirements.

**No Unity runtime, compiler, Meta Link or physical Quest 3 is available in this session.** Do not call this prototype a validated production-ready CAD/metrology scanner until the real device and build gates pass.

## Read-only Windows backend preflight

After starting the Scan2CAD backend and configuring the shared bearer token,
run this in the repository root:

```powershell
uv run --no-sync python scripts/verify_pcvr_backend.py
```

This verifies that the localhost project picker, native VR catalog and
bounded source geometry preview respond correctly, without modifying any
project. It does **not** test Meta Quest cameras, passthrough, Unity compilation,
3D registration or metrology.

The Unity scene/field wiring is also covered by Python-only static tests:

```powershell
uv run --no-sync pytest -q tests/test_pcvr_static_contracts.py
```

**Offline safety:** the headset blocks model/project switching and starting
realtime capture while offline stereopairs are waiting to upload. The B button
uploads an offline capture; on camera read failure, previously collected pairs
are retained. The WebSocket server also attempts to persist already accepted
pairs when a live client disconnects. Storage/DB errors remain a separate
recovery limitation.

## Release readiness and remaining testing

Use the [Quest 3 PCVR acceptance protocol](../docs/QUEST_PCVR_ACCEPTANCE.md)
for the exact Windows build, device calibration, stereo reliability and
native VR interface checks required before merging PR #2.

The Meta camera bridge now snapshots left **and** right pixel buffers before
either JPEG encoding and checks sensor timestamps before accepting them.
The live backend blocks same-session timestamp replay from either eye,
reports baseline/orientation/sync diagnostics, and refuses to generate
3D preview points when the submitted stereo rig poses are implausible.
After a disconnected server-side flush, the cockpit refreshes the project
revision only when no capture session or offline photos remain in flight.

A retry of GitHub Actions run `44935890044` still failed before any job
reported steps or runner identity; this cannot be used as a passing or
diagnostic Python/Unity test. Unity/Quest hardware validation remains open.

## 2026-11-21 end-to-end hardening update

- Added real-module synthetic rotating-target smoke `python scripts/verify_pcvr_geometry.py` and an independent Linux CI workflow `.github/workflows/pcvr-geometry.yml`. Both are **synthetic-only**: successful results are not headset or mechanical accuracy certification.
- Stereo reconstruction now rejects epipolar-inconsistent OpenCV keypoint matches, including non-rectified rigs with different per-eye intrinsics. Native `cv2.error` exceptions fail closed instead of crashing the WebSocket.
- In rotating-object mode the physical overlay is hidden if stereo AprilTag tracking is lost; it becomes visible again only after a confirmed marker reacquisition.
- The headset opens with a compact translucent status strip; choose **Tools** to expand native controls and **Minimize** to collapse them. Menu hides the UI and controller laser.
- Windows build preflight refuses to build unless **OpenXR is configured for Standalone Windows** under Unity XR Plug-in Management.
- **Controller A/B duplication is fixed:** `QuestCaptureHud` exclusively owns A (capture) and B (upload offline); `QuestAlignmentControls` only changes physical alignment. When realtime is active A sends one pair through WebSocket, while B is disabled. When realtime is inactive A collects local stereopairs and B uploads their ZIP to Scan2CAD. There is also an **Upload offline (B)** button in the expanded cockpit. Previous frames remain queued if the server rejects an upload.
- Additional tests cover rotated AprilTag poses, binocular stereo projection, replay, epipolar mismatch, native OpenCV failure, single controller input ownership, compact HUD and physical overlay loss/recovery.

**Not finished:** the repository still has no validated Unity/Meta Quest 3 binary or physical calibration data. Dense GPU photogrammetric surface fusion and all advanced CAD editor functionality native to VR are still out of scope of the implemented prototype. The original desktop Studio remains the complete fallback through Meta Link Desktop. Do not merge the Draft PR as a production release.

## Session-wide rotating-object stereo fusion (experimental)

Quest PCVR now supports a cumulative, bounded **review-only** point cloud:

1. Stereo captures use synchronized camera sensor timestamps.
2. When the physical target is rotated, AprilTag tracking must succeed in both eyes; lost tracking hides the stale physical overlay.
3. Sparse ORB stereo matches first pass known-camera epipolar checks.
4. If those checks pass, quest_dense_preview.py applies zero-distortion stereo rectification, left/right-consistent OpenCV SGBM depth, and bounded conversion into object-local millimetres.
5. quest_live.py merges sparse and dense points and sends at most 1,800 points per live feedback event.
6. quest_fusion.py keeps a deterministic 2 mm voxelized sample of no more than 25,000 points across the **entire live session**. After every six stereo pairs, a review-only PLY snapshot contains all accumulated views, not just the last six. Image evidence remains immutable in separate photo batches.
7. The newest Quest observation remains review-only. Accept review requires explicit double confirmation and produces a NEW uncalibrated scan; no gaps or CAD faces are inferred automatically.

On Windows with Unity 6 and Meta XR SDK installed, run from the repository root:

    powershell -ExecutionPolicy Bypass -File .\scripts\build_pcvr_windows.ps1

This headless command generates the Unity scene, requires Standalone OpenXR, builds a Windows PCVR EXE, optionally checks the authenticated loopback backend, and writes build logs and SHA-256 manifest under ignored pcvr/BuildLogs/. It does not store bearer tokens or replace physical-device tests.

Synthetic verification commands with optional OpenCV contrib installed:

    python scripts/verify_pcvr_geometry.py
    pytest -q tests/test_quest_dense_preview.py tests/test_quest_fusion.py tests/test_quest_geometry.py tests/test_quest_live.py

**Important:** stereo depth assumes no camera lens distortion until verified calibration data are available. There is no trusted object/background segmentation, true surface meshing or automatic geometric gap closure. The cloud may include unverified background pixels and must be physically registered and measured before CAD acceptance. Full native advanced CAD editor functionality and actual Quest 3 / Meta Link testing are still outstanding.

## Safety and robustness corrections (2026-11-21)

- The headset project picker returns **at most 128** entries. `truncated`
  is true only when there is a 129th project, not merely 128 projects.
- Switching projects in inspection mode is blocked when offline stereo
  photographs remain queued, the ZIP is uploading, or a WebSocket session is
  active. The selected project label changes only after the capture bridge
  accepts the switch.
- Model preview responses are validated for identity, expected model type,
  unchanged geometry, explicit review status, non-null arrays and bounded
  counts. Invalid or incomplete responses cannot leave stale geometry from
  another selected project visible.
- Offline photos are **retained** until the server confirms the expected
  workflow ID, revision increment, complete image count, and review-required
  status. Network ambiguity still needs manual reconciliation; this is not
  crash-safe offline persistence.
- Unity's live 2mm display voxel set stops growing when its point limit is
  reached. All three axes use floor-based voxels, matching Python and avoiding
  an unbounded auxiliary `HashSet`.
- Deterministic multiview voxel-fusion tie-breaking now handles 32-bit hash
  collisions independently of camera order.
- When a tracked physical object is lost, switching between inspection and
  capture modes cannot accidentally reactivate an outdated 1:1 overlay.
- The camera timestamp conversion uses UTC epoch ticks compatible with
  Unity's supported C# compatibility profiles.

These safeguards are committed, but the branch remains a **Draft PR**.
Live Quest 3 camera/image-origin verification, Unity compilation, full
desktop CAD feature parity and independent measurement accuracy remain
unverified and therefore cannot be called complete.

## Guided interface and language

The companion opens a compact **current task** card with the current project and
model, the next action and the instruction for any active tool. Open **Workspace** to
see **Add scans → Prepare → Build model → Review & export**, the current instruction,
one recommended action, and context-specific tools. Back and Next stop at the
ends of the workflow. A stage is available only when its required project,
source, confirmed scale or CAD candidate exists; visiting a step does not count
as completed work.

The initial language is **English**, regardless of Windows language. Use
**English / Čeština** in the workspace or wrist palette to switch immediately.
The explicit choice is saved locally using `scan2cad.ui.language`; switching
preserves the selected project/model, pending scale choice and ongoing operation.
Project names, filenames, protocol identifiers and technical diagnostics remain
unchanged. Long display names are shortened in the header; complete names and
model identifiers remain in **Technical details**. Details have previous/next
pages and keep a stable snapshot while reading; **Refresh details** loads current
messages. A background refresh does not repeatedly revive an old error banner.

### First model

1. Create or open a project and import a PLY, OBJ or STL scan in desktop Studio.
   The VR workspace provides **Open on PC** and **Refresh projects**.
2. Select the source in VR. In **Prepare**, choose the units used by the scanner
   export and explicitly confirm. No unit is preselected. If units are unknown,
   establish a measured reference in desktop Studio instead of guessing.
3. In **Build model**, analyze the scan. Read the proposed dimensions/extent, then
   confirm the proposal to start reconstruction. The general reconstruction path
   is the default. The completed candidate is selected for review.
4. Rotate and inspect the result in **Review & export**. Export remains subject
   to the backend's model and geometry checks. A rendered preview, tracked probe
   measurement or distance heatmap is not certified metrology.

The tool sections describe their contents: **Capture & projects**, **Cleanup &
measurement**, **Model tools & jobs**, and **Inspect & measure**. **Background
jobs** shows the selected job and its status, with pause/resume/stop available
only in supported states. Stopping a job still requires a second, explicitly
labelled **Stop job now** action.

Cleanup, parameter edits, reconstruction and importing unverified captures have
a dedicated proposal review area. Long proposals use readable pages; the primary
action advances the review until the last page before offering apply/import.
Discard remains available throughout. Original sources and existing candidate
versions are retained. The wrist palette opens the complete review instead of
confirming a hidden change. Captured-point import has no time pressure: its review
is bound to project/revision/capture identity and invalidates if that context changes.

An active tool has a visible status and **Stop tool** action. Measurements and
direct edits also use the main action to finish the tool. Starting another tool,
changing the selected model, or leaving the stage ends the previous tool. Local
undo history is cleared when manually switching models/projects so a brush stroke
cannot be applied to another scan. Automatic CAD version selection after an edit,
Undo or Redo keeps that version history. After cleanup review, the companion returns to model
view when the operation and explicit review are complete.

### Controls

Aim the right controller at a UI button and release its trigger to activate it.
A canceled press, lost focus or disabled UI does not activate the button. UI
interaction suppresses brush, caliper, radius-gauge, direct-edit and history input.

In model view, grips move/resize the preview, the right stick rotates it, the
left stick moves it, and clicking the left stick resets the view. Clicking the
right stick switches physical capture/model view in **Add scans** when capture,
operation and proposal guards allow it; aiming at UI suppresses that shortcut.
Preview zoom does not change physical calibration. In physical capture, **A**
captures a stereo pair, **B** uploads queued pairs, **X** starts live capture and
**Y** finishes it. In distance comparison, **Y** probes a scan sample and does not
also trigger Redo. Explicitly
activated measurement tools record a point with **A**. **Menu** hides/restores
the main panel while the wrist palette remains available.

### Model loading and recovery

Routine catalog refreshes run quietly. They defer while a measurement, direct edit,
model manipulation, capture or proposal review is active; an activity that begins
while a request is in flight also protects its context. User requests take priority
over a quiet catalog read. Project, revision and preview-request checks prevent late
responses from restoring an earlier selection or an earlier project's stage.

Catalog updates preserve the current model by ID. If a completed build selects a
new model, or a removed model requires a replacement, the previous geometry is
cleared before the new identity is shown and the matching preview is loaded. A
change in source units also reloads the preview. Manual model/project changes clear
local tool history; commit/Undo/Redo selection of a CAD version keeps its history.

The main panel and wrist action show **Loading preview…** while geometry is loading.
If loading fails, **Retry preview** becomes the main action in both compact and full
views. The failure remains visible through routine catalog refreshes until a retry
or a different selection succeeds. Inspection tools and VR export wait for a matching
loaded preview; **Open on PC** and the model navigation remain available. Exact HTTP
and geometry messages stay in **Technical details**.

### Verification before a headset release

The runtime HUD creates the same interface in editor Play mode and packaged
builds. The checked-in scene and generator retain subsystem bindings; the old
serialized button hierarchy is removed. New code does not require a user to
manually regenerate the scene before the guided interface appears.

Automated source/scene checks and the production .NET behavior harness are not
substitutes for Unity and hardware validation. Before release:

- Compile the project with its pinned Unity/Meta packages and run the PCVR build.
- On Quest 3, check both languages for legibility, clipping and comfortable panel
  placement; verify the wrist gaze dwell and ray targeting.
- Create/import, select units, analyze/review/build, inspect and export a real
  model. Switch language with an unconfirmed unit choice and during an operation.
- Verify that clicking UI cannot paint, record a measurement or start a direct
  edit; moving away while holding the trigger must cancel the UI click.
- Exercise live capture, queued offline uploads, disconnection/retry and pending
  proposal guards; confirm physical alignment is unchanged by preview zoom.
- Check cleanup and parameter before/after review, distance comparison and file
  export paths. Keep uncertified estimates clearly distinct from model approval.
- Review multi-page proposals and captured-point import in both languages. Verify
  that switching language preserves the pending proposal, all pages remain
  reachable, and no apply/import action appears before the final page has been
  displayed. Check model/job identity, active-tool exit, and stop-job confirmation.
- Keep a direct edit, measurement or proposal open across the automatic refresh
  interval and confirm it stays usable. Interrupt a preview load, retry it, and
  switch models/projects while a quiet request is in flight; check that the label,
  loaded geometry and enabled inspection/export actions always refer to the same
  selection. Confirm CAD Undo/Redo still selects its recorded model versions.
