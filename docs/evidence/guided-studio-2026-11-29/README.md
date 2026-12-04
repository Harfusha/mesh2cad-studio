# Guided Studio redesign — verification and screenshots

This evidence accompanies [PR #3](https://github.com/Harfusha/mesh2cad-studio/pull/3)
and the [plan committed before implementation](https://github.com/Harfusha/mesh2cad-studio/blob/3d3105e48587472d38ddb6c67c6afc9be902bbc1/docs/superpowers/plans/2026-11-29-guided-studio-en-cs.md).
The desktop images below come from Chromium running the actual application and
local FastAPI/SQLite backend. They are not design mockups.

## What changed

The workspace now guides a user through **Add scans → Prepare → Build → Review &
export**. It keeps the object visible, places required decisions before optional
tools, explains missing prerequisites, and derives completion from saved state.
Preparing the scan saves its confirmed scale; building is a separate action.
Existing models reopen into review, and an existing project's saved items become
visible when it is opened from Projects.

English is the first-run language. Czech is an explicit, persistent preference.
Switching changes labels and guidance without replacing form controls, modifying
project data, losing a typed value or resetting a running job. Backend status and
reason codes supply localized primary guidance; original payloads remain under
technical details.

PCVR uses the same four-stage vocabulary in a runtime-generated task panel and
wrist menu. Navigation is bounded and prerequisite-aware. Physical units require
explicit selection and confirmation. UI clicks suppress competing paint,
measurement and direct-model input. The checked-in Unity scene uses this new
runtime interface; users do not need to regenerate a scene to obtain it.

## Desktop screenshots

All projects, filenames and geometry in these screenshots are synthetic test
data. Images are full-page captures; at 1366×768 the common unit selection,
Prepare action and primary STEP action are visible without scrolling the task
panel. The narrow layout uses vertical scrolling and has no page-wide horizontal
overflow.

| State | English | Czech |
| --- | --- | --- |
| Projects / first use | [Projects](desktop-projects-en.png) | [Projekty](desktop-projects-cs.png) |
| Prepare | [1366×768](desktop-prepare-1366-en.png) | [Custom measured reference](desktop-prepare-cs.png) |
| Ready to build | [Separate Build action](desktop-build-en.png) | Covered by live switch assertions |
| Review and export | [Real open-surface candidate](desktop-review-en.png) | [The same candidate after switching language](desktop-review-cs.png) |
| Failed request | [Visible recovery action](desktop-retry-en.png) | Covered by live switch assertions |
| Other widths | [1920](desktop-prepare-1920-en.png), [1024](desktop-prepare-1024-en.png), [390](desktop-prepare-390-en.png) | — |

### Projects

![English first-use screen](desktop-projects-en.png)

### Prepare

![Required unit choice and next action visible beside the scan](desktop-prepare-1366-en.png)

### Review in Czech

![Open surface remains explicitly unverified, with a labeled STEP download](desktop-review-cs.png)

## Browser scenarios and what was real

`tests/test_guided_studio_browser.py` starts the real local server with a fresh
temporary workspace for each scenario. It runs all normal browser modules,
including the viewer; it does not inject replacement application state.

| Scenario | Scope |
| --- | --- |
| English first use → Czech → reload | Real UI, locale storage and API; typed project name preserved. |
| Create project, upload scan, enter a physical reference, confirm scale | Real project, upload and calibration routes. The test reads the saved scale back from the API and verifies that Prepare sent no reconstruction request. |
| Build request fails → visible retry | Real project/upload/calibration. Only the reconstruction POST is intercepted with an explicit test 503. The test checks the retained stage, enabled retry, language switch and exact submission count. |
| Keyboard stages, Settings return, source panel and four widths | Real UI/API. Tests focus, state preservation, useful preview width, no horizontal overflow, and visible common Prepare controls at desktop widths. |
| Build → open-surface review → STEP download → saved model reopen | Real CPU reconstruction of a deliberately open triangle mesh, real validation and candidate storage, real STEP bytes and real saved-model loading. No job or candidate mocks. Both languages retain the open-surface warning and disallow solid approval / restricted measurement actions. |

`tests/test_i18n_browser.py` adds two isolated real-DOM cases for the locale
service. These use fixture markup, not the full application, and check element
identity, typed values, select values, focus, text selection, event listeners,
appended inputs and ownership of replaced markup.

## Automated results

Primary final validation was performed on Linux with Python 3.12, Chromium
158.0.8127.0 and .NET SDK 8.0.100. The browser executable was supplied through
`SCAN2CAD_BROWSER_EXECUTABLE`; this is also supported by the shared browser test
helper. Pytest was run without testmon selection and with explicit markers.

| Gate | Result |
| --- | --- |
| All frontend Node tests: `node --test tests/*.cjs` | **134 passed** |
| Desktop/API presentation, packaging manifest/imports, CSP and photo-pose reason codes | **20 passed** |
| PCVR source/scene/localization/performance contracts and Quest workspace API | **83 passed** |
| Guided real-API browser scenarios and locale DOM scenarios | **7 passed** |
| Existing browser regressions, across final focused runs | **29 passed, 2 skipped** |
| Compiled production C# readiness and locale harness | **72 assertions passed** |
| TypeScript: `npm run typecheck` | Passed |
| Syntax: every `.js` / `.mjs` under `web` | Passed |
| Repository Ruff undefined-name gate | Passed |
| Development wheel with the pinned uv version | Built; all **32** browser assets matched source bytes |

The Node suite includes ten deferred-response tests against the actual
application functions. Both successful and failed old preview requests are
prevented from changing the viewer, metrics, exports or stage after a project or
candidate switch. Saved-model selection invalidates a pending reconstruction's
automatic result selection.

The wheel smoke used `uv==0.11.30` and temporary, explicitly dirty development
build metadata tied to the baseline source revision. The release-generated
`scan2cad-build-metadata.json` is not present in a source snapshot; the smoke
fixture was removed after building. This verifies inclusion of the actual UI and
locale assets, not native Windows geometry or release provenance.

The existing browser regressions cover photo annotations/camera approval,
multiscan alignment, fixture cleanup, geometric approval restrictions,
parameter/face selection and rebuilding, project reopen, reference calibration,
frame/sleeve/design workflows, backup export, constraints/compiler and optional
AI controls. All 31 selected cases were accounted for. The two explicit skips
were the smart-engine solid STEP case (runtime unavailable) and the general
arbitrary-shape case (optional Fandisk fixture absent). The remaining tests
passed in their final focused reruns; the count does not describe a single
uninterrupted invocation of the entire repository suite.

Focused Python commands (run in the test environment):

```sh
python -m pytest -q --no-testmon -m 'unit or integration' \
  tests/test_guided_gui.py tests/test_studio_stage_api.py \
  tests/test_package_resources.py tests/test_studio_locale_packaging.py \
  tests/test_studio_csp_policy.py tests/test_photo_pose.py

python -m pytest -q --no-testmon -m 'unit or integration' \
  tests/test_pcvr_static_contracts.py tests/test_pcvr_guided_presentation.py \
  tests/test_pcvr_performance_contracts.py tests/test_quest_workspace.py

python -m pytest -q --no-testmon -m browser \
  tests/test_guided_studio_browser.py tests/test_i18n_browser.py

dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release
```

To intentionally regenerate this screenshot set, set
`SCAN2CAD_UI_EVIDENCE_DIR` to this directory while running the guided browser
file. Ordinary tests do not overwrite committed evidence. The older layout
regression captures go to pytest's temporary directory unless
`SCAN2CAD_LAYOUT_EVIDENCE_DIR` is explicitly set.

## Verification limits

- No Unity Editor, Meta XR runtime or physical Quest was available. Source/scene
  checks and the C# harness are not Unity compilation or headset acceptance. The
  harness compiles production `QuestGuidedWorkflow.cs` and `QuestUiText.cs` with
  only preference I/O substituted. Follow the hardware checklist in
  [pcvr/README.md](../../../pcvr/README.md#verification-before-a-headset-release).
- Native Windows/Tauri packaging, a headset's actual panel legibility, ray
  targeting, gaze behavior and physical capture remain to be exercised on the
  target system.
- The successful reconstruction browser fixture is an observed triangle mesh.
  Sparse point-cloud reconstruction can require optional surface reconstruction
  support or additional evidence; no result was fabricated to bypass that
  requirement. The UI's missing-evidence safeguards remain active.
- GitHub Actions is separate from these local results. Its actual status is
  recorded in the PR. A local pass does not claim a successful hosted run.
- This change does not certify geometric accuracy or turn an open surface into
  a verified closed solid.
