# Scan2CAD Quest / PCVR real-time capture (experimental)

**Status:** Source implementation and protocol added on feature branch. **Not a device-tested release.** Unity project has no checked-in configured XR scene/build; Meta Horizon Link camera access and correct stereo extrinsics must be tested on Quest 3. The live stereo cloud is a visual suggestion and NEVER a validated CAD or metrology artifact.

## Goal

Use an existing 3D scan as an immutable reference; manually align a point-cloud overlay with the physical part in Meta Quest 3, capture left/right passthrough photos, receive instant Next Best View suggestions, and add reference photographs in bounded project revisions. Where OpenCV is separately installed and camera metadata are usable, an optional experimental stereo point preview updates while capturing.

A moving part must be tracked in an object-local coordinate frame. **Current MVP does not implement fiducial/AprilTag marker tracking.** If the part moves, manually re-align it and capture one explicit keyframe; automatic capture must stay disabled. For automatic capture keep the part fixed and move your head, or supply an independently validated tracker before enabling the automatic capture toggle.

## Python backend additions

- `GET /api/v1/projects/{project_id}/quest/source-preview?asset_id=...`: returns the already validated, calibrated original scan preview as a flat `xyz_mm` array. Requires an existing physical scale calibration; does not alter geometry.
- `POST /api/v1/projects/{project_id}/quest/captures?expected_revision=N`: import a bounded ZIP with `manifest.json` plus JPEG/PNG camera frames. Same authenticated loopback server and revision CAS, source SHA validation, strict path/ZIP/content limits, no auto CAD.
- `GET /api/v1/projects/{project_id}/quest/captures/{workflow_id}`: review-only camera and source-asset provenance.
- `WS /api/v1/projects/{project_id}/quest/live`: bearer-protected, loopback-only **incremental** stereo capture and immediate guidance. No CORS or LAN exception; PCVR Unity process connects to `127.0.0.1` directly.

Live WebSocket protocol (JSON text, not binary):

1. Client connects with header `Authorization: Bearer <SCAN2CAD_SESSION_TOKEN>`.
2. Client sends `{"type":"start","scan_asset_id":"asset-...","expected_revision":1,"motion_mode":"OBJECT_POSE_PER_FRAME","timestamp_source":"SENSOR"}`.
3. Server checks existing project/asset/revision and returns `{"type":"ready","revision":1,...}`.
4. Client sends a `pair` message containing two `frames` with left/right eye, distinct filename `frames/*.jpg`, SHA-256, `timestamp_us`, camera intrinsics `{fx,fy,cx,cy,width,height}`, row-major rigid `camera_to_stage` and `object_to_stage` matrices, and `image_base64`.
5. Server validates both timestamps (<= 40 ms separation), pixel dimensions, integrity, rigid transforms, and payload bounds, then returns `{"type":"feedback","next_view":...,"stereo_preview":...,"revision":...}`. `stereo_preview.xyz_mm` is a **flat array** in `UNITY_OBJECT_LOCAL_MM`, not B-Rep or a verified scan.
6. Every **6 pairs** the server commits images to immutable reference-photo assets in a new `QUEST_CAPTURE` review-only workflow and increases project revision, returning `committed_workflow_id`.
7. On `{"type":"finish"}`, remaining frames are persisted and `{"type":"finished","workflow_id":...,"revision":...}` is returned. On unexpected disconnect, only previously committed batches survive; pending frames are lost.

Capture limits: maximum 240 pairs per session, 4 MiB per message, 1 MiB per camera JPEG, 24 frames per imported batch, 96 MiB compressed/uncompressed ZIP cap. All backend events are **review only**.

## Unity PCVR project

- Open `pcvr/` as a separate Unity **6000.0.66f2** project. The package manifest uses `com.meta.xr.mrutilitykit:85.0.0`, matching the baseline from Meta's official Passthrough Camera API sample.
- Configure **Windows PCVR** XR runtime, Meta Horizon Link, Developer Runtime Features and camera permission; install a working MRUK/Meta XR-compatible rig and passthrough layer using Meta's sample scene. This repository intentionally does **not** claim a ready-to-run scene or APK.
- Create two `PassthroughCameraAccess` instances (Left and Right). Set the same supported resolution. Assign those to `QuestCaptureBridge` and set an `alignedObject` transform representing the physical object's last manually confirmed pose.
- Add `QuestRealtimeStreamer`, `QuestSourceScanOverlay`, `QuestAlignmentControls`, `QuestSessionBootstrap` to scene objects, and wire serialized references. Put the existing scan mesh/point overlay under `alignedObject`. Assign point-render materials that support `MeshTopology.Points`; Unity's default lit material may not display points well.
- In the Windows environment from which Unity runs, set `SCAN2CAD_PCVR_PROJECT`, `SCAN2CAD_PCVR_ASSET`, `SCAN2CAD_PCVR_REVISION`, `SCAN2CAD_SESSION_TOKEN`. Keep bearer token OUT of Unity scene files, Git or screenshots. Start the normal Scan2CAD server with the **same** `SCAN2CAD_SESSION_TOKEN` and known port (default code expects 8765).
- Press **A** to capture one stereo keyframe, **B** to upload in offline mode; for realtime session use `QuestRealtimeStreamer.CaptureKeyframe()` and `FinishRealtime()` via UI/buttons. Set `enableAutomaticCaptureForStaticOrTrackedPart=true` only when object pose is valid for every frame.
- The overlay maps Scan2CAD's right-handed source coordinates to Unity via `(x,y,-z)`; a real-device fiducial/marker calibration must validate the source-to-stage transform before dimensional use.

**Key limitation:** no service automatically estimates moving-object pose yet. The app records `APP_PROVIDED_UNVERIFIED` camera and object poses and does not automatically merge pixels into a final scan. The existing Source/CAD engine is intentionally untouched.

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

- Marker/AprilTag tracking on moving turntable and pose-confidence gate (including occlusion and relocalization).
- Shared hardware timestamp model, checked camera distortion and stereo rectification calibration with known-world target.
- GPU-capable real-time stereo/fusion and robust cross-view mesh registration; source scan remains immutable, derived mesh requires explicit confirmation.
- True geometric coverage/occlusion heatmap and Next Best View over verified visible/unknown surfaces instead of the current **camera-angle diversity heuristic**.
- Scene/prefab with supported Meta Link camera acquisition, in-headset UI, build validation and CI for the Unity project.
- Staged crash-safe pending-frame store and recovery rather than losing the final uncommitted batch on disconnect.
