# Scan2CAD Studio — MCP capability reference

This reference describes the tools registered in [`scan2cad_recovery/mcp_server.py`](../scan2cad_recovery/mcp_server.py) at `9dcfd89e9aaa433d65576adea5b6d0635c099592` (source review: 2026-12-01). It is a source inventory, not a record of a currently connected MCP session or a claim that every workflow has passed hardware acceptance.

Use MCP `tools/list` for the exact schemas of the process your client actually started. Call `scan2cad_server_status` to compare its build/source identity and release manifest with the checkout you expect. Its capability flags primarily report whether the relevant functions exist; they are not an end-to-end runtime test. The Studio API's `/api/v1/mcp/status` similarly reports server tools and explicitly returns `client_connection: NOT_CHECKED`.

## Start and connect

Install the locked source environment as described in the [integration guide](INTEGRATION_GUIDE.md). The usual client transport is stdio:

```powershell
# Run from the repository. These are example local paths.
$env:SCAN2CAD_ALLOWED_FILE_ROOTS = "C:\scans;C:\exports"
uv run --locked python -m scan2cad_recovery.mcp_server --transport stdio --data-dir "C:\Scan2CAD-workspace"
```

Configure the MCP client to launch that command with the same environment. Studio and MCP must resolve to the **same data directory** to share projects; using the same repository alone is insufficient. Prefer an absolute `--data-dir` when the client can choose a different working directory. The default is resolved by [`data_paths.py`](../scan2cad_recovery/data_paths.py), including `SCAN2CAD_DATA_DIR`.

Scan import and direct file reconstruction use approved local roots: the workspace plus `SCAN2CAD_ALLOWED_FILE_ROOTS`. Separate roots with the platform path separator (`;` on Windows, `:` on Unix). The files must be accessible to the MCP process. A remote chat attachment or a path on another machine is not automatically available there.

The CLI also accepts `--transport sse`. That starts FastMCP's transport, not the Studio HTTP API; it does not inherit Studio's bearer/cookie handshake. The stdio setup above is the documented local integration path.

## Main scan-to-CAD workflow

1. **Establish context.** Read `scan2cad_server_status`; use `project_list` and `project_get_context` when IDs are unknown. Keep the returned project, asset and revision together.
2. **Request a first draft.** `scan_to_cad` imports a new local scan or continues an existing project. An explicit user request to make that first draft is sufficient; `confirm_reconstruction` defaults to `true`. Missing physical scale or other blocking evidence produces a question instead of an invented answer. If SMART mesh preparation is refused, `REVIEW_REQUIRED` includes the code, the specific `validation_reason`, and the question. It has no candidate ID or output artifacts. A resumed workflow records `FAILED_TERMINAL` and the reason, then directs the caller to create a new workflow. Concurrent attempts to resume the same workflow return retryable `WORKFLOW_BUSY` without changing the active attempt; a later attempt can reclaim a claim left by a process exit.

Pausing or cancelling a resumed `scan_to_cad` workflow through REST or MCP invalidates its active attempt. The current computation reaches its return boundary, but cannot publish its candidate. After resume, start a new attempt once the previous one releases its lock. Generic REST pause, resume and cancel return `WORKFLOW_LIFECYCLE_UNSUPPORTED` for adaptive workflows; use the dedicated adaptive resume route to execute adaptive continuation.
3. **Resolve the returned question.** Use `question_get_pending` / `question_resolve`, preserve the returned `question_id` and `workflow_id`, and resume the same project with the latest revision. Topology questions carry typed answers; follow the returned schema and `next_action` rather than starting a second project. An intentional open boundary remains an open surface.
4. **Review the actual candidate.** Read its representation, uncertainty and validation. A STEP file may be a solid B-Rep, an open surface or a tessellated AP242 representation; the extension alone does not establish parametric editability.
5. **Validate and retrieve the exact artifact.** Use `cad_validate(project_id, candidate_id)` and `cad_get_artifact(project_id, artifact_id)`. The latter returns a verified local path and SHA-256, not a hosted download. Candidate approval is separate: `cad_confirm` requires the current candidate SHA-256 and project revision after explicit user approval.

A geometry-valid candidate is not a metrology certificate or approval for manufacture. An artifact that can be inspected/exported is not necessarily eligible for `cad_confirm` or for every specialist export.

## Registered tool inventory

All tool names below are current registrations. A registration can intentionally refuse an operation; the raw-script row is the clearest example. Consult the live schema for required fields and defaults instead of copying signatures from an old session.

| Area | Registered tools | Behavior and limits |
|---|---|---|
| Runtime identity | `scan2cad_server_status` | Build/source identity, release manifest and coarse capability flags. |
| Project context | `project_list`, `project_get_context`, `project_get_events` | Stored project state and bounded event pages; events are not a live MCP stream. |
| Import and assessment | `scan_import`, `project_add_scan`, `scan_assess`, `scan_boundary_preview` | Import PLY/OBJ/STL, inspect scan metadata and bounded open-edge previews. Previews do not represent all unseen surfaces. |
| Scale and questions | `scan_set_scale`, `scan_share_scale`, `question_get_pending`, `question_resolve` | Explicit physical scale, confirmed scale sharing and persisted clarification. Photos and approximate dimensions do not establish scale. |
| First draft / direct reconstruction | `scan_to_cad`, `reconstruct_arbitrary_object`, `smart_gpu_reconstruct_scan` | Prefer the project-bound first-draft workflow. Direct file tools take approved input/output paths and require a valid scale. SMART serializes writers to the same output directory across MCP processes; a competing call returns `status=ERROR`, `error=OUTPUT_BUSY`. A `.scan2cad-workflow-locks` directory remains in that output directory. |
| Frames | `frame_propose_alignment`, `frame_register`, `frame_get` | Advisory alignment followed by explicit registration. A confirmed per-asset frame is immutable; follow the returned reimport requirement for a different registration. |
| Multiple scans | `multiscan_propose`, `multiscan_status`, `multiscan_preview`, `multiscan_adjust`, `multiscan_confirm` | Rigid alignment with preview, uncertainty and explicit confirmation. A merge creates an observed-points source, not a CAD model or inferred hidden surface. |
| Reference photos | `project_add_reference_photo`, `project_list_reference_photos`, `project_read_reference_photo`, `project_inspect_reference_photo_markings` | Validated project photos and explicit local vision requests. Reading a photo may return image content; vision results remain proposals. |
| Photo annotations and pose | `project_annotate_reference_photo`, `project_list_photo_annotations`, `project_estimate_photo_camera_pose`, `project_get_confirmed_photo_camera_pose`, `project_confirm_photo_camera_pose`, `project_photo_region_projection` | Annotate, estimate, review and confirm a hash-bound camera pose before projection. No geometry or scale mutation by projection. |
| Geometry inspection | `project_list_observations`, `geometry_inspect_region`, `geometry_fit_plane`, `geometry_fit_cylinder`, `geometry_fit_sphere`, `geometry_compare_pointcloud_deviation`, `geometry_measure_distance` | Geometric measurements and fitted proposals. Coordinate inputs must already have the intended frame/units; a tool name containing “measure” is not physical calibration. |
| Geometry-assisted design | `cad_autotune_parameters`, `cad_detect_symmetry_and_patterns`, `cad_extract_section_sketch`, `extract_cad_feature_edges`, `confirm_feature_graph_parameters` | Parameter/sketch/feature proposals and recorded feature confirmations; inspect per-tool results before treating them as a rebuilt candidate. |
| Constraints | `project_list_constraints`, `project_add_constraint`, `constraint_solve` | Stored constraints and deterministic parameter solving. They do not prove completeness of the scan. |
| Candidate inspection and edits | `cad_list_candidates`, `cad_get_parameters`, `cad_copilot_propose`, `cad_repair_propose`, `cad_change_preview`, `cad_change_confirm`, `cad_change_reject`, `cad_rebuild`, `cad_candidate_to_scan` | Persisted candidate history and edits. Use proposal preview/confirmation for candidate changes; preserve earlier candidates. Supported parameter families vary by tool. |
| CAD IR compiler | `cad_compile_ir` | Builds a project candidate from validated declarative CAD IR; this is distinct from reconstructing a raw scan. |
| Raw script entry point | `cad_compile_script` | **Disabled:** returns `RAW_SCRIPT_EXECUTION_DISABLED` and points to `cad_compile_ir`; it does not execute agent-supplied Python. |
| Candidate validation and approval | `cad_validate`, `cad_confirm` | Validate the stored candidate; approval is bound to its hash/revision and requires an approvable B-Rep result. |
| Candidate exports | `cad_get_artifact`, `cad_export_bundle`, `cad_export_dxf`, `cad_generate_2d_drawing`, `cad_export_metrology_report` | Exact candidate artifacts; specialist exports check the candidate/data they require. Returned files stay on the local disk. |
| Metrology summaries | `metrology_evaluate_gdt`, `generate_metrology_report` | Geometry/tolerance reports. No independent CMM or certification claim follows from a successful tool response. |
| Fixture removal / selection | `fixture_removal_propose`, `manual_fixture_cut_suggest`, `manual_fixture_cut_propose`, `manual_fixture_region_propose`, `crop_box_cleaning_propose` | Separate-fixture alignment or explicit manual selection/crop proposals. A manual cut does not recognize the fixture semantically. |
| Cleaning and symmetry review | `symmetry_repair_propose`, `scan_cleaning_outliers_preview`, `scan_cleaning_status`, `scan_cleaning_resume`, `scan_cleaning_confirm` | Review bounded previews and exact proposal hashes. Unsupported or ambiguous repairs remain preview-only or require clarification. |
| General workflow records | `workflow_create`, `workflow_get_status`, `workflow_pause`, `workflow_resume`, `workflow_cancel` | Project-bound workflow records. Without `workflow_id`, lifecycle operations retain project-level guided behavior; with it, SMART jobs use the authenticated worker controller and adaptive jobs use project-scoped lifecycle routes. |
| Adaptive reconstruction | `adaptive_workflow_start`, `adaptive_workflow_status`, `adaptive_workflow_resolve`, `adaptive_workflow_resume` | Project-bound adaptive execution, structured status/questions and checkpoint-aware continuation. The general workflow lifecycle tools can also target one adaptive job by `project_id` and `workflow_id`. |
| Local AI / classifier | `s2c_local_ai_status`, `s2c_classify_scan_geometry`, `s2c_suggest_pmi` | Runtime readiness, deterministic geometric classification and review-only PMI proposals. Classifier confidence is a heuristic score. Proposed tolerance values and fit classes require independent engineering review and explicit face binding before export. |

## Revision-bound review flows

### Candidate changes

`cad_copilot_propose` currently handles `PLATE_FOUR_HOLES` and `COAXIAL_THROUGH_BORE_SLEEVE` candidates. It can return consultation text or a persisted proposal; it does not apply the edit. Review a proposal with `cad_change_preview`, then pass its exact `proposal_id`, `proposal_sha256`, candidate ID and current `expected_revision` to `cad_change_confirm(confirmed=true)` after the user accepts that change. Rejection uses `cad_change_reject`.

`cad_repair_propose` is a parameter-repair proposal, not a build. `cad_rebuild` and `cad_compile_ir` are lower-level operations with their own schemas. There is no registered `cad_set_parameter` tool. `cad_list_candidates` already returns `geometry_comparisons`; exact `model.stl` hash equality identifies an identical stored preview, while differing hashes alone do not prove a geometric difference.

### Photo pose and projection

The supported sequence is annotation / checked scan-photo ties → `project_estimate_photo_camera_pose` → user review → `project_confirm_photo_camera_pose` → `project_photo_region_projection`. Confirmation uses `pose_review_sha256`, `user_confirmed=true` and the project revision. Use `project_get_confirmed_photo_camera_pose` to retrieve a confirmation for the current inputs instead of reusing a cached ID after the project changes.

The projection reports observed, occluded and unknown regions using an approximate visibility calculation. It does not repair the mesh or confirm CAD. Local vision interpretation is similarly review-only.

### Cleaning and symmetry

Cleaning results carry a `proposal_sha256` and proposal/revision context. `scan_cleaning_confirm` requires the exact current hash, `expected_revision` and `confirmed=true`; mesh-based edits additionally require the reviewed `mesh_mask_sha256` when the result asks for it. A truncated preview is not the complete mesh or selection mask.

`MIRROR_PLANE`, `MIRROR_CROSS` and `ROTATIONAL_AXIS` are distinct modes. Cross mode compares two perpendicular reflection planes; it does not assume quarter-turn rotational symmetry. The current implementation includes reviewed cross/rotational mesh paths where their checks succeed, so older blanket claims that cross mode can never build a candidate are obsolete. Read the returned `status`, `repair_available`, mesh review and unknown regions for the actual proposal. `PREVIEW_ONLY` is not permission to build a CAD candidate, and inferred surface remains an estimate.

### Workflow execution

`workflow_get_status(project_id)` reads all persisted workflows for a project. Without `workflow_id`, `workflow_pause`, `workflow_resume` and `workflow_cancel` retain project-level behavior for guided `REVERSE_ENGINEERING`, `DESIGN_AROUND` and `BATCH_REBUILD` records. With an explicit `workflow_id`, they verify project ownership through the authenticated Studio API. `SMART_GPU_RECONSTRUCTION` uses the worker lifecycle routes; adaptive workflows use project-scoped routes, including checkpoint-bound pause/cancel requests. Configure `SCAN2CAD_API_ENDPOINT` as an HTTP loopback origin and `SCAN2CAD_SESSION_TOKEN` in the MCP process environment. Missing or invalid API configuration fails closed without changing job state. Other workflow types are rejected by the project-scoped adaptive route without mutation. For adaptive continuation or clarification, `adaptive_workflow_resume(project_id, workflow_id)` and `adaptive_workflow_resolve(question_id, answer_json, expected_revision)` remain available. MCP adaptive start/resume run synchronously in the tool call; targeted workflow lifecycle controls call the existing REST service. REST can dispatch adaptive execution in a background thread.

For adaptive resume, the synchronous result and the stored workflow status report the selected `resume_mode`. `REUSED_CANDIDATE` means verification confirmed the previous candidate and its artifacts against the same inputs. `RESUME_FROM_CHECKPOINT` means the pipeline restored a compatible checkpoint. `RESTART_FROM_SOURCE` means execution restarted from the source. A REST request accepted for background execution initially reports `PENDING`. Workflow status has a null mode when execution stops before it can select a strategy, for example when it needs an input scan.

For `SMART_GPU_RECONSTRUCTION`, `scan2cad-workflow` without `--project` calls `/api/v1/workflows/{wid}/pause`, `/resume` or `/cancel`. For adaptive workflows, pass `--project <pid>` to call the project-scoped controls; pause/cancel settle at pipeline checkpoints and resume is queued on the existing API worker. Unsupported workflow families are rejected without state mutation. The separate `scan2cad-reconstruct --adaptive` command runs synchronously in a temporary workspace and exposes no durable job controls.

The generic `workflow_create` records the next orchestration action for ordinary workflows; it executes adaptive reconstruction only for its adaptive mode/type. Do not equate a stored `RUNNING` status with observed work or a complete model.

## Boundaries with Studio and REST

| Capability | Where to use it | MCP boundary |
|---|---|---|
| Interactive model inspection, layer selection and gizmos | Studio or the PCVR client | MCP returns structured/bounded previews and local artifacts; it does not operate the 3D viewer. |
| Server-sent project events | REST `/api/v1/projects/{pid}/events/stream` | `project_get_events` returns pages. It is separate from FastMCP's SSE transport option. |
| Desktop/PCVR capture, live stereo review and VR inspection | Quest API and the separate PCVR client | No dedicated Quest capture tools are registered in the MCP catalog. Adaptive workflows may request more evidence; that is not a camera-control tool. |
| Full model management and terminal | Local REST/Studio facilities; terminal explicitly enabled at server launch | MCP has local-AI status/classification/PMI tools, not the full model-management UI or a terminal tool. |
| Whole-workspace backup/restore | Backup CLI and supported REST/Studio actions | No registered `create_backup` MCP tool. A candidate export bundle is not a workspace backup. |
| Direct Design Around proposal/build | Dedicated REST routes and Studio controls | No registered `design_around_propose` / `design_around_build` MCP tools. A `DESIGN_AROUND` workflow record does not imply those tools exist. |

## Verification and maintenance

Review registrations and schemas in `mcp_server.py`, shared service behavior in [`services/`](../scan2cad_recovery/services/), and runtime tests under [`tests/`](../tests/). Relevant tests include `test_mcp_server.py` and the `test_mcp_*` workflow/contract suites. When adding/removing a tool, update this inventory and the relevant capability toolset in the same change.

A dated test receipt belongs in [release evidence](RELEASE_EVIDENCE.md), with its build, command, environment and dataset. Keep live-session observations there instead of embedding statements such as “this session still returns the old response” in a durable API reference.
