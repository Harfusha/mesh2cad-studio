# Scan2CAD Quest / PCVR real-time capture (experimental)

**Status:** Source implementation and protocol added on feature branch. **Not a device-tested release.** Unity project has no checked-in configured XR scene/build; Meta Horizon Link camera access and correct stereo extrinsics must be tested on Quest 3. The live stereo cloud is a visual suggestion and NEVER a validated CAD or metrology artifact.

## Goal

Use an existing 3D scan as an immutable reference; manually align a point-cloud overlay with the physical part in Meta Quest 3, capture left/right passthrough photos, receive instant Next Best View suggestions, and add reference photographs in bounded project revisions. Where OpenCV is separately installed and camera metadata are usable, an optional experimental stereo point preview updates while capturing.

A moving part must be tracked in an object-local coordinate frame. The real-time WebSocket implements optional dual-camera **AprilTag 36h11** tracking via OpenCV ArUco. Both cameras must agree on the observed marker pose, or the server rejects the frame. To scan a freely rotating part reliably, securely fix the printed marker to the SAME rotating body, calibrate its rigid offset to the part and enable the tracker. Automatic capture is enabled only when configured, otherwise remains manual (except explicitly enabled stationary mode). Multi-marker tracking, occlusions and physical calibration are still necessary for production. For automatic capture keep the part fixed and move your head, or supply an independently validated tracker before enabling the automatic capture toggle.

## Python backend additions

- `GET /api/v1/projects/{project_id}/quest/source-preview?asset_id=...`: returns the already validated, calibrated original scan preview as a flat `xyz_mm` array. Requires an existing physical scale calibration; does not alter geometry.
- `POST /api/v1/projects/{project_id}/quest/captures?expected_revision=N`: import a bounded ZIP with `manifest.json` plus JPEG/PNG camera frames. Same authenticated loopback server and revision CAS, source SHA validation, strict path/ZIP/content limits, no auto CAD.
- `GET /api/v1/projects/{project_id}/quest/captures/{workflow_id}`: review-only camera and source-asset provenance.
- `WS /api/v1/projects/{project_id}/quest/live`: bearer-protected, loopback-only **incremental** stereo capture, AprilTag pose tracking and immediate guidance. No CORS or LAN exception; PCVR Unity process connects to `127.0.0.1` directly.

Live WebSocket protocol (JSON text, not binary):

1. Client connects with header `Authorization: Bearer <SCAN2CAD_SESSION_TOKEN>`.
2. Client sends `{"type":"start","scan_asset_id":"asset-...","expected_revision":1,"motion_mode":"OBJECT_POSE_PER_FRAME","timestamp_source":"SENSOR"}`.
3. Server checks existing project/asset/revision and returns `{"type":"ready","revision":1,...}`.
4. Client sends a `pair` message containing two `frames` with left/right eye, distinct filename `frames/*.jpg`, SHA-256, `timestamp_us`, camera intrinsics `{fx,fy,cx,cy,width,height}`, row-major rigid `camera_to_stage` and `object_to_stage` matrices, and `image_base64`.
5. Server validates both timestamps (<= 40 ms separation), pixel dimensions, integrity, rigid transforms, and payload bounds, then returns `{"type":"feedback","next_view":...,"stereo_preview":...,"revision":...}`. `stereo_preview.xyz_mm` is a **flat array** in `UNITY_OBJECT_LOCAL_MM`, not B-Rep or a verified scan.
6. Every **6 accepted pairs** the server commits images to immutable reference-photo assets in a new `QUEST_CAPTURE` review-only workflow and increases project revision, returning `committed_workflow_id`. If the source scan has confirmed scale, a separate `quest/.../observed_points.ply` artifact may be emitted from sparse stereo triangulation. This artifact is deliberately not merged into the original scan/CAD. The workflow returns its hash-bound `provisional_observations` reference.
7. On `{"type":"finish"}`, remaining frames are persisted and `{"type":"finished","workflow_id":...,"revision":...}` is returned. On unexpected disconnect, only previously committed batches survive; pending frames are lost.

Capture limits: maximum 240 pairs per session, 4 MiB per message, 1 MiB per camera JPEG, 24 frames per imported batch, 96 MiB compressed/uncompressed ZIP cap. All backend events are **review only**.

## Unity PCVR project

- Open `pcvr/` as a separate Unity **6000.0.66f2** project. The package manifest uses `com.meta.xr.mrutilitykit:209.0.0`, required by the current Meta Horizon Link PCA support. After installing Meta XR SDK/OVRCameraRig prefab, run **Scan2CAD > Generate Quest PCVR Passthrough Scene** in the Unity Editor. It creates a spatial passthrough underlay, both RGB camera components, overlay, guidance marker, controller controls and a compact head-locked HUD. This generator has NOT been compiled/tested on a Quest.
- Configure **Windows PCVR** XR runtime, Meta Horizon Link, Developer Runtime Features and camera permission; install a working MRUK/Meta XR-compatible rig and passthrough layer using Meta's sample scene. This repository intentionally does **not** claim a ready-to-run scene or APK.
- Create two `PassthroughCameraAccess` instances (Left and Right). Set the same supported resolution. Assign those to `QuestCaptureBridge` and set an `alignedObject` transform representing the physical object's last manually confirmed pose.
- Add `QuestRealtimeStreamer`, `QuestSourceScanOverlay`, `QuestAlignmentControls`, `QuestSessionBootstrap` to scene objects, and wire serialized references. Put the existing scan mesh/point overlay under `alignedObject`. Assign point-render materials that support `MeshTopology.Points`; Unity's default lit material may not display points well.
- In the Windows environment from which Unity runs, set `SCAN2CAD_PCVR_PROJECT`, `SCAN2CAD_PCVR_ASSET`, `SCAN2CAD_PCVR_REVISION`, `SCAN2CAD_SESSION_TOKEN`. Keep bearer token OUT of Unity scene files, Git or screenshots. Start the normal Scan2CAD server with the **same** `SCAN2CAD_SESSION_TOKEN` and known port (default code expects 8765).
- Press **A** to capture one stereo keyframe, **B** to upload in offline mode; for realtime session use `QuestRealtimeStreamer.CaptureKeyframe()` and `FinishRealtime()` via UI/buttons. Set `enableAutomaticCaptureForStaticOrTrackedPart=true` only when object pose is valid for every frame.
- The overlay maps Scan2CAD's right-handed source coordinates to Unity via `(x,y,-z)`; a real-device fiducial/marker calibration must validate the source-to-stage transform before dimensional use.

**Key limitation:** AprilTag provides stereo-consistent pose ONLY while both cameras see the same physical marker and its object offset has been calibrated. It does not certify geometric accuracy. Other poses are treated as unverified. The system does not auto-merge candidate pixels or points into the original scan/CAD. The existing Source/CAD engine is intentionally untouched.

## Optional live stereo geometry preview

`scan2cad_recovery/quest_stereo_preview.py` attempts bounded grayscale stereo rectification and SGBM disparity through **optional OpenCV** (module `cv2`); if not installed, feedback returns `PREVIEW_UNAVAILABLE / OPENCV_NOT_INSTALLED`, while live photo capture and next-view guidance remain functional. The repository does not edit `uv.lock` or make an unaudited native dependency mandatory.

This preview assumes zero lens distortion because MRUK intrinsics do not carry a complete distortion calibration. It rejects invalid baselines, timestamps and depth ranges; output is explicitly uncalibrated/experimental and **must never** enter the original scan, CAD candidate, or metrology certificate. For a production system add verified camera distortion, correctly calibrated object fiducials, stereo confidence and cross-view consistency, genuine coverage/occlusion maps, and a separately reviewed fused-scan candidate.

## Verification

Run `uv run --locked pytest tests/test_quest_capture.py tests/test_quest_live.py --no-testmon -q` and the standard CI matrix. The GitHub PR does **not** substitute for device acceptance.

Hardware test matrix before production:
1. Quest 3 + Meta Horizon Link on Windows 11, permission access and both concurrent passthrough frames, including standalone PC build if supported.
2. Intrinsics/extrinsics/time synchronization against a rigid calibrated target at multiple distances; confirm left/right camera handedness and image orientation.
3. Handheld moving target and turntable target, with user-confirmed pose per keyframe. Prove the system refuses uncertain movement.
4. Real Ferret scan, 6–12 stereopairs, retained raw-photo SHA hashes, revision replay, source geometry byte-for-byte unchanged.
5. GPU/CPU load, 2–5 keyframe pairs per second depending on host and camera, bounded memory, disconnected websocket recovery and corrupt payload handling.
6. Independent physical measurements to prove any new geometry improves accuracy. Until then no `VERIFIED` or metrology claim.

## Next implementation work

- Device-test the implemented single AprilTag stereo tracker; add multiple markers, known-target calibration, robust occlusion handling and relocalization.
- Shared hardware timestamp model, checked camera distortion and stereo rectification calibration with known-world target.
- Replace sparse experimental feature triangulation with device-calibrated GPU dense stereo, robust background segmentation, frame-to-frame fusion and independent registration; source scan must remain immutable. Current observations are persisted only as a separate review-only PLY when original scale is confirmed.
- True geometric coverage/occlusion heatmap and Next Best View over verified visible/unknown surfaces instead of the current **camera-angle diversity heuristic**.
- Scene/prefab with supported Meta Link camera acquisition, in-headset UI, build validation and CI for the Unity project.
- Staged crash-safe pending-frame store and recovery rather than losing the final uncommitted batch on disconnect.

## 2026-11-21 implementation extension: scene generator, fiducials, observation artifact

- `pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs` generates a **passthrough overlay scene** from Meta's installed OVRCameraRig prefab, placing Scan2CAD's scan overlay and compact capture UI above the real-world view. The Unity-generated `.unity` scene is created **inside the user's editor**, not checked in as a compiled/tested asset.
- `QuestMarkerConfig.cs` computes a rigid `object_to_marker` offset from user-aligned digital marker and CAD object anchors. **Off by default** to prevent incorrect registration; print an AprilTag 36h11 with precisely measured 15–200 mm black-square side and align its virtual anchor BEFORE enabling.
- `scan2cad_recovery/quest_marker_tracking.py` uses OpenCV ArUco + reprojection checks in both cameras, rejecting markers with inconsistent pose, too-small corners, timing mismatch or obstructed views. On lost tracking, the frame is not saved and the UI reports TRACKING_REQUIRED. OpenCV contrib is an OPTIONAL host dependency and is not part of the project's locked dependencies.
- `scan2cad_recovery/quest_stereo_preview.py` uses optional OpenCV ORB bidirectional matching + calibrated-pose triangulation, reprojection/cheirality/angle gates and bounded 2mm voxel deduplication. No object segmentation or lens distortion model yet, hence results remain explicitly experimental.
- `scan2cad_recovery/quest_observations.py` saves an **independent, immutable, review-only** `observed_points.ply` beside each complete stereo batch if the original scan already has confirmed physical scale; never replaces original STL/PLY, never imports itself as a calibrated source and never triggers CAD export.
- `GET /api/v1/projects/{pid}/quest/source-preview` additionally returns `open_boundary_xyz_mm` to display observed open edges (not proven holes) in red.
- Added test modules: `tests/test_quest_geometry.py` (synthetic stereo and marker tracking) and `tests/test_quest_observations.py` (provenance, PLY encoding, original source integrity).

### Important setup details

1. Install Unity 6000.0.66f2+ and Meta Horizon Link v2.1+ with Developer Runtime Features and Passthrough over Link. Enable camera access in Link. Run Meta Project Setup Tool and address all warnings; start the normal Scan2CAD server on loopback.
2. Open `pcvr/` in Unity and generate the scene. In `OVRManager`, explicitly verify Enable Passthrough, Passthrough Support, and Enabled Passthrough Camera Access (these private serialized flags vary by SDK version). Start Play-in-Editor while wearing Quest 3 through Meta Link.
3. Populate process environment variables `SCAN2CAD_PCVR_PROJECT`, `SCAN2CAD_PCVR_ASSET`, `SCAN2CAD_PCVR_REVISION`, and `SCAN2CAD_SESSION_TOKEN`. Both backend and Unity process need the same token. Do not commit, log or screenshot the token.
4. Physically measure the target part to calibrate Scan2CAD scale. Align the digital source scan to the stationary part with controller sticks. X starts live, A takes a keyframe, Y finishes, menu button toggles the HUD.
5. For rotating-parts mode, print and affix a high-contrast AprilTag 36h11 to the moving fixture, adjust the **virtual marker anchor to the real tag**, and then enable `QuestMarkerConfig` in the inspector. The marker must remain visible in BOTH cameras during capture. The stage-to-object transformation must be physically verified using a reference target, not inferred from a visual overlay alone.
6. As pairs stream, the HUD shows points, suggested next views and open source boundaries. Persisted review-only PLY is available through the capture workflow, not directly imported into CAD. Inspect it for background contamination, registration and dimension error before downstream use.

**Acceptance remains hardware-blocked:** this GitHub-side implementation is NOT evidence that the app builds on the exact Meta SDK, that Meta Link permits both camera streams on the user's firmware, or that the cloud is a true surface reconstruction accurate enough for engineering CAD. PR must remain draft until Unity compiler, real camera calibration, headset acceptance and end-to-end real scan measurements pass.

## Native immersive workspace and model viewer (VR inspection extension)

The companion now provides a second, independent **inspection** experience alongside the physical-object capture loop. The existing desktop preview is NOT deleted, because it remains the proven fallback for platforms without Quest Link and for editing tasks not yet implemented natively in VR.

**Backend endpoints (bearer-authenticated; 127.0.0.1 only):**
- `GET /api/v1/projects/{pid}/quest/workspace/catalog` — project name/revision; source assets; which sources have measured scale; CAD candidate IDs; up to 24 recent workflow summaries; pending-question count. Avoid large/private worker payloads.
- `GET /api/v1/projects/{pid}/quest/workspace/models/source/{asset_id}?max_points=N` — the same bounded raw/registered source vertices, sampled existing faces and points used by the desktop viewer, flattened for Unity. An uncalibrated scan is displayed with `source_units`, **never represented as physical millimetres**.
- `GET /api/v1/projects/{pid}/quest/workspace/models/cad/{candidate_id}?max_points=N` — actual existing CAD surface triangle samples from the desktop preview engine. No implicit triangulation of holes, no silent B-Rep mutation. The final CAD model is not recomputed by the client.

**Unity components:**
- `QuestVrModelViewport.cs`: shaded surface mesh or unmodified source point cloud, view-centering and bounded model scale; one-hand translation, two-hand rotation/resize, joystick move/rotate and index-trigger zoom. Source and CAD surface normals use reversed winding when mapping the right-handed source to Unity left-handed rendering.
- `QuestVrWorkspace.cs`: source/CAD navigation, current workflow status, workflow creation/pause/resume/cancel (cancel requires two confirmations within 8 s), project revision refresh, and **separate** inspection/capture transform trees. Changing virtual scale during inspection NEVER changes the physical marker/object pose or source geometry.
- `QuestVrHudPointer.cs`: right controller world-space laser for the Unity `GraphicRaycaster` so full native cockpit buttons can be operated without desktop mouse input. The same right index trigger does not zoom the 3D preview while pointing at UI.
- Scene generator now instantiates independent inspection, 1:1 physical capture, stereo streamer, Unity HUD, and pointer. Right thumbstick click switches between inspection and capture; X/Y choose previous/next model in inspection and start/finish live capture in physical mode. Left thumbstick click resets the inspection view.
- `Full Studio (PC)` button launches `http://127.0.0.1:<configured-port>/studio/` only. The full established Scan2CAD web application remains available through **Meta Horizon Link Desktop** in the headset, rather than through an unsupported or unsafe embedded WebView.

**Important scope:** the native headset interface now covers project/model navigation, source/CAD inspection and selected workflow controls, **not** every advanced desktop operation (CAD parameter editing, source/file upload, sectioning, 2D annotation, report editing or arbitrarily complex interactive questions). This is an explicit parity gap. It must not be described as full native Scan2CAD feature equivalence. Advanced operations remain accessible through the actual desktop Studio, which the user may view through Link Desktop.

**Checks added:** `tests/test_quest_workspace.py` validates auth, catalog, source units, read-only behavior, bounded existing geometry, actual triangle indices and invalid data rejection. Unity scripts have passed a basic balanced-delimiters source check, **not** a Unity compiler, Oculus runtime or GPU rendering validation.

**Meta documentation, useful for device setup:**
- <https://developers.meta.com/vr/documentation/unity/unity-link/> — Windows PCVR OpenXR runtime, Link developer flags, camera access permission (v2.1+) and Play-in-Editor/standalone modes.
- <https://developers.meta.com/vr/documentation/unity/unity-passthrough-use-over-link/> — passthrough over Link is currently developer-only.
- <https://developers.meta.com/vr/reference/mruk/v209/class_meta_x_r_passthrough_camera_access/> — MRUK v209 camera access source API.

Do not promote PR #2 until Windows CI, Unity compile/scene generation, the Quest hardware-camera tests and physical model registration tests pass.
