# Scan2CAD Product Improvement Implementation Plan

> **Archivní checklist z 8. 11. 2026.** Neodškrtnuté položky nejsou samy o sobě aktuální úkoly. Současný stav a priority jsou v [jednotném plánu dokončení](../../SCAN2CAD_COMPLETION_PLAN.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the full Scan2CAD application coherent for people and MCP agents, from scan intake through review and deliverables.

**Architecture:** Audit current product surfaces against the shared scan-to-CAD outcome. Improve one complete user-facing workflow at a time while retaining honest project, geometry, scale, revision, validation, and artifact state. Keep specialist capabilities available without making them prerequisites for the primary journey.

**Tech Stack:** Existing Python/FastAPI backend, SQLite project store, static JavaScript/HTML Studio, MCP server, pytest, and Computer Use browser validation.

**Spec:** `docs/SCAN2CAD_PRODUCT_SPEC.md`

## Global Constraints

- Never infer physical scale without explicit supporting evidence.
- Keep generated geometry labeled as a candidate until user acceptance.
- Ask one blocking question at a time and preserve project/asset/revision context.
- Keep user-facing Studio copy in clear Czech; do not show internal identifiers or prompt-like narration.
- Preserve existing dirty and untracked workspace files.
- Keep verification tied to actual browser behavior and candidate-bound artifacts.

## Review Focus

- Unsupported or ambiguous file formats and malformed scans.
- Unknown or conflicting units and stale project revisions.
- Reconstruction failure, invalid B-Rep, multiple solids, and missing artifacts.
- Interrupted uploads, reconnects, retry behavior, and recovery to the same project.
- Download integrity, MCP path safety, and misleading claims of validation or certainty.

## Workstreams

### 1. Product and interaction audit

- [ ] Inventory every Studio screen, primary action, advanced panel, status, project/candidate action, and export. Record first-time user choices and internal-sounding copy.
- [ ] Inventory API and MCP capabilities against actual Studio actions. Mark each as primary, advanced, agent-only, unavailable, or duplicate; verify source behavior before claims.
- [ ] Run a first-use browser and Computer Use walkthrough with a synthetic scan. Record actual stopping points, confusing choices, and recoverability gaps.
- [ ] Rank concrete gaps by user impact and evidence. Do not infer missing capability from labels or manifests alone.

### 2. Scan-first experience

- [ ] Add or update focused tests for the highest-impact UX problem before changing behavior.
- [ ] Simplify upload, automatic assessment, scale questions, progress, result, and downloads into one clear path.
- [ ] Keep optional design intent and technical controls secondary; expose them only when they help resolve a user decision.
- [ ] Verify unknown scale, supported units, invalid scan, upload failure, and retry/resume behavior in tests and the browser.

### 3. Candidate, project, and recovery quality

- [ ] Trace project and candidate lifecycle, revisions, validation, and artifacts end to end.
- [ ] Make candidate quality and validation statuses understandable without implying certification or production approval.
- [ ] Ensure errors preserve source scans and provide a concrete next action; ensure downloads match the displayed candidate and checksum.
- [ ] Verify project switching, stale revisions, repeat builds, and incomplete/corrupt artifacts.

### 4. MCP agent workflow

- [ ] Exercise `scan_to_cad` through MCP using a local synthetic scan, with scale unknown and then explicitly supplied.
- [ ] Verify question text and project/asset/revision context let an agent ask the user and resume without re-importing.
- [ ] Verify candidate persistence, independent validation, and exact artifact paths/checksums.
- [ ] Map remaining Studio actions to MCP. Add only missing agent-critical capabilities; document intentional UI-only and expert-only actions.

### 5. Whole-app refinement

- [ ] Review project views, 3D previews, measurements, CAD tuning, constraints, workflows, questions, and exports using the inventory from workstream 1.
- [ ] Improve specialist flows in separate, independently testable slices. Preserve power-user capability while making the default path legible.
- [ ] Remove or rewrite remaining prompt-like copy and expose consistent empty, loading, success, warning, and failure states.

### 6. Acceptance and continuation

- [ ] Run focused tests for each changed slice, then the relevant full suite.
- [ ] Run static and security checks for the changed surface.
- [ ] Retest scan upload through result and STEP download in a real browser with Computer Use.
- [ ] Retest the user-question/resume path and persisted artifact through MCP.
- [ ] Review remaining checklist items and keep the Hub goal active until every required item is verified or explicitly blocked/deferred with evidence.

### 7. Optional safe scan cleaning

- [ ] Trace scale provenance, registration, point-cloud transforms, candidate lineage, geometry validation, MCP authorization/revisions, and Studio preview behavior before implementation.
- [ ] Add fixture removal from a fixture-only scan plus the part scan that still contains it. Show alignment and point-removal preview; refuse low-confidence, scale-mismatched, weakly registered, or ambiguous proposals; mark occluded surfaces unknown.
- [ ] Add distinct mirror-plane completion and rotational-axis profile completion. Show confidence and require explicit confirmation of the plane/axis and asymmetry exclusions.
- [ ] Make the rotational axis editable as a line or four-sector cross gizmo. Place cross at scan center, compare four quadrants for approximate profile similarity, propose bounded translation/rotation, and let the user adjust before confirming. A strong sector point-count imbalance asks whether scanning is incomplete or asymmetry is intentional; auto-fit must also ask when it would hide a repair supported at the scan-center axis. Quadrants are geometry regions, not physical samples.
- [ ] Create immutable CAD candidates with parent lineage; preserve raw scans and earlier candidates. Show before/after, removed/added geometry, confidence, and unknown regions before confirmation. Render inferred points in orange and label them as estimates, never scanned data. Disable candidate creation when no supported rotational repair exists. Validate the B-Rep/STEP round trip before download.
- [ ] Add resumable, project/revision-bound MCP proposal, question, status, confirmation, validation, and artifact-path operations.
- [ ] Test success, ambiguity, scale mismatch, weak registration, occlusion, asymmetry exclusion, rollback, stale revisions, and MCP resume; verify complete paths in MCP and browser with Computer Use.
