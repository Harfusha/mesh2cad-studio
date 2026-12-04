# Professional desktop and VR refinement

Follow-up to the guided workflow redesign in [PR #3](https://github.com/Harfusha/mesh2cad-studio/pull/3), responding to the request for a simpler, more intuitive interface with natural English/Czech copy and complete access to the existing tools.

The [follow-up plan](https://github.com/Harfusha/mesh2cad-studio/blob/5204ba152d1aa66d4ba29b9b4a1d003ed8fe5211/docs/superpowers/plans/2026-11-29-guided-studio-en-cs.md#professional-refinement--follow-up-plan) was published in a separate plan-only commit before this phase's implementation commits. The original plan-first history is preserved.

## What changed

### Desktop

- A compact project library replaces the promotional introduction. The workspace identifies the actual project; repeated headings and instructions have been reduced.
- **Find a tool**, also available with **Ctrl/Cmd+K**, has 31 destinations covering the existing workflow, modelling and settings tools. It searches English and Czech names and common task terms, including Czech without accents. Selecting a result opens its view, stage and controls; it does not run the operation. Missing prerequisites remain visible and existing runtime restrictions remain authoritative.
- The three **Scan / Model / Compare** controls reflect actual loaded layers. They change only the visible preview, with no API request. Advanced layer checkboxes stay synchronized. Preview captions follow the displayed layer. Opening a new project clears the previous CAD mesh and bindings as well as point data.
- Saved items refresh when the source panel opens. The current project and selected items remain consistent, unchanged question drafts remain intact, and late responses cannot replace a newer project, selection or revision.
- Review presents comparison guidance and actual quality evidence before exports. Open surfaces remain visibly distinct from closed solids; approval, measurement-report and drawing restrictions are preserved. Technical detail remains expandable. File-format badges replace decorative export emoji.
- Keyboard behavior covers modal focus, Escape, arrows, Enter and Space. Viewport shortcuts yield to focused controls and dialogs. Adding photos or more scans uses actual keyboard-operable buttons.

### Copy and language

The desktop now has **1,648 keys per language**. Hundreds of existing English and Czech strings were edited for direct task language, consistent terms and accurate descriptions of the operation. The conventions are documented in [the copy guide](../../studio-copy-guide.md).

The ordinary interface uses *scan*, *model*, *model version* and *proposed change*. Internal identifiers and original backend diagnostics remain in technical details. Scale/alignment confirmation no longer promises an automatic reconstruction. A suggested 6 mm hole diameter no longer claims to be an ISO M6 specification.

English remains the deterministic first-run default. Switching to Czech remains explicit and persistent, without replacing controls, clearing entered dimensions or changing saved data.

### VR

- Compact and expanded HUDs retain project/model context. Models have readable numbered labels; full identifiers remain accessible in details.
- Tool groups follow the current task. Active measurement/editing tools have a clear finish/stop action, and changing tasks ends the previous tool.
- Job controls show the selected job's actual state and offer only valid pause/resume/stop actions. Stopping a job retains explicit confirmation.
- Proposals use a dedicated, paged review area. Observation import uses persistent explicit review bound to project, revision, capture and hash instead of a timed second click.
- Mode, capture, review and history guards are consistent. Distance probing no longer also triggers Redo, and model/project changes clear local undo history.
- English/Czech guidance includes the jig workflow and preserves the distinction between a tracking estimate and verified physical alignment.

## Desktop screenshots

All images below come from the actual local application in Chromium, using the test interactions described below. They are not mockups. The model in the review screenshots is the real output from the CPU reconstruction of an intentionally open mesh fixture; it is not an accuracy benchmark.

### Projects

![Compact project library in English](desktop-projects-en.png)

[Czech project library](desktop-projects-cs.png)

### Prepare

![Scan preparation at 1366 pixels wide](desktop-prepare-1366-en.png)

[1920 px](desktop-prepare-1920-en.png) · [1024 px](desktop-prepare-1024-en.png) · [390 px](desktop-prepare-390-en.png) · [Czech custom-scale entry](desktop-prepare-cs.png)

### Find a tool

![Czech search also recognizes task terms and preserves the active workspace](desktop-tools-cs.png)

[English tool search](desktop-tools-en.png)

### Review and export

![Actual open-surface model with the Compare preview and quality evidence](desktop-review-en.png)

[Czech review](desktop-review-cs.png) · [STEP download confirmation in Czech](desktop-export-cs.png) · [Build](desktop-build-en.png) · [Visible retry after a test failure](desktop-retry-en.png)

The task panel scrolls independently and places quality evidence before the export controls. The download screenshot records the actual success message after saving the STEP artifact.

## Verification

| Check | Result |
| --- | --- |
| All frontend Node tests | 145 passed |
| Desktop/API, packaging/imports, CSP and photo-reason Python tests | 20 passed |
| PCVR source/scene/localization/performance contracts and Quest workspace API | 88 passed |
| Production C# guidance, locale and text-pagination harness | 131 assertions passed |
| Guided real-API browser and isolated locale scenarios | 9 unique scenarios passed across final focused runs |
| Existing browser regression selection | 29 unique scenarios passed, 2 explicit skips across final focused runs |
| TypeScript and browser JavaScript syntax | Passed |
| Ruff for changed Python tests | Passed |
| Development wheel using pinned uv | Built; all 35 browser assets matched source bytes |

The new Node coverage includes bilingual search, real prerequisite/stage rules, supported editing of derived models and five deferred-response cases for saved-item refresh. Existing preview-generation and selection-race tests remain in place.

The final guided selection ran eight scenarios successfully, with one native file-picker interception race in headless Playwright. The test now registers its chooser listener before navigation; it still requires Enter to open a real chooser and contains no timed wait or retry. The corrected scenario and the real reconstruction/export scenario then both passed. Production file-picker handling was unchanged.

The existing regression selection covers model editing and STEP geometry, multiscan registration, cleanup and undo, source-hash preservation, backup, constraints, frames, photo annotations, pose approval, saved-state restoration and reference comparison. Its two skips are the unavailable smart reconstruction runtime and the missing optional Fandisk fixture. Text expectations and disclosure navigation were updated to the new interface; functional and approval assertions were retained. Region selection now starts inside the rounded canvas, and photo scenarios wait for the actual completion of scan loading and annotation saving.

### Browser scope

`tests/test_guided_studio_browser.py` starts the real local server with a new workspace per scenario. It covers:

1. English first use, a live Czech switch, preserved input and persisted preference.
2. Real project/scan upload and custom scale confirmation without an implicit reconstruction request.
3. Visible failure and intentional retry, without duplicate submissions. **This scenario alone injects a test HTTP 503 for job creation.**
4. Tool-finder keyboard behavior, unavailable reasons, navigation and focus. Opening Terminal does not connect it or send an API mutation.
5. English/Czech tool searches, real advanced controls, preserved entered calibration/CAD definitions, source-panel refresh and keyboard photo import.
6. Stage navigation, settings return, collapsed sources and 1920/1366/1024/390 px layouts.
7. Actual CPU reconstruction of an open mesh, honest quality restrictions, preview modes and captions, a real STEP download, saved-model reopen and clearing stale geometry on a new project.

The two scenarios in `tests/test_i18n_browser.py` use isolated DOM fixtures to verify locale changes without losing node identity, focus, values or event handlers. They are not end-to-end reconstruction tests.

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
  tests/test_guided_studio_browser.py tests/test_i18n_browser.py

dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj \
  --configuration Release
```

The browser runs used Chromium through `SCAN2CAD_BROWSER_EXECUTABLE=/tmp/chromium`. Set that variable to the executable available in another environment. To regenerate these images intentionally, set `SCAN2CAD_UI_EVIDENCE_DIR=docs/evidence/professional-refinement-2026-11-29`. Normal test runs do not overwrite committed screenshots.

The wheel smoke used `uv==0.11.30` in an isolated source copy. Its temporary build metadata explicitly marked the source dirty and the build as a development packaging check. Every packaged browser asset was compared byte-for-byte with the reviewed source. No temporary metadata is added to this PR.

## Platform and CI limits

- No Unity Editor, Meta XR runtime, physical Quest or packaged Windows/Tauri runtime was available. The .NET harness compiles three pure production helpers with preference I/O substituted; it is not a Unity build. Source contracts and text pagination do not establish headset legibility, controller comfort or device performance.
- The remaining hardware steps are in [the PCVR acceptance checklist](../../../pcvr/README.md#verification-before-a-headset-release).
- Hosted GitHub Actions status is reported in the PR separately from local verification. A job that fails before running any steps is not evidence that its tests passed or failed.
- This phase changes presentation, navigation and UI interaction guards. It does not change reconstruction algorithms or certify model accuracy.
