# Workflow lifecycle map

This map follows persisted workflow behavior to the current REST, MCP and CLI
surfaces. It describes source and test coverage; it is not a new verification
receipt. The named tests use seeded stores, synthetic inputs and, in some cases,
controlled worker doubles. They do not establish behavior on a live installation
or real scan data.

| Requirement | Current implementation | Focused evidence in the repository | Boundary |
|---|---|---|---|
| Read persisted project workflows | MCP `workflow_get_status` reads the project store. REST exposes project workflow reads. | `tests/test_workflow_lifecycle_contract.py::test_mcp_stdio_lifecycle_survives_server_restart` | MCP stdio process and SQLite store are exercised; the test seeds records rather than starting a production reconstruction. |
| Pause, resume and cancel ordinary persisted workflows | Authenticated REST `POST /api/v1/workflows/{wid}/pause`, `/resume`, `/cancel`; MCP `workflow_pause`, `workflow_resume`, `workflow_cancel` (without a specific `workflow_id`) update matching persisted workflow records and emit events. | `tests/test_workflow_lifecycle_contract.py::test_rest_lifecycle_invalidates_scan_to_cad_claim_and_preserves_payload`; `test_rest_lifecycle_rejects_adaptive_workflows_without_mutation`; `test_rest_generic_resume_rejects_adaptive_without_mutation`; `test_mcp_stdio_lifecycle_survives_server_restart` | Tests check state, payload preservation, event records and family rejection in seeded stores. They do not establish real reconstruction quality. |
| Control a running SMART GPU reconstruction | Targeted MCP lifecycle calls with `project_id` and `workflow_id` delegate to the configured authenticated Studio loopback API. The lifecycle CLI and MCP both use authenticated REST controls; REST handlers persist SMART job state and worker requests. | `tests/test_workflow_cli.py::test_cli_uses_real_app_lifecycle_routes`; `test_mcp_stdio_smart_workflow_cancel_uses_real_api`; `test_mcp_stdio_smart_pause_resume_reuses_checkpoint`; `tests/test_workflow_lifecycle_contract.py::test_rest_pause_resume_fences_blocked_mcp_scan_to_cad` | CLI cancel of a paused SMART job and MCP cancel use the real API. The pause/resume checkpoint case uses a controlled test engine; it proves orchestration and checkpoint reuse, not an unmodified production geometry worker. |
| Cancel a running SMART worker on a large synthetic scan | Windows integration fixture uploads a closed torus, starts the production SMART solid worker and sends `workflow_cancel` over MCP stdio; it checks the worker's owned process handle exits. | `tests/test_large_reconstruction_cancel.py::test_cancel_stops_real_smart_worker_for_synthetic_500k_torus` | The 500k test is RAM-gated at 10 GiB. The smaller 100k cancellation variant was removed after its worker completed before capture, so that scan size is not a reliable cancellation fixture. A skip is not a pass; a passing synthetic cancellation case does not cover simultaneous reconstructions, real-scan quality, abrupt server restart or physical disk exhaustion. |
| Reconcile active persisted work on API restart | API lifespan marks persisted `RUNNING`, `PAUSE_REQUESTED` and `CANCEL_REQUESTED` workflows `INTERRUPTED`, clears transient stop flags and records `SERVER_RESTARTED`; SMART stage checkpoint remains available for explicit resume. | `tests/test_workflow_lifecycle_contract.py::test_app_startup_interrupts_active_smart_reconstruction`; `tests/test_api_upload_process_recovery.py::test_upload_process_loss_reclaims_staging_without_publishing` | The new SMART test seeds a row and exercises all three active statuses through the real API lifespan, not a running production geometry engine. Upload process-loss recovery is synthetic staging cleanup, not reconstruction recovery. |
| Resume an adaptive workflow or resolve its pending question | Project-scoped REST `POST /api/v1/projects/{pid}/workflows/{wid}/resume`; MCP `adaptive_workflow_start`, `adaptive_workflow_resolve`, `adaptive_workflow_resume`. Resume checks workflow family and uses the adaptive execution service/checkpoint path. The VR workspace catalog exposes an `adaptive` flag derived from workflow type or persisted mode; PCVR only enables adaptive resume from `PAUSED`/`INTERRUPTED` and uses the project-scoped route. Adaptive pause/cancel remain unavailable because no corresponding API route exists. | `tests/test_workflow_lifecycle_contract.py::test_adaptive_resume_rejects_non_adaptive_workflow_without_transition`; `tests/test_quest_workspace.py::test_vr_catalog_marks_adaptive_workflows_including_mode_selected_types`; `tests/test_pcvr_static_contracts.py::test_adaptive_workflow_controls_use_project_scoped_resume_route`; `tests/pcvr_guidance/Program.cs` | API tests use seeded SQLite rows; the C# guidance harness compiles production workflow-control logic. Process-crash continuation uses synthetic data. No Unity build or headset test was run. |
| Reopen a saved multiscan review after browser reload | The Chromium regression creates a multiscan proposal, closes review, reloads the page and reopens the persisted review. | `tests/test_browser_gui.py::test_chromium_multiscan_review_reopens_after_page_reload` | On a dirty worktree based on `9b5db53`, one attempt timed out after the first reload while waiting for the saved project selector; an instrumented rerun passed the full scenario. `web/app.js`, `web/types.d.ts` and `web/viewer.ts` were modified, so the exact UI source snapshot is not commit-bound. The intermittent failure's cause remains unconfirmed. |
| Use the lifecycle CLI | The `scan2cad-workflow` entry point accepts `pause|resume|cancel`, workflow ID and required loopback `--endpoint`; `--project` is only for adaptive `resume`. It calls the existing authenticated REST routes. The separate one-shot `scan2cad-reconstruct` command does not expose durable lifecycle controls. | `tests/test_workflow_cli.py::test_cli_uses_real_app_lifecycle_routes`; `tests/test_workflow_lifecycle_contract.py::test_cli_reconstruct_help_does_not_claim_durable_lifecycle_controls` | CLI/API integration tests are local test-server runs, not a clean-install or live deployment acceptance. |

## Evidence limits

- Contract checks, mocked or controlled workers and synthetic point clouds verify
  software transitions and checkpoint protocol only.
- A worker test that injects a controlled engine is not evidence that the default
  production geometry engine completed a real job. The named SMART pause/resume
  test deliberately uses such a controlled engine.
- The adaptive new-process test exercises checkpoint continuation in separate
  processes, but its inputs are synthetic and its optional backends are test
  fixtures. Real scans, installed optional runtimes, Windows distribution and
  physical accuracy require separate evidence.
- Test names above identify available coverage; this document change did not run
  those tests or claim a passing result.

Source entry points: [`api.py`](../scan2cad_recovery/api.py),
[`mcp_server.py`](../scan2cad_recovery/mcp_server.py),
[`workflow_cli.py`](../scan2cad_recovery/workflow_cli.py), and
[`adaptive/workflow_service.py`](../scan2cad_recovery/adaptive/workflow_service.py).
