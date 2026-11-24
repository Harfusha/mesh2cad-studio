# Scan2Cad Studio UI Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the 3,938-line Studio entry script into feature modules while keeping browser-visible behavior and accessibility stable.

**Architecture:** Keep `web/app.js` as the entry point. Add ESM modules with explicit dependency objects for projects/photos, scan wizard/multiscan, CAD/candidate review, copilot, terminal and cleaning. Keep the viewer's existing `window.scan2cadViewer` bridge as one documented integration boundary until its separate ESM conversion is independently verified.

**Tech Stack:** Vanilla JavaScript ES modules, Node test runner, Playwright, Chromium.

**Spec:** `docs/SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md`

## Global Constraints

- Preserve all existing HTML ids, endpoint paths, error text, CSP, keyboard flow, and ARIA state.
- No remote scripts/fonts/services; remain offline.
- No deletion of ignored local data or evidence.
- Keep page bootstrap and feature modules deterministic; prevent duplicate global bindings.

## Review Focus

- Reloading a saved project or opening a linked candidate still shows the right scan and warnings.
- Concurrent fetches from old project selection cannot overwrite current UI state.
- Browser keyboard navigation and upload dropzone remain accessible.
- Failed fetch/timeouts produce the same safe user messages and no half-updated state.
- WebGL viewer initializes once and clears stale overlays when switching assets.

### Task 1: Create explicit Studio context

**Files:**
- Create: `web/app/context.js`
- Modify: `web/app.js`
- Test: `tests/test_studio_copy.cjs`, `tests/test_viewer_unknown_regions.cjs`

**Interfaces:**
- `createStudioContext(document, window, fetchImpl = window.fetch.bind(window))` returns `{ $, api, report, state, updateRevision, revision, run }`.
- Context exposes one immutable dependency object; feature modules may not read other modules' private state.

- [ ] **Step 1:** Add tests for context state defaults, required-element lookup and authenticated API response handling; include timeouts, non-JSON errors and project switch abort.
- [ ] **Step 2:** Verify those tests fail before implementation.
- [ ] **Step 3:** Implement shared context with `AbortController` support while preserving bearer/cookie behavior and JSON error contract.
- [ ] **Step 4:** Run Node tests and `npm run typecheck` (if JS declarations are affected).

### Task 2: Extract feature registrations

**Files:**
- Create: `web/app/projects.js`
- Create: `web/app/wizard.js`
- Create: `web/app/candidate-review.js`
- Create: `web/app/copilot.js`
- Create: `web/app/cleaning.js`
- Create: `web/app/terminal.js`
- Modify: `web/app.js`
- Modify: `web/index.html`

**Interfaces:**
- Each module exports `register(context) -> void` and attaches handlers once to current DOM; no module reads a global mutable state other than the existing viewer bridge.

- [ ] **Step 1:** Extract project/asset/photo handlers into `projects.js`; preserve saved project and camera annotation flows.
- [ ] **Step 2:** Extract upload, scale, multiscan and result wizard into `wizard.js`.
- [ ] **Step 3:** Extract candidate/CAD drawing, download and metrology review into `candidate-review.js`.
- [ ] **Step 4:** Extract copilot, terminal, symmetry and cleaning review into their domain modules.
- [ ] **Step 5:** Keep `app.js` as bootstrap; register modules in a stable order matching existing initialization.

### Task 3: Behavior and accessibility verification

**Files:**
- Test: `tests/test_browser_gui.py`, `tests/test_general_browser_gui.py`, `tests/test_photo_annotation_api.py`, `tests/test_scan_cleaning.py`, frontend Node tests.

- [ ] **Step 1:** Add regression checks for duplicate event registration and stale project-generation response.
- [ ] **Step 2:** Run Node suite and all CI frontend JS syntax checks.
- [ ] **Step 3:** Run browser matrix with `SCAN2CAD_REQUIRE_BROWSER_E2E=1 uv run --locked pytest -m browser --no-testmon --tb=short -q`.
- [ ] **Step 4:** Compare screenshots/elements only for meaningful user-visible regressions; do not reformat CSS or alter copy during extraction.

