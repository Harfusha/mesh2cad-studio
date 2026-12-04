# Finished project, review and preview workflows

This is the third implementation pass in [PR #3](https://github.com/Harfusha/mesh2cad-studio/pull/3), following the request to finish and polish the desktop and VR experience. The [completion plan](https://github.com/Harfusha/mesh2cad-studio/blob/2d60a2501b8efd3801df7600741532d76e4c7590/docs/superpowers/plans/2026-11-29-guided-studio-en-cs.md#completion-and-interaction-reliability--third-phase-plan) was published first, before any implementation in this phase. The baseline for this pass was `3c177e9ea30141d75613594e25e9365758b04a6c`.

## What changed and why

### Project work is visible, recoverable and consistent

Project creation, opening and refresh now have visible pending and failure states on the Projects screen. A failed create retains the typed name. Repeated submission while the request is pending sends one POST. Once the server confirms creation, a failed list refresh does not turn that saved project into a failed creation or invite another POST; its retry only reads the list.

Every project-opening entry point uses the same loading flow. Project details, sources, candidates, photos, workflows, questions and any resumable job are read before replacing the active session. Failed loading leaves the previous project and geometry available. Older responses cannot replace a later selection. Returning to the already active project preserves the current model, source, stage and typed values.

The library has local, case-insensitive search that also accepts Czech without accents, honest creation dates and an active-project indicator. A project with saved work offers explicit model, scan and unfinished-task choices in the main task panel. These reveal the existing controls without automatically choosing a different model, starting reconstruction or approving a proposal. Opening a saved scan uses its actual saved ID even after the Add another scan action has cleared the advanced selector.

### Preview identity and recovery

The previous model is cleared before a different model preview loads. A failed or invalid response cannot leave the old or partially decoded geometry under the new model's identity. Loading and failure appear directly above the viewport, with a localized **Retry preview** action. The saved model and available exports remain accessible.

Source/model comparison reflects the data that actually loaded: a missing source disables Compare; a missing model disables Model and Compare. Retry only reads preview data and never rebuilds the model. Project/source/selection changes invalidate pending preview responses and remove obsolete loading/error messages. All CAD preview paths share the same request and selection guards.

### Review, focus and smaller screens

Comparison instructions are expandable; duplicate export instructions and excess spacing have been removed. Quality evidence, open-surface restrictions and approval requirements remain ahead of exports. The main STEP card is fully visible without inspector scrolling at **1366 × 768, 1280 × 720 and 1024 × 768**, in both English and Czech, in the verified review flow.

Changing workflow stage returns the task panel to its top. Updating the same stage retains its scroll position. Completing Prepare moves keyboard focus to the new task when the initiating control has disappeared, while leaving focus alone if the user moved elsewhere.

At widths up to 740 px the current task precedes the 3D preview in both visual and DOM order. **Show 3D view** and **Back to current step** move focus as well as scroll position, preserve entered work and make no API mutation.

### VR lifecycle and recovery

Background catalog refresh is separate from foreground work. Active editing, measurement, manipulation, capture and proposal review defer quiet polling; an in-flight quiet response is also discarded if interaction begins before it arrives. Foreground requests can supersede a quiet read.

Catalog reconciliation preserves the live selected model and job by identity. Selection or source-unit changes clear the old geometry and load the matching preview. Preview state is bound to project, model, units and request generation. A failed preview retains a localized retry action in the full HUD, compact HUD and wrist UI. Routine polling does not erase that failure. Manual project/model changes clear local tool history; selecting the result of a CAD commit, Undo or Redo preserves its version history.

A late stage-sync failure can only roll back the project and stage request that initiated it. The new behavior is covered by compiled production helpers and source wiring checks, with hardware limitations recorded below.

### Language and existing capabilities

English is still the deterministic first-run language. Explicit Czech selection persists, including changes made during pending work. The desktop catalogs contain **1,685 matching keys per language**. New copy uses ordinary task language for searching, continuing work, waiting, errors and retry. User project names, scan filenames and numeric values remain unchanged.

The existing 31 tool-finder destinations, detailed modelling controls, cleanup, calibration, reconstruction, measurements, review restrictions, backups and export paths remain available. This phase changes presentation, interaction reliability and persistence for the existing compiler paths. It does not change reconstruction algorithms or claim measurement certification.

### Custom CAD models complete the same review workflow

A final audit found that REST CAD-definition compilation, REST script compilation and MCP CAD-definition compilation saved five artifacts, while reopening required six including verified origin. The additional plan was published first in `2a5ca4e4a6829f5486a4ccf5f96d56d4fb7159f2`. The backend repair is in `160b74856a53b2d5bcae7ad6b581ca4875650c0d`; desktop completion is in `58b8a27778823842a322e4df7f5866e64f826d5f`.

New compiler results now preserve their original definition, Python source, STEP, STL and validation bytes, with a server-generated manifest binding their exact hashes and candidate identity. Reopening still verifies all six registered files. Compiler origin is checked separately from the existing reconstruction-family contract. It cannot add a scan, measurement assessment or approval, and the shared REST/MCP validation and confirmation paths enforce the same restriction even if compiler markers are removed from a modified lineage file. Incomplete historical five-file candidates are not silently repaired; recompiling the original definition or script creates a properly recorded new version.

The definition editor links to the exact server artifact URL and offers **Review model**. The script editor fetches the actual saved document and fresh validation before showing its result. It replaces the previous lineage, assessment, source preview, geometry evidence and measurement presentation together. A custom model never borrows the project's sole scan or the most recently uploaded scan as evidence. Geometry may validate as a solid while scan-based approval remains unavailable. Generic supported IR features retain their actual FreeCAD export; unsupported script feature translation and reconstruction-family dimension suggestions return explicit errors.

Repeated script submission is blocked while pending. The editor is read-only during compilation and saved-result review, and a late Python-file response does not overwrite a newer typed draft. If compilation succeeds but opening fails, **Review model** retries saved-data reads without recompiling; changing the selection removes obsolete retry controls. Copy describes a saved version for review and does not claim its preview or scan comparison succeeded.

## Screenshots from the actual application

These 15 images come from Chromium running the local application and real test workspaces. They are not mockups. The scan-reconstruction review screenshots show an actual CPU reconstruction of an intentionally open mesh fixture; the compiler screenshots show the real 60 × 40 × 8 mm CAD box. Neither is an accuracy benchmark. Review screenshots capture the viewport itself so that the visible export card can be assessed without relying on a taller full-page capture.

### Projects and continuation

![Czech project search, creation dates and preserved draft name](phase3-projects-cs.png)

[English first use](desktop-projects-en.png) · [Visible list failure and retry](phase3-project-list-retry-cs.png) · [Saved-work continuation panel](phase3-project-resume-en.png)

### Review and export on a notebook

![English review at 1280 by 720 with the complete primary STEP action](desktop-review-1280-en.png)

[Czech at 1280 × 720](desktop-review-1280-cs.png) · [English at 1366 × 768](desktop-review-1366-en.png) · [Czech at 1024 × 768](desktop-review-1024-cs.png) · [Actual STEP download confirmation](desktop-export-cs.png)

### Preview recovery

![The selected model remains saved while its failed preview has an explicit retry](phase3-model-preview-error-en.png)

[The same failure in Czech](phase3-model-preview-error-cs.png)

### Preparation at different widths

[Desktop preparation](desktop-prepare-1366-en.png) · [390 px layout with the task before the preview](desktop-prepare-390-en.png)

### Custom model review

![A real compiled model opens with its own geometry and no unrelated scan or approval](desktop-review-compiler-en.png)

[The same saved model in Czech](desktop-review-compiler-cs.png)

## Verification

These are distinct cases across this phase's final focused runs, not a claim that the entire repository suite ran in one command. Earlier failing regressions were corrected and rerun; the explicit environment limits below remain.

| Check | Result and scope |
|---|---|
| Frontend behavior and localization | **163 Node tests passed**; English/Czech key and interpolation parity included |
| Desktop/API/resources/CSP/photo checks | **20 passed**, without testmon selection |
| PCVR/workspace Python checks | **92 passed**, without testmon selection |
| Compiled C# helper behavior | **167 assertions passed** against production guidance, locale, text and workspace-state helpers |
| Guided desktop browser scenarios | **9 passed**, including real CPU reconstruction, actual STEP download, saved reopen, focus and responsive layout |
| Project library and preview recovery | **7 passed across final focused runs**, using real project/model data with labeled HTTP failure and pending-state injection |
| Isolated language DOM behavior | **2 passed**; node identity, values, focus and events |
| Compiler browser workflow | **1 real IR compile/download/fresh-page reopen passed**, plus **2 explicitly controlled script-response transitions passed** |
| Existing browser regression selection | **29 distinct cases passed across final focused runs; 2 explicit environment/fixture skips** |
| Compiler persistence and origin | **34 integration tests passed**, including real REST/MCP IR, saved reopen, actual geometry, exports, negative integrity checks and the separately labeled script cases |
| Existing validation and approval behavior | **15 passed** for reconstruction assessment/confirmation and MCP consumers |
| Existing compiler entry guards | **2 passed** for script consent/revision, and **1 existing real IR endpoint test passed** |
| Static checks | TypeScript typecheck; syntax checks for **32 browser JS/MJS files**; Ruff for all changed Python files; **31 C# files parsed** |
| Development wheel | Built with pinned **uv 0.11.30**; all **36 served browser assets** and the three compiler Python sources match the final source bytes |

The wheel check used an isolated temporary source copy and clearly marked dirty development metadata. It is an asset-packaging check, not a signed or accepted Windows release. TypeScript development sources under `web/ts` are checked by the typechecker; the deployed browser files are their served JS/MJS counterparts. No generated metadata, wheel, build directory, test cache or C# bin/obj output is added to the PR.

### Scope of the browser checks

`tests/test_guided_studio_browser.py` runs nine scenarios against the real local API: first-run language and persistence, scan upload, explicit scale without implicit build, intentional job retry, keyboard tool search and advanced navigation, responsive layout, real CPU reconstruction and STEP download, saved-model reopen, independent inspector scroll and keyboard focus, and CAD-only clearing that preserves the source and cleaning overlays.

`tests/test_project_library_browser.py` adds seven scenarios for project-list failure and retry, failed create with a retained draft, duplicate pending submit and language switch, successful create followed by list failure, failed project opening with a real model preserved, return to the current project's typed scale, and two real saved models with failed model/source preview and explicit GET-only recovery. It also checks that opening a scan after preview failure clears the obsolete notice and retry.

The project-library and guided preview data are real. Their failure scenarios intentionally intercept specific HTTP responses or hold a response to exercise pending states; they do not substitute `window.state` or fabricated rendered geometry. `tests/test_i18n_browser.py` contains two isolated DOM tests for node identity, focus, input and event preservation across language changes; these are not reconstruction end-to-end tests.

`tests/test_compiler_workflow_browser.py` exercises a real 60 × 40 × 8 mm CAD definition, hashes the downloaded STEP, reimports one valid solid with volume **19,200 mm³**, reviews the saved model and reopens it in a new browser context. An unrelated real scan is already present; no preview request uses it, Compare remains disabled, and the model has no scan assessment or confirmation action. Two additional cases start with a real scan-derived plate and a real new IR model. Only the script POST response is controlled; saved detail, fresh validation and preview use the actual backend. A clearly labeled temporary presentation fixture makes the previous evidence and measurement styling distinct. One case adds a single detail-GET 503 and verifies read-only retry. Native double-clicks while the POST or retry GET is held send only one operation, and the editor becomes editable again after completion. These are presentation/persistence-boundary regressions, not native-script execution tests.

`tests/test_compiler_candidate_persistence.py` separates three scopes: actual REST/MCP IR compilation; script persistence through a fixed worker-output adapter that builds only a literal known box with real CadQuery; and the unmodified native script endpoint. The adapter never executes submitted Python outside containment. The real endpoint's Linux memory-limit refusal is checked for zero written artifacts and unchanged revision. The negative cases reject missing files, altered payloads and registry hashes, forged source/approval fields and removed compiler markers. Approval remains unavailable without an actual reconstruction assessment.

The existing browser regression selection retains its geometry, provenance, source-hash, approval, recovery and ZIP/STEP assertions. Project-card selectors now use actual project IDs rather than the removed revision caption; actual revision checks remain. The real CAD-face pointer search was increased from an 11 × 11 grid to 31 × 31 so it can hit small hole faces; it still uses native pointer input and retains all parameter, rebuilt STEP and exact-volume assertions. The build test now waits for completed source selection instead of racing its request. Final results include the two explicit environment skips described below.

### Reproduction commands

```sh
node --test tests/*.cjs
npm run typecheck

python -m pytest -q --no-testmon -m 'unit or integration' \
  tests/test_guided_gui.py tests/test_studio_stage_api.py \
  tests/test_package_resources.py tests/test_studio_locale_packaging.py \
  tests/test_studio_csp_policy.py tests/test_photo_pose.py

python -m pytest -q --no-testmon -m 'unit or integration' \
  tests/test_pcvr_static_contracts.py tests/test_pcvr_guided_presentation.py \
  tests/test_pcvr_performance_contracts.py tests/test_quest_workspace.py

python -m pytest -q --no-testmon -m browser \
  tests/test_guided_studio_browser.py tests/test_project_library_browser.py \
  tests/test_i18n_browser.py tests/test_compiler_workflow_browser.py

python -m pytest -q --no-testmon -m browser \
  tests/test_browser_gui.py tests/test_ai_browser_gui.py \
  tests/test_backup_browser_gui.py tests/test_constraint_and_compiler_browser_gui.py \
  tests/test_design_browser_gui.py tests/test_frame_browser_gui.py \
  tests/test_general_browser_gui.py tests/test_sleeve_browser_gui.py \
  tests/test_reference_comparison_browser.py tests/test_rotational_profile_browser.py

python -m pytest -q --no-testmon -m integration \
  tests/test_compiler_candidate_persistence.py

python -m pytest -q --no-testmon -m 'unit or integration' \
  tests/test_candidate_validation_truth.py \
  tests/test_mcp_server.py::test_mcp_cad_validate_returns_unknown_regions_from_lineage \
  tests/test_mcp_server.py::test_mcp_cad_validate_does_not_infer_no_unknown_regions_from_missing_lineage

python -m pytest -q --no-testmon -m 'unit or integration' \
  tests/test_cad_compiler.py::test_api_cad_compile_endpoint \
  tests/test_cad_compiler.py::test_api_cad_compile_script_requires_explicit_consent_before_worker \
  tests/test_cad_compiler.py::test_api_cad_compile_script_checks_project_revision_before_worker

dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj \
  --configuration Release
```

Browser checks used `SCAN2CAD_BROWSER_EXECUTABLE=/tmp/chromium`; set it to the installed executable in another environment. Screenshots are opt-in through `SCAN2CAD_UI_EVIDENCE_DIR`. Normal tests do not overwrite committed evidence.

## Platform and verification limits

- Unity Editor, Meta XR runtime, physical Quest and packaged Windows/Tauri acceptance were unavailable. The C# harness compiles the real guidance, locale, text and workspace-state helpers with preference I/O substituted. It does not compile Unity components or verify headset legibility, controller comfort or performance. The [PCVR checklist](../../../pcvr/README.md#verification-before-a-headset-release) includes the new polling, preview, selection and Undo/Redo cases.
- Existing browser skips are the unavailable smart reconstruction runtime and the missing optional `fixtures/real_scans/fandisk.ply` fixture. CPU reconstruction and real STEP download were exercised.
- The original native-script endpoint regression cannot compile on this Linux host: it returns `422 CAD_SCRIPT_REFUSED` because `posix-process-group cannot enforce the requested memory limit`. This is a recorded environment-blocked test, not counted as a pass or hidden as a skip. Production containment was left intact. The separate persistence adapter and controlled browser transitions do not establish actual Windows script execution, which remains an acceptance step.
- Hosted GitHub Actions status is recorded separately in the PR. Local passes do not imply a hosted CI pass. No physical measurement accuracy or release certification is claimed.

## Publication verification

Implementation was published in separate VR (`da6a95341a7b2851a33d7e58e7b5ee8302f3b0fd`), compiler (`160b74856a53b2d5bcae7ad6b581ca4875650c0d`) and desktop (`58b8a27778823842a322e4df7f5866e64f826d5f`) commits. All **37 implementation/test/documentation source files** in those commits were compared by Git blob SHA with the reviewed local files; the remote tree matched with zero unexpected file changes or deletions against this phase's baseline. Evidence images are uploaded from the original screenshot bytes and checked by the same method. The PR remains open; no merge was performed.
