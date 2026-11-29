# Guided desktop and VR experience — implementation plan

Date: 2026-11-29
Repository: Harfusha/mesh2cad-studio
Baseline: master at 978f88b6710c895d63e57934f5f456deb1887e20
Branch: feat/guided-studio-en-cs

## Goal

A first-time user can understand what the application needs, see the object they are working on, complete the scan-to-CAD process, and recover from a missing prerequisite or failed operation. Desktop and PCVR use the same four-stage vocabulary and honest readiness signals. A fresh installation starts in English; the user can explicitly switch to Czech and keep that preference.

This document is the first change in the pull request. Implementation follows in separate commits. The existing scan, calibration, reconstruction, review and export safeguards remain the source of truth.

## Current behavior and reasons to change it

The current desktop already has a projects view and an editor with a source sidebar, a 3D viewport and an inspector. The remaining problem is information density: the inspector embeds the entire wizard, additional analysis forms and confirmation controls; a global advanced-tools section exposes another large set of operations. User feedback primarily goes to a diagnostic log. Most static and dynamic copy is Czech and there is no explicit localization system.

The Unity scene builder creates a large collection of capture, workspace and modeling buttons. The wrist palette and studio stage controller can independently activate tools. Stage navigation wraps around and does not explain missing prerequisites. Runtime statuses and generated labels mix English and Czech.

The redesign builds on the current runtime and backend. It does not introduce another application, a parallel legacy interface or replacement geometry algorithms.

## Product decisions

1. One guided working session with four stages: **Add scans → Prepare → Build → Review & export**.
2. The object remains visible while the user works. Main navigation, current stage, next action and status must be immediately recognizable.
3. Show only decisions needed for the current task. Advanced tools live in named, contextual disclosures; do not make users choose a global beginner/expert mode.
4. Explain unavailable actions in normal language. A disabled button is not sufficient guidance.
5. Progress describes observed state. Visiting a stage never marks it complete.
6. Never guess or silently confirm physical scale, scan alignment, uncertain geometry, or measurement quality. Preserve original scans and existing explicit review requirements.
7. Language is a display preference, not project data. A language change must preserve inputs, selection, running jobs and project state. User names, filenames, CAD parameters, protocol identifiers and diagnostic payloads are not translated.
8. Retain local/offline operation. No translation service, remote assets, new CDN or external inference is required.
9. Use existing protocol stage identifiers (scan, clean, cad, inspect_export); their localized presentation is independent of their values.
10. Do not add backward-compatibility modes or duplicate workflow implementations. Any necessary stored-preference change is a one-time migration.

## Intended desktop experience

### Projects and first use

- A calm landing screen explains the outcome and offers a clear create/open action.
- The new-project field has a real label, a helpful example and visible validation/status.
- Existing projects are easy to reopen; empty, loading, unavailable and failed states have useful next actions.
- English/Czech selection is visible from the first screen and available later.

### Workspace

- Compact header with project/workspace navigation, language preference and settings.
- Full-width stage navigation outside the narrow inspector.
- Dominant 3D viewport, compact toolbar, orientation/help and an appropriate empty state.
- Collapsible source/version sidebar, contextual instruction/action inspector and compact feedback area.
- Settings and diagnostics are distinct views/disclosures, not unrelated forms permanently appended to the working canvas.
- Sensible behavior at 1920×1080, 1366×768 and narrower widths; no inaccessible controls or page-wide horizontal overflow.
- Keyboard focus, accessible names, current-stage state, status announcements and reduced-motion support.

### Four stages

| Stage | What users see | Prerequisites and next action |
| --- | --- | --- |
| Add scans | Choose/drop scans, supported formats, upload progress; optional saved source and additional views | Always available in a project. Successful selection leads to Prepare. |
| Prepare | Source preview, plain-language scale explanation, required unit/reference choice; optional alignment, photos and cleanup | Requires a scan. Build needs confirmed scale and a supported reconstruction path. Missing evidence is explained explicitly. |
| Build | A simple model intent, one primary reconstruction action, actual progress and available pause/cancel/resume | Only start when prerequisites are met. Failed/paused/interrupted states offer an applicable recovery action. No fake completion. |
| Review & export | Source/model comparison, uncertainty and geometry status, relevant export choices and optional detailed measurements | Requires a candidate. Exports and approval respect existing capability, open-surface and validation restrictions. |

Advanced preparation, modeling and inspection features remain reachable from the appropriate stage. Their existing backend operations are reused. Original source and model version selection remain available without resetting the workspace.

## Intended VR experience

- A readable current-task panel with stage title, a short instruction, readiness/status and the recommended next action.
- Bounded Back/Next navigation with prerequisites and reasons; no wrap from the last stage to the first.
- Capture controls are shown for capture, preparation tools for preparation, reconstruction for build and inspection/export for review.
- Secondary and technical actions are hidden behind an explicit tools/details disclosure.
- Wrist actions route through the same stage/controller decisions rather than independently enabling conflicting modes.
- English is the first-run default and an English/Czech control is available in the headset; persist an explicit choice.
- Guidance accurately describes real controller bindings and distinguishes manipulating a virtual model from changing physical calibration.
- Existing capture/alignment confirmation, review safeguards and model manipulation remain functional.
- Runtime-generated controls and the scene builder must be kept consistent; include Unity metadata for new assets/scripts.

## Localization architecture

Desktop gets explicit catalog keys, a small locale service and declarative translated markup. Both English and Czech catalogs cover the redesigned shell, instructions, button names, accessibility labels, placeholders, dynamic progress, errors and review/export copy. Existing domain helper copy must use the same language selection.

Unity gets a corresponding lightweight locale service/catalog and bindings that refresh visible controls and runtime guidance when language changes. No translation is performed by replacing arbitrary rendered text, no network translation is used, and no localized string is sent as a backend enum or numeric value.

Catalog parity and interpolation parameters are checked. Unsupported or corrupt stored locale preferences resolve to English. Numeric parsing and API data remain locale-independent; displayed numbers and dates use the selected locale where appropriate.

## Work packages and ownership boundaries

### 1. Plan and baseline

- [x] Identify the current repository and baseline.
- [x] Inspect desktop/VR entry points and current behavior.
- [x] Commit this plan before implementation.
- [x] Open a draft PR containing only the plan.

### 2. Desktop shell and progressive disclosure

- [x] Reorganize web/index.html and web/studio.css around one guided workspace.
- [x] Update web/app/layout.mjs navigation, sidebar/inspector behavior and contextual tools.
- [x] Make stage navigation keyboard accessible and keep the 3D viewport dominant.
- [x] Provide clear first-use, loading, status and recovery presentation.

### 3. Workflow behavior

- [x] Derive stage readiness, completion and next action from actual project/asset/calibration/job/candidate state.
- [x] Integrate that state with selection, upload, reconstruction and result transitions in web/app.js.
- [x] Avoid silently resetting inputs or ongoing work when changing view/stage/language.
- [x] Surface errors near the workflow and retain technical diagnostics separately.
- [x] Preserve review, provenance and export restrictions.

### 4. English/Czech localization

- [x] Add deterministic English default and persisted explicit language selection.
- [x] Localize static markup and dynamic desktop messages including supporting copy modules.
- [x] Add catalog coverage/interpolation checks and language-preservation tests.
- [x] Keep user content, identifiers and API payloads untouched.

### 5. VR redesign

- [x] Add shared locale handling for runtime controls and guidance.
- [x] Simplify HUD and show tools appropriate to the active stage.
- [x] Bound stage navigation and explain prerequisites.
- [x] Connect wrist menu and main HUD to consistent stage/tool behavior.
- [x] Update builder/runtime bindings and document hardware verification steps.

### 6. Verification, evidence and PR completion

- [x] Run existing applicable frontend tests, syntax/type checks and focused new behavior tests.
- [x] Exercise desktop workflows in a browser using the real local UI; distinguish mocked backend responses from real integration checks.
- [x] Inspect screenshots at desktop and reduced widths in both languages.
- [x] Verify meaningful flows: no project, upload/scale, active/paused/failed job, saved candidate, review/export restrictions, language switch without losing inputs.
- [x] Run relevant Python API/contract and PCVR checks without testmon selection.
- [x] Run Unity compile/build or explicitly record why it is unavailable; source checks are not a substitute for Unity or headset validation.
- [x] Update this plan with completed work, test commands/results and remaining verification limits.
- [x] Publish implementation commits and update the PR description with concrete changes and evidence.

## Acceptance scenarios

1. A new user starts in English, creates a project and knows how to import the first scan.
2. Without a scan, Prepare/Build/Review cannot imply progress and explain what is missing.
3. A scan with unknown units leads to scale confirmation, with help for determining a physical reference.
4. Reconstruction cannot start until required scale and capability checks pass.
5. Progress shows actual work and distinguishes processing, paused, interrupted, failed and completed states.
6. A completed candidate leads to Review & export; an open surface is not presented as a verified solid.
7. Reopening a project/source/candidate selects useful controls without damaging saved versions.
8. Errors appear in the working area and offer an appropriate recovery path.
9. English → Czech → English updates visible interface text, retains form values and selection, and persists after reopening.
10. Keyboard users can reach stage controls, language, settings, advanced tools and primary actions with visible focus.
11. The desktop viewport remains useful at 1366×768 and 1920×1080, and narrow layouts remain usable.
12. VR presents the current stage and a short next instruction; Back/Next do not wrap or bypass prerequisites.
13. VR language changes update labels and runtime guidance without resetting capture/project state.
14. Existing source preservation, explicit approvals, calibration, uncertain-surface and export gates remain intact.

## Scope and reporting

This PR changes interaction design and localization. It does not certify reconstruction accuracy, change geometric algorithms, claim physical Quest performance or merge/deploy itself. Any pre-existing failure outside the changed area is recorded separately with reproduction details. Hardware-dependent results are reported as unverified unless actually exercised on the required Unity/Quest/Windows setup.

## Implementation and verification record

Implementation completed in the existing desktop and PCVR runtimes. The first remote commit remains the plan-only commit `254d415563ab19b8e8cc7a35a0dda2fc131d7ed5` in [PR #3](https://github.com/Harfusha/mesh2cad-studio/pull/3).

### Implemented behavior

- Desktop has separate Projects, Workspace and Settings views, a persistent four-stage guide, a larger preview, a collapsed source/version panel and contextual tools. Reopening an existing project exposes its saved models/scans; opening a model enters Review.
- Prepare saves an explicit scale confirmation. Build is a separate intentional operation, guarded by source, calibration, alignment, capability and current job readiness. Required units and the primary Prepare/STEP actions are visible at 1366×768 in the verified common flows.
- Real job progress has visible pause/resume/cancel/retry paths, duplicate-command protection and current-selection guards. Stage completion comes from saved state. Deferred preview success or failure cannot overwrite a different selected project/model.
- English is the deterministic default. Explicit Czech selection persists. More than 1,500 matching desktop keys cover normal UI, guidance, errors and accessibility text. Stable backend reason/status codes drive localized instructions; original diagnostic payloads remain available separately.
- Language changes preserve controls, typed values, selection, focus, events and job state. Local validation errors also recompute their message in the selected language. User content, filenames, protocol values and numeric API data remain unchanged.
- VR uses a runtime-generated task panel, contextual actions, bounded stage transitions, explicit scale selection and confirmation, and a shared stage controller for the main and wrist UI. UI ray interactions suppress painting, measuring and direct-model actions. The checked-in scene no longer contains the old serialized button wall.
- Review keeps open-surface, uncertainty, source-preservation and approval/export restrictions visible. The work does not change geometry algorithms or assert measurement certification.

### Verification

Exact commands, test scope, screenshots and limitations are recorded in [the verification evidence](../../evidence/guided-studio-2026-11-29/README.md).

Primary final gates: 134 Node tests; 20 desktop/packaging/photo Python tests; 83 PCVR/workspace Python tests; seven Chromium scenarios; 72 compiled C# behavior assertions; TypeScript, JavaScript syntax and Ruff checks. All passed. The browser scenarios include a real CPU reconstruction, real STEP download, saved-model reopen, English/Czech switching, explicit scale without implicit build, failure/retry, keyboard navigation and responsive widths. The failure injection and isolated DOM scenarios are labeled in the evidence.

The existing browser regression selection also finished with 29 passing cases and two explicit environment/fixture skips across final focused runs. A development wheel built with the pinned uv version included all 32 browser assets with exact source bytes. Its temporary dirty development metadata and the limits of that packaging smoke are documented in the evidence.

Unity compilation, Meta XR runtime, physical Quest rendering/controller behavior and packaged Windows/Tauri acceptance are not available in this environment. The C# harness compiles two pure production classes with a preference I/O fixture; it is not a Unity build. The PCVR README lists the remaining hardware acceptance steps. GitHub Actions outcomes are reported separately in the PR, without inferring successful CI from local tests.

## Professional refinement — follow-up plan

The follow-up request asks for a more intuitive, complete and professionally written experience in the same PR. The aim is to make existing capabilities easier to find and understand, with one consistent workflow. English remains the first-run language and Czech remains an explicit, persistent choice.

### Planned changes

- [x] Replace the promotional project landing page with a compact working project list and a clear create-project action. Identify the active project in the workspace and reduce repeated headings, instructions and status text.
- [x] Add a keyboard-accessible tool finder for the existing scan, calibration, cleaning, reconstruction, modelling, review, export and settings tools. Search opens the relevant view, stage and disclosure; it never runs a modelling operation or bypasses prerequisites. Show useful reasons when a tool requires a project, scan or model.
- [x] Refine the review sequence around comparison, quality evidence, confirmation where applicable and export. Preserve the distinction between an open surface and a verified solid, as well as all existing approval and provenance gates.
- [x] Make advanced tools easy to reach without exposing every form at once. Keep source/version controls, typed inputs and current selections stable across navigation and language changes.
- [x] Edit the full English/Czech copy catalogue for concise, natural language and consistent terminology. Correct instructions that still imply automatic reconstruction after scale/alignment confirmation. Keep technical diagnostics available separately and avoid claims of certification or accuracy that the software has not established.
- [x] Refine the VR HUD with readable project/model context, tool-specific instructions, job readiness and a manageable proposal review. Keep explicit capture, scale, approval and tool-operation guards, and retain every existing tool.
- [x] Verify the new tool finder and navigation with meaningful behavior tests, exercise the real desktop in Chromium in both languages, inspect responsive screenshots and rerun the applicable regression checks. Compile the pure production C# guidance harness and run PCVR contracts; report Unity/headset/Windows limitations separately.
- [x] Publish the refinement in this PR, update evidence with actual results and inspect the hosted CI outcome. Keep the original plan-first commit and leave merging to the project owner.

### Acceptance criteria for this refinement

1. The current project is identifiable, and the next action does not compete with a second equivalent primary action.
2. A user can find an existing tool by its English or Czech task name, including after changing languages, and reach the actual control without running it.
3. Search, stage changes and saved-item navigation respect workflow readiness and preserve the current source/model and form values.
4. All existing capability groups remain reachable; simplifying the main screen does not remove the detailed tools.
5. Review presents evidence before export, with no change to surface/solid or confirmation requirements.
6. Desktop and VR instructions describe the actual next operation in plain language, with actionable recovery text where an operation cannot proceed.
7. Local test results, mocked scenarios and hardware or hosted-CI limitations are reported accurately.


### Refinement implementation and verification record

The follow-up plan was published first in commit `5204ba152d1aa66d4ba29b9b4a1d003ed8fe5211`. VR refinement followed in `be03a2dc778bd516bcf67460d5fcbe28ad4dce29`, and desktop/copy/test changes in `525d2e915fcdf4ed09ae9d6ce7aaeb2e12d9c67e`.

The compact desktop shell now identifies the active project, exposes 31 searchable tool destinations and provides real Scan / Model / Compare layer controls. Saved-item refresh is read-only and guarded against stale responses; unchanged question drafts and selected geometry remain intact. Review orders comparison and quality evidence before exports while preserving the original approval and surface/solid restrictions.

English/Czech copy now covers 1,648 keys per language, with hundreds of existing strings rewritten for natural task language and accurate operation descriptions. English remains the first-run default. VR adds readable project/model context, state-aware job controls, explicit tool stop actions and paged proposal review, including revision-bound observation import. UI keyboard/history/mode conflicts and stale desktop mesh clearing were corrected.

Final local verification: 145 Node tests; 20 desktop/API/packaging Python tests; 88 PCVR/workspace Python tests; nine guided/locale browser scenarios and 29 existing browser regressions across final focused runs, with two explicit existing-environment skips; 131 compiled C# helper assertions; TypeScript, browser JavaScript syntax and Ruff. A development wheel built with the pinned uv version included all 35 browser assets with exact source bytes.

[The refinement evidence](../../evidence/professional-refinement-2026-11-29/README.md) contains 14 actual browser screenshots, exact scope, commands and limitations. The new source/copy/navigation capabilities are implemented; physical Quest, Unity and packaged Windows/Tauri acceptance remain unverified in this environment. Hosted CI results are reported separately in the PR. No merge is performed.

## Completion and interaction reliability — third-phase plan

The next request asks to finish the experience and make it feel consistently polished. This phase starts from `3c177e9ea30141d75613594e25e9365758b04a6c` in the same PR. Its priority is the remaining interruptions in real use: opening and resuming projects, visible operation feedback, reliable pending/error states, review/export discoverability, and VR task recovery. This plan is published before the implementation changes.

### Planned changes

- [x] Make project creation, refresh and opening show progress and failures in the screen where the action started. Retain the entered project name on failure, make retry discoverable and prevent repeated creation while a request is pending.
- [x] Consolidate project opening so all entry points use the same guarded loading flow. A failed or stale response must not replace the current project or leave the user with a partially cleared workspace. Preserve the current session when reopening its project.
- [x] Give returning users a clear continuation point based on saved evidence. Prefer an explicit saved-work choice when multiple models, scans or unfinished operations exist; do not silently choose or approve uncertain geometry. Improve project list context and search only where the existing data supports it.
- [x] Inspect desktop review/export, narrow layouts, keyboard focus, pending states and feedback in the real browser. Fix demonstrated usability gaps while keeping the 3D preview useful and every existing advanced capability reachable.
- [x] Audit VR interactions for remaining operation, cancellation, navigation and feedback issues. Correct demonstrated lifecycle problems, keep task text readable, and preserve explicit capture, revision and proposal review checks.
- [x] Write concise, natural English and Czech for every new state and action. English remains the first-run default; language changes retain user content and pending work.
- [x] Add focused behavior checks for the actual failure and concurrency risks, exercise the real desktop workflow in both languages, and rerun the relevant regression, packaging and compiled C# checks. Record injected failures and unavailable hardware separately.
- [x] Publish the finished implementation and current evidence in this PR, verify the remote files against the reviewed source, and inspect hosted CI without merging.

### Acceptance criteria

1. The Projects screen never reports a failed action only inside the hidden Workspace; progress, error and retry are visible and meaningful.
2. Repeated submission creates at most one project while pending. A failed attempt preserves the draft name and re-enables the action.
3. Rapid selections, failed loading and delayed responses do not mix project identities, saved items or geometry. Returning to the already active project does not discard its current model or typed work.
4. Saved work is easy to resume without silently running reconstruction or selecting a different source/model on the user's behalf.
5. Review/export and the primary task actions are accessible at the supported desktop sizes and reduced widths, with keyboard focus and feedback following the operation.
6. VR fixes are backed by concrete source or helper behavior checks; no Unity or physical-headset validation is claimed unless actually run.
7. The PR contains the actual changes, test results, screenshots and remaining verification limits for this phase.

### Final-audit addition: finish compiler preview and reopen

The saved-model regression audit found an existing break in a supported editing workflow: REST IR compilation, REST script compilation and MCP IR compilation save five artifacts, while reopening/preview requires six including verified lineage. Generic IR has no scan-reconstruction family, and script output uses `SCRIPT_COMPILED`, so adding an unverified lineage file alone would not make these models safely reopenable. The IR compiler's desktop download links also duplicate the `/api/v1` prefix.

This addition is recorded and published before its implementation. It completes the existing compile → preview/download → reopen workflow, without changing geometry generation or relaxing reconstructed-model validation.

- [x] Persist a server-generated compiler-origin lineage record for REST IR, REST script and MCP IR, bound to the candidate identity and hashes of the exact stored IR, script and STEP bytes. Preserve the authored source bytes and actual geometry.
- [x] Recognize that explicit origin through a strict validation branch while retaining the six-artifact and integrity checks. Compiler models are review-only: do not fabricate scan provenance, a model assessment, measurement certification or user approval. Incomplete historical candidates remain rejected.
- [x] Prevent the single-project-scan fallback from associating an unrelated scan with a compiler-created model. Fix the duplicated API prefix in compiler download links.
- [ ] Verify actual IR/script creation, process restart, candidate detail, preview, validation and downloads. Check missing/tampered lineage rejection and unavailable confirmation. Exercise a real desktop compile/download/reopen with truthful comparison/approval availability.


### Completion implementation and verification record

The third-phase plan was published before implementation in `2d60a2501b8efd3801df7600741532d76e4c7590`. VR recovery followed in `da6a95341a7b2851a33d7e58e7b5ee8302f3b0fd`. The additional compiler plan was published in `2a5ca4e4a6829f5486a4ccf5f96d56d4fb7159f2`, followed by the compiler repair in `160b74856a53b2d5bcae7ad6b581ca4875650c0d` and desktop completion in `58b8a27778823842a322e4df7f5866e64f826d5f`.

Project create/open/refresh now has visible, recoverable states, duplicate-submit protection and atomic selection. Search accepts Czech without accents; saved models, scans and unfinished work have explicit continuation actions. Late reads cannot replace the selected project or model. Preview failures remove stale geometry and expose GET-only retry while preserving saved exports. Review's primary STEP action is visible at 1366 × 768, 1280 × 720 and 1024 × 768 in both languages in the verified flow. Stage changes restore useful focus/scroll, and the narrow layout places the task before the preview.

VR now distinguishes quiet catalog reads from foreground work, defers polling during interactions, preserves live identities, binds preview/retry to the selected project/model/units and retains undo history across generated versions. The changes preserve the current capture, revision and proposal review requirements.

Custom definitions and script output now save strict compiler provenance without inheriting scan evidence or approval. The desktop reads the actual saved model and fresh validation, uses the correct download URLs and offers an explicit review path. Script submission and review retries share pending guards; typed work is protected, old evidence is cleared, and saved-read failure does not ask for another compilation. The desktop catalogs contain 1,685 matching English/Czech keys.

Final focused results: **163 Node tests**, **20 desktop/API/resource tests**, **92 PCVR/workspace tests**, **167 compiled C# helper assertions**, **9 guided browser cases**, **7 project/preview recovery cases**, **2 isolated locale cases**, and **3 compiler browser cases** (one real IR workflow and two clearly controlled script-response transitions). The existing browser selection has **29 distinct passing cases across final focused runs and 2 explicit environment/fixture skips**. Compiler persistence adds **34 passing integration tests**, plus **15 existing validation/confirmation checks**, **2 script consent/revision checks**, and **1 existing IR endpoint check**. TypeScript, 32 browser JS/MJS syntax checks, Ruff and 31 C# syntax parses passed. A development wheel built with pinned uv 0.11.30 contains all 36 served browser assets and the compiler sources with exact final source bytes.

The last compiler acceptance checkbox above is intentionally incomplete: real REST/MCP IR creation, restart, detail, preview, validation, actual STEP/ZIP download and negative provenance checks passed, and script-output persistence passed with an explicitly labeled fixed worker-output fixture. The unmodified native script endpoint refuses to run on this Linux host because its process adapter cannot enforce the requested memory limit. That refusal is separately tested for zero writes and unchanged revision. Native Windows script execution remains unverified; containment was not weakened. Unity, Meta XR, physical Quest and packaged Windows/Tauri acceptance also remain separate hardware/platform checks.

[The final evidence](../../evidence/finished-workflows-2026-11-29/README.md) contains 15 actual browser screenshots, reproducible commands, exact test scope and limitations. The 37 published implementation files match the reviewed source by Git blob SHA, with no unintended remote file changes or deletions. Hosted CI is reported separately in the PR and is never inferred from the local results. No merge is performed.
