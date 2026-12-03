# Quest 3 PCVR acceptance protocol

Use this protocol when validating a **specific Windows player and source
revision** on Quest 3. It separates recorded software checks from the physical
camera, interaction and measurement evidence still required. Documentation or
source changes can be reviewed without claiming that headset acceptance passed.

Setup and build commands are maintained in [the companion guide](../pcvr/README.md).
Protocol details and current tracking limitations are in
[QUEST_PCVR_REALTIME.md](QUEST_PCVR_REALTIME.md).

## Recorded evidence and current boundary

| Evidence | What it establishes | What it does not establish |
| --- | --- | --- |
| [Guided workflow checks, 2026-11-29](evidence/finished-workflows-2026-11-29/README.md) | The recorded Python source/workspace tests and production C# helper assertions passed in that session | Unity component compilation, player rendering, controller comfort or Quest camera operation |
| [Unity compilation, 2026-11-30](superpowers/evidence/pcvr-unity-compile-2026-11-30.json) | Project import and C# compilation completed with Unity 6000.5.4f1 and zero compile errors | Play Mode, XR simulation, IL2CPP/player execution, headset or camera calibration |
| [Windows PCVR build, 2026-12-03](SCAN2CAD_MASTER_STATUS.md) | The wrapper published the Windows AMD64 player from `6f6879d`. Both Unity phases exited 0, and the archived and canonical manifests match the build logs, executable SHA-256, runtime version metadata, and data file count. | Player launch, live backend for this build, headset, camera calibration or physical measurement |
| [PCVR CI definition](../.github/workflows/pcvr-geometry.yml) | Defines synthetic Python stereo/source checks and the .NET helper harness | A workflow definition is not a passing run and does not build/run Unity |

The 2026-11-30 record points to a local Windows compile log; the JSON summary is
committed, not that full log. Earlier checklist claims that Unity had never been
compiled are superseded by this record. Earlier dated test counts are historical,
not a current full-suite result. No physical Quest/calibration acceptance evidence
is established by these records.

The unchecked items below are a **new-run checklist**, not a statement that all
software features are absent. Attach evidence before marking an item complete;
do not carry a pass forward to a changed build without assessing its relevance.

## Record the test environment

| Field | Value to record for the run |
| --- | --- |
| Source | Commit SHA, local changes, test date |
| Host | Windows build, CPU/GPU, GPU driver, memory |
| Unity | Actual editor version; current project pin is **6000.5.4f1** |
| Packages | Resolved Meta XR Core/MRUK, OpenXR and XR Management versions from the package lock |
| Player | Complete distribution path, executable SHA-256, build manifest and logs |
| Link/device | Meta Horizon Link version, runtime settings, Quest firmware and connection method |
| Python | Locked environment, actual OpenCV/NumPy versions and any optional contrib override |
| Physical reference | Object ID, scan hashes, measured dimensions/uncertainties, calibration target and rigid fixture |

Use a dedicated object with independently measured dimensions and camera/fixture
references. For marker capture, record the measured AprilTag side and rigid
tag-to-object offset. Keep bearer tokens out of logs, scene assets and screenshots.

## A. Source, build and backend

- [ ] Install the locked test/quality environment and, when needed, the optional
  OpenCV contrib package using the documented helper. Record the actual commands.
- [ ] Run the applicable Python Quest/workspace/source-contract tests with
  `--no-testmon`, and the .NET guidance harness. Record failures and skips.
- [ ] Run `scripts/verify_pcvr_geometry.py` with OpenCV installed; label the result
  as synthetic geometry.
- [ ] Build with `scripts/build_pcvr_windows.ps1` using the pinned editor and
  package lock. Keep scene/build logs, executable hash and distribution manifest.
- [ ] Confirm the generated scene has both camera components and the required
  subsystems. Build configures Standalone OpenXR; standalone validation must
  detect a missing loader or scene dependency.
- [ ] Launch `dist/pcvr/Scan2CAD_VR.exe` with its complete data distribution, the
  explicit backend URL and the same session secret as the server.
- [ ] Run the read-only `scripts/verify_pcvr_backend.py` against that live backend.
  Passing its unit tests alone does not count as this live check.
- [ ] Confirm loopback binding, rejected invalid credentials and no token values
  in the captured evidence.

## B. Headset, language and controller workflow

- [ ] Quest 3 through Meta Horizon Link displays real passthrough, and both camera
  instances report valid frames. Permission denial and empty/black frames show
  an actionable message.
- [ ] Project selection works without project/source/revision environment
  variables. Existing source, CAD and unverified observation models can be
  selected separately; point-only sources remain points and meshes show existing
  triangles.
- [ ] Test **Add scans → Prepare → Build model → Review & export** with a real
  project. Confirm stage prerequisites, explicit source units, distinct analysis
  and reconstruction consent, candidate review and STEP/STL output paths.
- [ ] English is the first-run language. Switch to Czech and back during pending
  units, a proposal and an operation; selection and pending work remain intact.
  Review long project/model names, proposal pages and diagnostics for clipping.
- [ ] One/two-grip manipulation, sticks, zoom and reset affect only inspection.
  Physical scale and `object_to_stage` remain unchanged.
- [ ] Right-controller UI activates on trigger release over the same button.
  Moving away while held, losing focus or disabling the button cancels the click.
  UI input cannot also paint, measure, edit or trigger history actions.
- [ ] Compact/full panels and wrist palette are readable and comfortable. Menu
  hides/restores the main panel; wrist actions still open the complete review.
- [ ] Active tools show their state and stop action. Model/project changes cannot
  apply brush history to another source; CAD version Undo/Redo retains the
  appropriate candidate history.
- [ ] Test quiet refresh during manipulation, measurement and proposal review;
  late responses cannot restore an old project/model. Failed previews expose
  Retry, and inspection/export wait for matching geometry.
- [ ] Verify selected-job pause/resume and explicit **Stop job now** confirmation.
  Use **Open on PC** through Link Desktop for import, arbitrary questions and
  advanced desktop tools that lack native controls.

## C. Stereo timing, capture and recovery

- [ ] Verify both camera image orientations, center crop and fx/fy/cx/cy against
  an independently measured calibration target at multiple distances.
- [ ] Confirm both image buffers are snapshotted before encoding, accepted pairs
  are within 40 ms, and each eye's accepted timestamp advances.
- [ ] Replay, stale-eye, wrong-hash, malformed, oversized and impossible-pose
  inputs are rejected or explicitly excluded from geometry as the protocol
  specifies. Native OpenCV failure must not be mistaken for valid points.
- [ ] Test offline A/B capture and live X/A/Y capture. Pending frames or active
  sessions prevent changing project/source underneath the operation.
- [ ] Inspect both automatic mechanisms: the streamer's timer and the in-hand
  stillness-dwell trigger. A still virtual transform must not be presented as
  proof of physical-object tracking.
- [ ] Verify six-pair incremental commits and terminal flush. Disconnect with
  1–5 accepted pending pairs and inspect the resulting revision/workflow.
- [ ] Exercise revision conflict, transport ambiguity and storage failure.
  Reconcile accepted server uploads before retrying; do not claim crash-safe
  recovery for the current in-memory queues.
- [ ] Verify source hashes remain unchanged and captured image hashes/review
  workflows retain the expected project and source identity.

## D. Tracking, geometry and measurements

- [ ] Verify rigid marker-to-object calibration and a new binocular marker pose
  against the physical fixture while rotating the part.
- [ ] Test initial marker loss, loss after a successful lock and reacquisition.
  The overlay must not present an old pose as a new tracked result.
- [ ] Record the current default `hybrid_tracking: true` behavior: after a lock,
  the backend can continue review-only capture using its prior-pose fallback.
  Test an explicit `hybrid_tracking: false` protocol client separately if strict
  rejection is required. Do not mark "all tracking loss rejects frames" as passed
  for the default Unity client, which does not expose this switch.
- [ ] Test single-marker and any separately configured multi-marker behavior.
  Record binocular visibility, reprojection error and alignment uncertainty.
- [ ] For bare-hand/controller modes, measure actual registration and background
  contamination. Envelope filtering, auto-snap convergence and dwell cues do not
  establish trusted segmentation or physical tracking.
- [ ] Verify sparse/dense points use the intended object-local millimetre frame,
  cumulative fusion persists across photo batches and the point budget remains
  bounded. Check the effect of the current zero-distortion stereo assumption.
- [ ] Compare observations against independent caliper/CMM/reference-scan data.
  Report the sample distribution, median, P95, maximum error and uncertainty.
  Camera-angle hints and red boundary points are not verified coverage metrics.
- [ ] Distinguish fixture/controller estimates, distance heatmaps and editable CAD
  candidates from independently calibrated geometry. No unknown surface may be
  declared measured merely because it is visible in the preview.

## E. Review, import and export integrity

- [ ] Captured points stay a separate **unverified** model. Read all proposal
  pages in both languages and confirm project/revision/capture identity.
- [ ] Import requires explicit review and risk acknowledgement and creates a new
  **uncalibrated** source. A context/revision change invalidates pending consent;
  the original source and photos remain intact.
- [ ] Cleanup and supported parameter changes show before/after proposals and
  create reviewed derived results; discard does not mutate the source.
- [ ] STEP/STL exports use the selected candidate and verify the response hash.
  Failed exports do not leave a successful-looking downloaded model.
- [ ] Desktop questions, authoring, backups and reports remain usable through the
  same local project. Completing a VR operation does not bypass shared backend
  model/revision/geometry checks.

## Evidence and sign-off

Keep the build manifest/logs, test outputs, relevant camera calibration data,
source/photo hashes, error table and a headset recording of the exercised flows.
Record each failed, skipped or unavailable step with its reason. State the scope
of any sign-off explicitly: source checks, Windows player operation, inspection
workflow, capture workflow or independently measured downstream geometry.

A successful compiler run or synthetic test does not establish camera access,
physical accuracy, trusted background segmentation, surface reconstruction or
full native desktop feature parity. Update the current guides only when new
recorded evidence changes those capabilities or limits; keep prior results dated.
