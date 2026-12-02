# Quest PCVR capture and workspace protocol

This reference describes the current Windows Unity companion and local Python
backend. For installation, building and controller use, start with
[pcvr/README.md](../pcvr/README.md). For physical-device validation, use the
[acceptance protocol](QUEST_PCVR_ACCEPTANCE.md).

The repository includes the configured scene, native guided workspace, Windows
build wrapper and experimental stereo processing. The
[2026-11-30 compilation record](superpowers/evidence/pcvr-unity-compile-2026-11-30.json)
is evidence of Unity project import and C# compilation only. It is not evidence
of headset operation or calibrated geometry. Capture outputs remain review-only.

## Connection and data ownership

The Unity application runs on the same Windows PC as Scan2CAD and reaches the
backend through `http://127.0.0.1:<explicit-port>`. The processes share
`SCAN2CAD_SESSION_TOKEN`; HTTP requests and the WebSocket handshake use the
`Authorization: Bearer …` header. `SCAN2CAD_PCVR_SERVER` defaults to port 8765 in
the companion, whereas the general server defaults to an OS-assigned port.

Project/source preselection is optional. The native picker discovers local
projects. Inspection transforms are separate from physical capture transforms;
rotating or resizing a preview does not recalibrate the scan or update CAD units.
Original source geometry remains unchanged by capture and observation review.

## HTTP routes

All routes below use the normal backend authentication. `{pid}` is a project ID,
not a path. Read routes return bounded data; modifying routes retain their own
revision, consent and input checks.

| Method and route | Purpose |
| --- | --- |
| `GET /api/v1/quest/projects` | Up to 128 local projects; `truncated` indicates additional projects |
| `GET /api/v1/projects/{pid}/quest/source-preview?asset_id=…` | Calibrated source points and open-boundary hints for the 1:1 capture overlay |
| `GET /api/v1/projects/{pid}/quest/workspace/catalog` | Source/CAD/observation choices, revision and workflow summaries |
| `GET /api/v1/projects/{pid}/quest/workspace/models/source/{asset_id}` | Existing source geometry; an uncalibrated source is labelled `source_units` |
| `GET /api/v1/projects/{pid}/quest/workspace/models/cad/{candidate_id}` | Tessellated geometry of the existing CAD candidate |
| `GET /api/v1/projects/{pid}/quest/workspace/models/quest/{workflow_id}` | Separate, provenance-checked observation cloud |
| `POST /api/v1/projects/{pid}/quest/captures?expected_revision=N` | Import an `application/zip` capture bundle |
| `GET /api/v1/projects/{pid}/quest/captures/{workflow_id}` | Read capture metadata and source/photo provenance |
| `POST /api/v1/projects/{pid}/quest/captures/{workflow_id}/observations/accept` | Explicitly import a new uncalibrated source from a reviewed cloud |
| `POST /api/v1/projects/{pid}/quest/captures/{workflow_id}/supplement` | Prepare a supplemental review asset after confirmation and artifact hash and revision checks |
| `POST /api/v1/projects/{pid}/quest/workspace/models/{model_kind}/{model_id}/symmetry` | Propose or save symmetry axis hints for a source scan or CAD candidate without changing its geometry |
| `GET /api/v1/projects/{pid}/metrology/heatmap.ply?candidate_id=…` | Candidate-bound deviation preview. The response carries the STEP digest in `X-Candidate-SHA256` and the summary for the same sample in `X-Heatmap-Summary`. Distances are geometric estimates. |
| `POST /api/v1/projects/{pid}/quest/workspace/auto-snap` | Calculate a proposed rigid alignment; does not change source geometry |
| `GET` / `POST /api/v1/projects/{pid}/quest/workspace/calibration/optical` | Read/save the project's optical-calibration configuration |
| `GET` / `POST /api/v1/projects/{pid}/quest/workspace/calibration/environment` | Read/save environment-filter configuration |
| `POST /api/v1/projects/{pid}/quest/workspace/calibration/jig` | Solve a fixture alignment from three or four touch points and save a successful result |

Workspace model routes accept `max_points` from 100 to 500,000, default 50,000.
Their `scan2cad.vr.model.v1` response contains flattened `xyz_vertices`,
`triangle_indices` and `xyz_points`, explicit units/model identity, warnings and
`geometry_changed: false`. Source meshes retain existing triangles; point-only
scans do not gain invented faces. The Unity display has its own detail limits.

The native guided tools also call shared Studio routes for source calibration,
analysis/reconstruction, reviewed cleanup/parameter changes, workflow control and
export. They do not implement a separate CAD engine. The current UI exposes STEP
and STL export; the bridge also understands DXF and 3MF artifact requests. Do not
infer a visible button or artifact availability from a bridge method alone.

Route implementations: [quest_workspace_api.py](../scan2cad_recovery/quest_workspace_api.py),
[quest_capture_api.py](../scan2cad_recovery/quest_capture_api.py) and
[api.py](../scan2cad_recovery/api.py).

## Capture bundle contract

A ZIP contains `manifest.json` and its referenced `frames/*.jpg`, `.jpeg` or `.png`
files. The schema is `scan2cad.quest.capture.v1`, the stage frame is
`UNITY_WORLD_METERS`, and each frame includes:

- Eye (`left` or `right`), unique filename, SHA-256 and `timestamp_us`.
- Intrinsics `{fx, fy, cx, cy, width, height}` matching the decoded image.
- Rigid `camera_to_stage` and `object_to_stage` transforms. Both nested 4 × 4
  matrices and flat row-major arrays of 16 values are accepted; scale and
  reflection transforms are rejected.

The manifest also records `scan_asset_id`, `motion_mode` and `timestamp_source`
(`SENSOR` or `APPLICATION_WALL_CLOCK`). Validating those fields does not independently
verify the physical pose: imported provenance remains `APP_PROVIDED_UNVERIFIED`.

| Limit | Current implementation |
| --- | --- |
| Offline ZIP size | 96 MiB compressed and 96 MiB total declared uncompressed size |
| Manifest | 256 KiB |
| Offline batch | 2–24 image frames |
| Offline image | 10 MiB per image |
| Intrinsics resolution | 16–4096 pixels per dimension |
| Live pair message | 4 MiB text payload; exactly one image per eye |
| Live image | 1 MiB decoded image bytes per eye |
| Live session | At most 240 accepted stereo pairs |
| Live timing | No more than 40 ms between eyes; both accepted timestamps must advance |

These limits differ between offline ZIP ingestion and live capture. The
[manifest/import implementation](../scan2cad_recovery/quest_capture.py) and
[live handler](../scan2cad_recovery/quest_live.py) are authoritative.

## Live WebSocket lifecycle

Connect to `WS /api/v1/projects/{pid}/quest/live` with the bearer header. Messages
are JSON text. The initial message must arrive within 10 seconds; later reads
have a 60-second timeout.

1. Send `start` with `scan_asset_id`, `expected_revision`, `motion_mode` and
   `timestamp_source`. For example, a manually aligned keyframe session uses
   `motion_mode: "MANUAL_KEYFRAME"`; replace the ID and revision with actual
   project values. Moving-marker modes require valid `marker` settings.
2. The backend verifies the project revision and immutable source hash, then
   returns `ready` with the current revision and `LIVE_CAPTURE_READY`.
3. Send `pair` with two `frames`, each containing the bundle metadata plus
   `image_base64`. Image hashes, eye identity, dimensions, poses, timing and
   timestamp replay are checked before acceptance.
4. `feedback` reports status, pair count, project revision, tracking, advisory
   rig quality, next-view hints and optional stereo points. Live point coordinates
   are a flat array in `UNITY_OBJECT_LOCAL_MM`. Neither `geometry_verified` nor
   `certified` is implied by receiving points.
5. Every six accepted pairs, images are committed to a new `QUEST_CAPTURE`
   workflow and the revision advances. `committed_workflow_id` identifies it.
   When the source scale is confirmed and usable points exist, the workflow can
   contain a separate provisional PLY with hash-bound provenance.
6. Send `{"type":"finish"}` to flush the remaining accepted pairs. The server
   returns `finished`, revision and optional workflow ID, then closes normally.

On an unexpected disconnect, timeout or handler error, the finalizer **attempts**
to flush accepted pending pairs. It does not force through a revision conflict or
storage failure. Previously committed photo batches survive; in-memory frames
can still be lost on process/disk failure. There is no durable pending-frame
journal. Unity similarly retains offline images until an expected successful
upload response, but not across a process crash. Ambiguous upload outcomes need
project reconciliation before retry.

## Motion and tracking behavior

| Motion mode | Current behavior and limit |
| --- | --- |
| `STATIC` | Checks consistency of application-supplied object poses; it cannot prove that the physical part stayed still |
| `MANUAL_KEYFRAME` | Review-only keyframes using the supplied object transform |
| `OBJECT_POSE_PER_FRAME`, `FIDUCIAL_PUCK` | Require configured AprilTag tracking; a new tracked pose needs consistent observations from both eyes |
| `BARE_HAND_KEYFRAME` | Applies an experimental envelope filter and, where sufficient samples exist, rigid auto-snap against prior points; uncertain registration remains unverified |
| `CONTROLLER_ANCHOR` | Uses the controller/object alignment supplied by the client; this is not a measured rigid fixture calibration |

[quest_marker_tracking.py](../scan2cad_recovery/quest_marker_tracking.py) accepts a
single AprilTag 36h11 configuration or up to 16 marker configurations. Each has
an ID, measured 15–200 mm side and rigid `object_to_marker` offset. Multi-marker
tracking chooses a successful binocular candidate with the lowest reprojection
error; it does not fuse all marker estimates. The current Unity
`QuestMarkerConfig` serializes a single marker. The generated scene also includes
`QuestInHandCapture`; choose `FiducialPuck` there when enabling the marker. With
that component still in its default `Static` mode, the current streamer sends
`MANUAL_KEYFRAME`, so adding a marker alone produces
`QUEST_MARKER_MOTION_MODE_REQUIRED`.

**Marker-loss behavior needs particular care:** `hybrid_tracking` defaults to
`true` in the live backend. After at least one successful marker lock, losing the
marker can reuse the last object pose and report `HYBRID_FALLBACK_REVIEW` with
`PRIOR_POSE_ODOMETRY`; accepted review-only frames/points may continue. This path
holds a prior pose rather than measuring fresh odometry. Before a lock, or with
`hybrid_tracking: false`, unavailable tracking produces `TRACKING_REQUIRED` and
the pair is not accepted. The current Unity start message does not expose a
hybrid toggle. Unity hides the physical overlay whenever the response is not
`STEREO_MARKER_TRACKED_REVIEW`. Do not describe hidden overlay or the fallback
status as proof that untracked geometry was rejected or registered accurately.

The streamer's continuous timer is disabled by default, but configured marker
tracking can start it. `QuestInHandCapture` has a separate stillness-dwell trigger,
enabled by default. Dwell observes a Unity transform, not the physical object's
motion independently. Optional motion-blur checking is also a separate start
setting (`min_laplacian_variance` defaults to zero/off).

## Stereo geometry and observation review

The preview path is CPU OpenCV work moved off the WebSocket event loop:

1. [quest_stereo_preview.py](../scan2cad_recovery/quest_stereo_preview.py) finds
   sparse ORB matches and checks epipolar consistency, triangulation and
   reprojection against the supplied camera poses.
2. After a usable sparse result,
   [quest_dense_preview.py](../scan2cad_recovery/quest_dense_preview.py) attempts
   rectification and left/right-consistent SGBM depth. Both paths currently use
   zero lens distortion. Saving optical configuration through the workspace API
   does not establish that this live path applies a measured distortion model.
3. Sparse/dense samples are merged into a bounded live preview (up to 1,800
   points). [quest_fusion.py](../scan2cad_recovery/quest_fusion.py) retains a
   deterministic session-wide sample of at most 25,000 points in 2 mm voxels.
   It is not reset at the six-pair photo-batch boundary.
4. [quest_observations.py](../scan2cad_recovery/quest_observations.py) writes
   separate review-only `observed_points.ply` evidence for eligible captures.
   It does not reconstruct surfaces or infer unseen geometry.

A suspect camera rig prevents new stereo points, while its image evidence can
still be retained for review. Missing OpenCV returns an unavailable preview; a
marker-dependent session also needs the ArUco/AprilTag API checked by the PCVR
helper. The base locked environment and optional contrib override are described
in the [companion setup](../pcvr/README.md#1-prepare-the-backend).
No CPU/GPU dense-surface accuracy or throughput target is established by these
code paths.

Observation acceptance requires the expected revision, exact `artifact_sha256`,
`user_confirmed: true` and `risk_acknowledged: true`. The result is a new
**uncalibrated** source asset. The original scan, raw photos and existing CAD
candidates remain intact. Registration, scale and independent dimensional checks
must precede downstream acceptance. The native review is paged and bound to the
selected project/revision/capture; it has no timed double-click requirement.

## Verification and remaining limits

Use the commands in [the companion guide](../pcvr/README.md#verification-before-a-headset-release).
Synthetic geometry tests, source/scene contracts, the .NET helper harness, Unity
compilation, Windows player operation and physical metrology are separate levels
of evidence. Historical results belong to their recorded revision/environment.

The live preview still lacks independently validated distortion/registration,
trusted object/background segmentation, true surface reconstruction, verified
occlusion/coverage maps and a crash-safe pending-frame store. Camera-angle guidance,
open-boundary hints, envelope filtering and prior-pose fallback do not supply
those guarantees. Full desktop authoring is available through **Open on PC**;
the native scope is listed in the companion guide. The
[acceptance protocol](QUEST_PCVR_ACCEPTANCE.md) records the evidence required to
change any of these claims.
