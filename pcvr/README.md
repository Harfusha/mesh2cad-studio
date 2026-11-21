# Scan2CAD Quest 3 PCVR companion — guided real-time capture

This folder contains an **experimental Unity 6 Windows PCVR companion** for Quest 3 connected through **Meta Horizon Link**. It reuses the local Scan2CAD Python backend, never opens a LAN endpoint, and shows the real environment via passthrough rather than a virtual room.

The engineering code is present, but **a tested Windows executable is not supplied**. An actual Quest 3, a compatible Meta Horizon Link runtime, Unity 6 with Meta XR SDK and physical calibration samples are needed before this PR can be accepted.

## What is implemented

- **Passthrough workspace:** generate an OVRCameraRig-based Unity scene with colored original-scan point overlay (cyan), potential open-boundary warnings (red), a guidance target and a small world-space status HUD. This is a mixed-reality passthrough UNDERLAY, not an opaque VR room.
- **Stereo capture:** left and right RGB camera access, source timestamps, per-camera pose/intrinsics and bounded JPEG encoding.
- **Live connection:** authenticated WebSocket with per-pair guidance, optional OpenCV sparse stereo preview (unverified points), incremental immutable image storage and individual capture workflow IDs.
- **Rotating parts:** optional AprilTag 36h11 marker tracking using both cameras. Both must see the tag and agree on pose; otherwise that pair is rejected and the user sees a tracking warning.
- **Review:** source geometry never changes automatically. With a calibrated source, separate `QUEST_REVIEW_ONLY_OBSERVATIONS` PLY files preserve provisional points. Explicit hash-bound user confirmation can import that PLY as a **new, uncalibrated** source asset, never replacing the original scan or triggering CAD.

## Reproduce locally

### 1. Start the Scan2CAD server

Use **the same** 32+ character secret in both processes, and pin an explicit port so Unity does not guess (normal Scan2CAD otherwise chooses an OS-assigned ephemeral port).

PowerShell example:

```powershell
$env:SCAN2CAD_SESSION_TOKEN = '<32+-character-secret-from-a-safe-secret-manager>'
uv run --locked scan2cad-recovery --port 8765 --data-dir "$PWD\workspace"
```

Import an original 3D scan through the normal Scan2CAD Studio, calibrate its physical scale, and note its `project-...` ID, `asset-...` ID, and project `revision`.

### 2. Configure Unity

Install Unity editor **6000.0.66f2** and Meta XR SDK / Meta Horizon Link (Passthrough Camera API over Link, developer runtime features and camera permission enabled). Open `pcvr/` as a Unity project. The Unity Package manifest targets `com.meta.xr.mrutilitykit` **209.0.0**.

In Unity, use **Scan2CAD > Generate Quest PCVR Passthrough Scene**. The editor tool looks up your locally installed Meta **OVRCameraRig** prefab and creates a scene under `Assets/Scenes/Scan2CADQuestPCVR.unity` with the stereo cameras, passthrough, source overlay, controller control script, HUD and guidance.

Configure the XR/OpenXR loader and camera permissions with the Meta Project Setup tool, then use Play-in-Editor with Quest 3 connected through Horizon Link. The scene generator assumes a compatible Meta XR prefab and API version; the scene **has not yet passed a Unity compile or runtime test**.

Set these in the environment of the process starting the Unity Editor (the same backend secret, plus project IDs):

```powershell
$env:SCAN2CAD_SESSION_TOKEN = '<same-backend-secret>'
$env:SCAN2CAD_PCVR_SERVER   = 'http://127.0.0.1:8765'
$env:SCAN2CAD_PCVR_PROJECT  = 'project-<24-hex-chars>'
$env:SCAN2CAD_PCVR_ASSET    = 'asset-<24-hex-chars>'
$env:SCAN2CAD_PCVR_REVISION = '2'
# Start Unity Hub / Unity Editor from this environment.
```

The revision value is only an example. Use the real current project revision; the server rejects stale revisions.

### 3. Scan through passthrough

1. Align the digital scan overlay with the *stationary* physical object using thumbsticks. This visual alignment is **not independent geometric calibration**.
2. **X** starts a live capture connection, **A** captures an individual synchronized stereo keyframe, **Y** finishes and saves any remaining batch; **Menu** shows/hides the HUD. In Unity Editor, the generated HUD also has buttons.
3. Automatic sampling defaults off, to prevent accidental recording of a moving untracked object.
4. For rotating parts, securely mount an accurately sized AprilTag 36h11 to the same moving fixture, position the virtual marker anchor to reflect its physical offset from the part, and explicitly enable **QuestMarkerConfig**. With successful two-camera tracking, the server adjusts the part's pose each frame and the Unity client can sample continuously.
5. Check the live status, sparse green experimental points and yellow next-view marker. **Red open edges are only candidates for incomplete scan boundaries, not confirmed missing geometry.**
6. View workflow images and optional review-only PLY from the desktop project's API. Import the PLY as a new uncalibrated scan only with an explicit risk acknowledgement via `POST .../quest/captures/{workflow_id}/observations/accept`. Use normal multiscan registration and separate geometric validation before CAD export.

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
uv run --locked pytest -q --no-testmon tests/test_quest_capture.py tests/test_quest_live.py tests/test_quest_geometry.py tests/test_quest_observations.py
```

OpenCV contrib (`cv2.aruco`) is an **optional** host dependency not yet integrated into the Windows `uv.lock`; without it the server reports unavailable tracking/point preview rather than silently claiming reconstruction. The project CI and Unity compilation must pass before this draft PR is merged.

Full wire protocol, verification limits, geometry provenance and remaining real-device acceptance: [docs/QUEST_PCVR_REALTIME.md](../docs/QUEST_PCVR_REALTIME.md).
