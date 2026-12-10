# Scan2CAD Quest 3 PCVR companion

The companion runs on **Windows** and connects a Quest 3 through **Meta Horizon
Link** to the same local Scan2CAD backend as desktop Studio. It provides a native
3D workspace, guided modelling tools and experimental passthrough stereo capture.
It is a Windows PCVR application; this repository does not produce a standalone
Quest Android APK.

The source includes a configured Unity scene and build tooling. The recorded
[2026-11-30 Unity check](../docs/superpowers/evidence/pcvr-unity-compile-2026-11-30.json)
reports successful project import and C# compilation with Unity 6000.5.4f1. That
check did not exercise Play Mode, a player, Meta Link or a headset. Physical camera
calibration and Quest acceptance remain open; see the
[acceptance protocol](../docs/QUEST_PCVR_ACCEPTANCE.md).

## Requirements

| Component | Current source requirement |
| --- | --- |
| Host | Windows with the Scan2CAD backend and Meta Horizon Link |
| Unity Editor | **6000.5.4f1**, from [ProjectVersion.txt](ProjectSettings/ProjectVersion.txt), with Windows build support |
| Unity packages | MRUK **209.0.0**, OpenXR **1.17.1**, XR Management **4.5.4**; resolve the checked-in [manifest](Packages/manifest.json) and [package lock](Packages/packages-lock.json) |
| Headset | Quest 3 with working Link passthrough and camera permissions; verify this on the installed runtime/firmware |
| Python environment | Repository `uv.lock`; follow the [Windows installation guide](../docs/WINDOWS_CLEAN_INSTALL_GUIDE.md) |
| Stereo/AprilTag processing | Base `opencv-python-headless` comes from `uv.lock`; the optional PCVR helper installs a pinned contrib override and checks the marker API |

The backend, Unity Editor and Windows player run on the **same PC**. The companion
uses an authenticated `127.0.0.1` connection, not a LAN endpoint on the headset.

## Start from source

Run commands from the repository root, not from `pcvr/`.

### 1. Prepare the backend

```powershell
uv sync --locked --python 3.11 --extra test --extra quality
```

The locked backend already includes `opencv-python-headless`. The separate PCVR
workflow uses `opencv-contrib-python-headless==4.11.0.86` and verifies the
ArUco/AprilTag API. To use that optional override in the existing environment:

```powershell
.\scripts\install_pcvr_opencv.ps1
```

The helper installs the contrib distribution with `--no-deps`; both OpenCV
distributions provide the `cv2` import. It intentionally does not change
`uv.lock`. A later `uv sync --locked` can remove the override; rerun the helper
after synchronizing and use `uv run --no-sync` for the commands below. The helper
checks API availability, not physical camera calibration.

Configure the **same 32+ character secret** in the server and Unity/player process
environments, using a secret you generated locally. Do not store it in the Unity
scene, a committed script or a build manifest.

```powershell
$env:SCAN2CAD_SESSION_TOKEN = '<same-local-secret-of-at-least-32-characters>'
$env:SCAN2CAD_PCVR_SERVER = 'http://127.0.0.1:8765'
uv run --no-sync scan2cad-recovery --port 8765 --data-dir "$PWD\workspace"
```

The explicit port matters: the ordinary server default is an OS-assigned port.
Open `http://127.0.0.1:8765/studio/`, create a project and import a scan. Confirm its
physical scale before using the 1:1 capture overlay. Inspection can display an
uncalibrated scan, labelled in source units.

### 2. Open Unity or build the Windows player

Open `pcvr/` in the pinned Unity Editor **from an environment containing the same
token and server URL**. Unity Hub already running outside that environment will
not automatically inherit newly set variables. The checked-in scene is
`Assets/Scenes/Scan2CADQuestPCVR.unity`. The runtime builds the guided HUD, so
normal UI changes do not require manual scene regeneration.

For scene regeneration and a reproducible Windows build, use:

```powershell
uv run --locked --no-sync powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_pcvr_windows.ps1
```

The wrapper finds the editor version from `ProjectVersion.txt`, generates the
scene, sets the package version from `pyproject.toml`, configures the Standalone
OpenXR loader, validates the scene and builds the player. Use `-UnityEditorPath`
for a nonstandard editor location. The selected editor must match the pinned
version. Scene generation, player build, data-tree hashing and the optional
backend smoke share one 120-minute runtime deadline. Override it with
`-UnityTimeoutMinutes`. On timeout, the wrapper makes
a bounded `taskkill /T /F` attempt, verifies the Unity process identity and exit,
and fails closed if it cannot confirm termination; bounded cleanup can extend
the Unity budget by up to 11 seconds. The log path is included in the error.
The build consumes the checked-in scene and checks Unity's success message
before writing the manifest. Use **Generate Quest PCVR Passthrough Scene** in
the Unity editor when authoring scene changes, then commit the updated scene.
Each player build uses its own staging directory. The v3 manifest hashes the
executable and every file in the complete player. Desktop packaging verifies
those hashes before and after staging and requires the same clean source revision.
A player build or staging-validation failure leaves the previous distribution
available and reports the staging path for diagnostics.
`-SkipBackendSmoke` skips the optional live backend check.

Build outputs:

- The complete Windows player under `dist/pcvr/`, including `Scan2CAD_VR.exe`, Unity's runtime DLLs and the player data directories.
- `dist/pcvr/Scan2CAD_VR.build-manifest.json`, with executable and complete player SHA-256, source commit and dirty-tree status.
- A timestamped build log and a second manifest in `pcvr/BuildLogs/`.

Tauri packaging accepts the companion only when its manifest records a clean
source tree and a source commit matching the current repository `HEAD`. Rebuild
the PCVR distribution after changing commits or source files.

Keep the complete generated distribution together. Launch `Scan2CAD_VR.exe` from
the configured process environment. The build manifest explicitly records that
headset testing, camera calibration and geometric certification were not performed
by the build script.

When `dist/pcvr/` contains this complete distribution before the Windows desktop
build, Tauri bundles it and exposes **Settings → PCVR companion**. Desktop launch
passes the already-running loopback backend and session token; it starts no second
backend. Opening PCVR from Studio preselects the project and the loaded CAD
model or source scan. Desktop close or backend restart stops the managed player. If the
Unity distribution is absent, desktop packaging remains usable and the PCVR
control reports that the companion was not bundled.

The Unity menu also exposes **Generate Quest PCVR Passthrough Scene**, **Validate
Quest PCVR Project** and **Build Windows PCVR Companion**. A direct menu build
requires `SCAN2CAD_PCVR_VERSION`; the wrapper sets it from `pyproject.toml` and also
checks final executable metadata and writes the manifest. Running **Validate**
alone checks the current loader; **BuildWindows** configures OpenXR before that
validation. Verify Meta Project Setup, Link developer settings, passthrough and
camera access on the actual host before entering Play Mode or running the player.

### 3. Select a project

The native project picker reads local Scan2CAD projects. Manual IDs are optional:

```powershell
# Optional preselection in the Unity/player process environment:
# $env:SCAN2CAD_PCVR_PROJECT = 'project-<actual-id>'
# $env:SCAN2CAD_PCVR_ASSET = 'asset-<actual-id>'
# For a CAD model, use SCAN2CAD_PCVR_CANDIDATE='cad-<actual-id>' in place of SCAN2CAD_PCVR_ASSET.
# $env:SCAN2CAD_PCVR_REVISION = '<current-project-revision>'
```

Preselection requires all three real values and a current revision. The project
picker handles selection and revision refresh without those variables. **Open on
PC** opens the same local Studio in the Windows browser and carries the active
project ID so Studio reopens that project; no session token is put in the URL.
Meta Link Desktop can show that window in the headset.

## Guided interface and language

The first-run language is **English**, regardless of the Windows locale. Switch
with **English / Čeština** in the workspace or wrist palette. The explicit choice
is stored locally as `scan2cad.ui.language`. Project names, filenames, protocol
identifiers and technical diagnostics remain unchanged.

The compact **current task** card shows the selected project/model, next action
and active-tool instruction. **Workspace** opens four stages:

| Stage | Native controls and prerequisites |
| --- | --- |
| **Add scans** | Pick projects and existing models; open desktop import; enter physical capture for a calibrated source; review captured points |
| **Prepare** | Explicitly choose and confirm known source units; brush cleanup with a separate proposal; measurement and fixture-calibration tools |
| **Build model** | Analyze, review dimensions and confirm reconstruction; supported parameter edits; feature lines, detail level, distance comparison and selected background-job controls |
| **Review & export** | Inspect the selected candidate, view distance comparisons, use measurement tools and download STEP or STL |

Back and Next stop at the workflow ends. Required project, source, scale or CAD
candidate must exist before a stage becomes available. Visiting a stage does not
complete its work.

When desktop Studio and PCVR use the same project and local backend, stage
selection is shared. Each client checks for saved changes about every two
seconds. If no shared stage has been saved, the client keeps the step it chose
when opening the project. **Open on PC** restores the selected source scan or
saved CAD model in that project and keeps the saved stage.

Adaptive workflow controls use the project-scoped REST routes. Pause and cancel
are graceful requests that settle after the active pipeline reaches a checkpoint;
resume loads a matching checkpoint when available and otherwise restarts from
source. The live Unity client still needs build and headset validation.

### First model

1. Create/open a project and import PLY, OBJ or STL in desktop Studio, then select
   the source in VR. Use **Refresh projects** if needed.
2. In **Prepare**, choose the units used by the scanner export and explicitly
   confirm. No unit is preselected. If units are unknown, establish a measured
   reference in desktop Studio instead of guessing.
3. In **Build model**, analyze the scan, read the proposed dimensions/extent, then
   confirm reconstruction. Analysis and building are distinct actions.
4. Inspect the completed candidate in **Review & export**. STEP is the main
   export action; STL is available in the stage tools. Files are written under
   `Application.persistentDataPath/exports` on the Windows host, and **Technical
   details** reports the saved path. PCVR verifies the download checksum before
   replacing a saved export. Preview and export retain backend validation
   requirements; display in VR does not approve the model.

Native authoring covers the operations in the table, not every desktop tool.
Initial file/project creation, the complete CAD authoring interface, arbitrary
question forms, 2D photo annotation and the full reports/backup interface remain
in desktop Studio. A controller measurement or heatmap is an estimate, not an
independent calibration certificate.
The distance heatmap shows points after all PLY vertices validate for the
selected project and CAD model. Refresh the comparison after changing models.

Cleanup, supported parameter edits, reconstruction and captured-point import
have explicit proposal review. Long proposals are paged; apply/import becomes
available after the final page. Discard remains available throughout, and
captured-point review is bound to the project, revision and capture identity.
Background-job controls are enabled only for supported states; stopping a job
requires the labelled **Stop job now** confirmation.

Active tools show **Stop tool**. Changing stage, selected model or tool ends the
previous tool. Manual model/project changes clear local brush/edit history;
automatic selection of a new CAD version after an edit, Undo or Redo preserves
that candidate history.

### Controls

| Context | Control |
| --- | --- |
| UI | Aim the right-controller ray and release the index trigger over the same button; leaving it, losing focus or disabling it cancels the click |
| Model inspection | One grip drags; two grips rotate/resize; sticks move/rotate; index triggers zoom; left-stick click resets |
| Add scans | Right-stick click switches inspection/physical capture when project, scale and pending-operation guards permit it |
| Physical capture | **A** captures a pair; **B** uploads queued offline pairs; **X** starts live; **Y** finishes live |
| Explicit measurement tool | **A** records a point |
| Distance comparison | **Y** probes a scan sample and does not also redo an edit |
| Panel | **Menu** hides/restores the main panel; the wrist palette remains available |

UI interaction suppresses tool and model input. Inspection transforms affect the
preview only; they do not change source dimensions, CAD units or physical
`object_to_stage` alignment.

### Model loading and recovery

Routine catalog refreshes defer during manipulation, measurement, edits, capture
and proposal review. Model identity and project/revision checks reject stale
responses. **Loading preview…** blocks inspection/export until the matching
geometry is ready; a failure exposes **Retry preview** in compact and full views.
A preview validates geometry before publishing it. Replacing a source retires its
calibration collider immediately. Run `Scan2CAD.EditorTools.QuestViewportChecks.Run`
in Unity batch mode to check replacement and cleanup in Play Mode.
Model navigation and **Open on PC** remain available. Read full diagnostic text
in the paged **Technical details** panel; **Refresh details** updates its snapshot.

## Experimental passthrough capture

1. Select a physically scaled source and enter physical capture in **Add scans**.
   Align its 1:1 overlay to the stationary object. Visual alignment alone does not
   establish independently measured registration.
2. Use A/B for an offline batch or X/A/Y for a live session. Pending offline
   images block project/source switching and a new live session.
3. For a rotating object, set `QuestInHandCapture.Mode` to `FiducialPuck`, enable
   `QuestMarkerConfig`, and configure a measured AprilTag 36h11 rigidly fixed to
   the object/fixture with its real `object_to_marker` offset. A new tracked pose
   requires both cameras to see the tag and agree. On marker loss, Unity hides the
   physical overlay, but the backend's default hybrid mode can keep accepting
   review-only pairs using the last successful pose. Before the first lock, or
   with `hybrid_tracking: false`, the pair is rejected. The Unity start message
   currently has no hybrid toggle; see the [tracking behavior](../docs/QUEST_PCVR_REALTIME.md#motion-and-tracking-behavior).
4. Inspect **Captured points · unverified** separately. **Review captured points**
   followed by **Import unverified points** creates a **new, uncalibrated source**.
   It does not replace the original scan, close holes or approve CAD.

The streamer's continuous timer is off by default. A configured marker can enable
continuous sampling; the in-hand component also has a separate stillness-dwell
trigger, enabled by default, which can request a pair while live. Inspect these
settings before recording. A still virtual transform is not evidence that a
freely held physical object was tracked. Bare-hand/controller capture modes
remain subject to their backend review restrictions.

The OpenCV preview path provides sparse feature triangulation, dense SGBM preview and
bounded session-wide point fusion. These are provisional observations: distortion,
background contamination, physical registration and independent dimensional
accuracy still need device validation. Red open edges are possible scan boundaries;
next-view guidance is a camera-angle heuristic, not verified missing-surface coverage.
See [the protocol and geometry limits](../docs/QUEST_PCVR_REALTIME.md).

Offline images remain queued in memory until an accepted upload response. The
backend attempts to flush accepted pending live pairs on disconnect, but neither
path is a crash-safe capture journal. Reconcile an ambiguous upload against the
project before retrying it.

Brush history applies only to the loaded scan preview. Reloading the preview
discards its brush actions from Undo and Redo. CAD parameter history stays
available when the workspace keeps the same model history.

## Verification before a headset release

These are different checks with different scopes; record the source revision and
actual result of each run rather than copying an old pass count.

```powershell
# Source/protocol tests in the prepared environment:
uv run --no-sync pytest -q -m "unit or integration" --no-testmon tests/test_pcvr_static_contracts.py tests/test_pcvr_guided_presentation.py tests/test_quest_capture.py tests/test_quest_live.py tests/test_quest_geometry.py tests/test_quest_observations.py tests/test_quest_workspace.py

# Synthetic geometry with the PCVR OpenCV/API setup checked above:
uv run --no-sync python scripts/verify_pcvr_geometry.py

# Read-only check of a running backend, using the configured token/server:
uv run --no-sync python scripts/verify_pcvr_backend.py

# Production guidance, locale, and brush history using .NET 8:
dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release

# Production point-cloud grid parity against a full scan using .NET 10:
dotnet run --project pcvr/Tests/SpatialIndexRegression/SpatialIndexRegression.csproj --configuration Release

# Synthetic radius-gauge regression using the configured Unity Editor:
$gaugeLog = Join-Path $env:TEMP 'scan2cad-radius-gauge.log'
$unityArgs = @('-batchmode', '-nographics', '-quit', '-projectPath', ('"' + (Resolve-Path pcvr) + '"'),
  '-executeMethod', 'Scan2CAD.EditorTools.QuestRadiusGaugeChecks.Run', '-logFile', ('"' + $gaugeLog + '"'))
$check = Start-Process -FilePath $env:SCAN2CAD_UNITY_EDITOR -ArgumentList $unityArgs -Wait -PassThru -WindowStyle Hidden
if ($check.ExitCode -ne 0 -or -not (Select-String -LiteralPath $gaugeLog -SimpleMatch 'PCVR radius gauge checks passed' -Quiet)) {
    throw "Radius gauge check failed. See $gaugeLog"
}
```

To verify a HUD stage write, use an isolated backend and a synthetic project with
an uncalibrated source and saved `scan` stage. Select that project/source using
the [session variables above](#3-select-a-project), then run the Play Mode check
against a generated PCVR scene. It clicks **Prepare scan** and checks that the
backend saved `clean` with source `pcvr`.

```powershell
$stageLog = Join-Path $env:TEMP 'scan2cad-pcvr-stage-check.log'
$unityArgs = @('-batchmode', '-nographics', '-projectPath', ('"' + (Resolve-Path pcvr) + '"'),
  '-executeMethod', 'Scan2CAD.EditorTools.QuestStageSyncChecks.Run', '-logFile', ('"' + $stageLog + '"'))
$check = Start-Process -FilePath $env:SCAN2CAD_UNITY_EDITOR -ArgumentList $unityArgs -Wait -PassThru -WindowStyle Hidden
if ($check.ExitCode -ne 0 -or -not (Select-String -LiteralPath $stageLog -SimpleMatch 'PCVR HUD stage write verified' -Quiet)) {
    throw "PCVR stage check failed. See $stageLog"
}
```

The round-trip browser test opens the same synthetic project in Chromium and
Unity Play Mode. It changes the stage in Studio and checks that the Unity HUD
can send it back. Point the test at an isolated copy of the current PCVR project
with its generated scene and set the editor path as above.

```powershell
$env:SCAN2CAD_TEST_UNITY_PROJECT = 'D:/path/to/isolated/pcvr'
uv run --locked --no-sync pytest -q --no-testmon tests/test_pcvr_stage_sync_browser.py::test_desktop_and_unity_hud_round_trip
```

With the same environment, `tests/test_pcvr_project_handoff_browser.py` also
checks that Unity restores the CAD model and preview selected when Studio
launches the companion.

With the same isolated Unity project and editor environment variables, run
`uv run --locked pytest -q --no-testmon tests/test_pcvr_capture_bridge_unity.py`
to check recovery from malformed backend replies and verify that failed downloads
preserve an existing export. The check runs against a local test fixture.

The [PCVR CI workflow](../.github/workflows/pcvr-geometry.yml) runs synthetic Python
geometry, source contracts and the .NET helper harness. It does not build a Unity
player or exercise headset cameras. `verify_pcvr_backend.py` checks authenticated
project/catalog/source-preview reads; it does not test image capture or geometry
accuracy.

The [hardware acceptance protocol](../docs/QUEST_PCVR_ACCEPTANCE.md) covers the
Windows player, both languages, controller interactions, review pages, workflow
recovery, real passthrough/stereo, rotating-object registration and physical
measurements. Successful source tests or Unity compilation do not complete it.
