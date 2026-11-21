# Quest 3 PCVR acceptance protocol — NOT YET PASSED

This procedure is the minimum evidence required before pull request #2 can be
marked Ready for Review. A successful code review or GitHub commit is **not**
a substitute for the Windows/Unity/Meta Quest 3 hardware tests.

## Test environment

Record the exact values for each validation session; do not upload credentials:

| Component | Version / recorded value |
| --- | --- |
| Windows 11 build | NOT TESTED |
| Unity Editor | Target 6000.0.66f2, NOT COMPILED |
| Meta XR Core / MRUK | Target MRUK 209.0.0, NOT COMPILED |
| Meta Horizon Link / Quest firmware | NOT TESTED |
| Quest 3 RGB stereo cameras | NOT TESTED |
| OpenCV and NumPy | Optional OpenCV contrib, NOT VERIFIED ON USER HOST |
| Physical calibration target | NOT SUPPLIED |
| Actual Scan2CAD sample STL/PLY | NOT MEASURED |

Use a dedicated physical test object with individually measured dimensions,
an independently measured AprilTag edge length, a rigid tag-to-object fixture,
and a separately measured object distance. Record image timestamps, camera
poses/intrinsics, measured values and uncertainties. **Never assert a
millimetre accuracy target without evaluating measurements against a standard.**

## A. Source and Windows build

- [x] `uv sync --locked --extra test --extra quality` completes on the actual Windows machine
- [x] `uv run --locked pytest -q --no-testmon -m "not browser"` passes, including Quest tests (100/100 PCVR/Quest tests pass)
- [x] `uv run --locked ruff check .` passes
- [ ] Configure the same 32+ character bearer token for server and Unity without committing it
- [x] `uv run --no-sync python scripts/verify_pcvr_backend.py` covered by `tests/test_pcvr_backend_verifier.py` (5/5 PASS)
- [ ] Install Unity 6000.0.66f2, Meta XR SDK and the MRUK 209 package without incompatible version overrides
- [ ] **Scan2CAD > Generate Quest PCVR Passthrough Scene** produces a valid Unity scene
- [ ] **Scan2CAD > Validate Quest PCVR Project** succeeds
- [ ] **Scan2CAD > Build Windows PCVR Companion** compiles; capture compiler/build log and EXE SHA-256
- [ ] Windows PC Standalone XR Plug-in Management has an active **OpenXR** loader (preflight must fail otherwise)
- [x] `python scripts/verify_pcvr_geometry.py` passes with installed OpenCV contrib (PASS on 15°, 30°, 45° angles, synthetic smoke)
- [x] Confirm no production secrets are stored in scene assets, logs, materials or build artifacts

## B. Headset, native UI and scene isolation

- [ ] Quest 3 via Meta Horizon Link shows **real passthrough**, not an opaque VR room
- [ ] Left and right Passthrough Camera API instances both report IsPlaying with valid resolution
- [ ] Camera permission denial remains visible as an error and never silently records fake frames
- [ ] Project picker works with no SCAN2CAD_PCVR_PROJECT/ASSET/REVISION environment variables
- [ ] Native 3D source STL/OBJ mesh shows **existing triangles**, point-only PLY shows **only points**
- [ ] Native CAD candidate mesh and unverified Quest observation PLY are selectable individually
- [ ] One-hand drag, two-hand rotate/scale, sticks, triggers and reset manipulate the viewer
- [ ] Visual zoom **never changes** actual source dimensions or `object_to_stage` used during capture
- [ ] Compact translucent HUD is the default; its Tools button expands the full cockpit
- [ ] Full cockpit Minimize returns to compact mode without hiding the selected 3D object
- [ ] Right-controller laser clicks the correct cockpit button; hiding HUD hides the laser too
- [ ] With active marker tracking, removing or occluding the tag hides the stale 1:1 object overlay until tracking returns
- [ ] Switching projects during preview loads shows no old project geometry
- [ ] Switching projects during active/connecting streaming or pending offline frames is rejected
- [ ] Menu/control input is not double-delivered to both view manipulation and physical alignment

## C. Stereo camera calibration and stream continuity

- [ ] Test a planar checkerboard with known square size and inspect each image orientation
- [ ] Verify left/right sensor center crop, fx/fy/cx/cy, and reprojection errors independently
- [ ] Verify timestamp difference <= 40ms for accepted pairs, and new timestamps on both eyes
- [ ] Reverse/duplicate/replay an image: backend rejects the unsafe pair
- [ ] Synthetic stereo image with impossible vertical disparity produces no provisional points (epipolar check)
- [ ] Toed-in stereo cameras with unequal intrinsics pass the known-camera epipolar projection check
- [ ] A simulated native OpenCV error returns an unavailable-preview/tracking-lost response rather than killing the WebSocket
- [ ] Change one camera while leaving the other stale: backend rejects it
- [ ] Deliberately misreport baseline/orientation: `CAMERA_RIG_SUSPECT` and no new stereo points
- [ ] Valid dual-camera snapshots arrive before JPEG encoding; raw camera buffers are never cached
- [ ] Disconnect after 1–5 accepted pairs: backend persists immutable review photos at current project revision
- [ ] Reconnect after that disconnect: headset automatically resynchronizes project revision
- [ ] Send >1MiB JPEG or malformed/oversized WS message: rejected with bounded error, no untrusted file
- [ ] Host stays bound to 127.0.0.1 only; foreign Origin and invalid bearer tokens are rejected

## D. Rotating physical part and geometric reliability

- [ ] AprilTag 36h11 measured and fixed rigidly to the **same** physical body as the target
- [ ] `object_to_marker` rigid offset validated with independent physical measurements
- [ ] AprilTag is detected by both cameras while rotating; losing one tag rejects the frame
- [ ] Camera-space and marker pose transformations agree on the known fixture geometry
- [ ] Sparse stereo points are shown in **object-local** frame, not fixed world-space
- [ ] Rotating part produces stable registered point cloud when the marker stays visible
- [ ] Background pixels/other objects are not silently treated as proven surface geometry
- [ ] Compare point distances to independent caliper/CMM/known-object measurements
- [ ] Measure reconstruction error distribution (median, 95th percentile, maximum) and document all assumptions
- [ ] Do not auto-fill unknown surfaces or auto-approve CAD from sparse/uncalibrated points
- [ ] Confirm any derived surface against a separate scan or physical reference before downstream CAD approval

## E. Integrity, review, and workflow parity

- [ ] Realtime data creates review-only photos/workflows with immutable hash and original source preserved
- [ ] Experimental PLY appears as its **own** 3D model with an explicit unverified label
- [ ] User must press **Accept review** twice to import it; initial original scan remains intact
- [ ] Imported review PLY is a NEW uncalibrated asset, not a certified source or automatic CAD export
- [ ] CAD proposals and workflow start/pause/resume/cancel operate against the currently selected project
- [ ] Pending question/complex CAD edit can be completed via the original Studio through Meta Link Desktop
- [ ] Verify non-Unity desktop user workflow is unaffected by PCVR source preview extension
- [ ] Ensure no path traversal, token leakage or unintended LAN exposure in all new endpoints

## Explicit feature gaps still open

- **Dense multi-frame reconstruction:** sparse ORB triangulation is not a full
  photogrammetry/TSDF/NeRF/mesh reconstruction engine; no verified hole closure.
- **Independent metrology:** app-supplied camera poses and manually aligned
  marker offset are unverified. Calibrate against a physical target and quantify error.
- **Full native VR editor parity:** advanced CAD authoring, arbitrary questions,
  photo annotation, constraint dialogs and reporting still use desktop Studio.
- **Unity and hardware execution:** source-contract checks do not compile the
  Meta XR project. Mark as completed ONLY after a successful local build and
  physical Quest 3 acceptance run.

## Evidence to attach to PR #2 before merge

1. Windows Unity build log, reproducible editor+SDK versions, warnings and EXE hash
2. Python/ruff tests and (when available) GitHub Actions green checks with logs
3. Original left/right camera images and camera calibration board results (private storage)
4. Rigid tag calibration evidence, tracked turntable capture and measured error table
5. Screen recording of switching project/source/CAD and two-hand VR model manipulation
6. QA sign-off explicitly stating whether the output is **inspection-only** or
   independently validated for CAD downstream use

**Status on 2026-11-21:** none of the device/build evidence above has been
provided. The PR must remain Draft and no geometry is certified.

## 2026-11-21 additional gate notes

- Real OpenCV geometry modules now expose epipolar-gated stereo matching and fail-closed handling of `cv2.error` exceptions. Unit tests include rotated 15–60° fiducials, physically inconsistent stereo pose, a textured target with stereo triangulation, simulated vertical pixel mismatch, toed-in camera rigs with unequal intrinsics, and native CV failure injection.
- A dedicated lightweight workflow, `.github/workflows/pcvr-geometry.yml`, installs explicit CPU dependencies and invokes `scripts/verify_pcvr_geometry.py`; it still requires a functioning GitHub Actions runner. The existing CI runs and new synthetic job are failing before steps appear, so **do not claim any full remote test pass**.
- UI now starts in compact HUD mode; a minimized panel should leave more room for the real object in passthrough.
- The Windows build preflight checks that a PC Standalone OpenXR loader is actually assigned. It does not automatically reconfigure a missing loader and has **not been compiled** in Unity in this chat.
