# Scan2CAD product direction

## User outcome

A person provides a scan, answers only questions the system cannot resolve safely, reviews the generated CAD candidate, and downloads the model when satisfied. A coding agent can run the same core workflow through MCP and ask the user one focused question when required.

## Product principles

- Make the scan-first path obvious. Keep specialist controls out of the way until the user needs them.
- Make scan upload and candidate download native, keyboard-accessible controls with visible focus; retain drag-and-drop for upload.
- Analyze supported scan files automatically. Infer only facts supported by the scan, metadata, or explicit user input.
- Let users and MCP agents attach a bounded set of reference photographs to the same project. Show them in Studio; MCP agents can read one verified image at a time as image content and receive project-confined paths for local workflows. Photographs inform visual review but never calibrate scale.
- Never invent physical units, hidden geometry, design intent, dimensions, or confidence. Ask one concise blocking question at a time and resume the same project.
- Treat generated geometry as a candidate. Show useful validation evidence and clear review and download actions.
- Put STEP first. Keep ZIP and specialist exports secondary, with plain descriptions.
- Use consistent, polished Czech in Studio. Keep prompt-like copy and internal identifiers out of user-facing surfaces.
- Give agents one MCP entry point for import, assessment, clarification, candidate generation, validation, and artifact paths. Preserve expert tools for detailed workflows.
- Make progress, unknowns, errors, and recovery actions clear. Preserve project data and local workspace state.

## Acceptance

1. A first-time user can upload a supported scan by keyboard, click, or drag-and-drop; then review and download the candidate by keyboard or click without choosing an engine or technical tool.
2. Unknown scale is never guessed. Questions are narrow and keep project, asset, and revision context.
3. The primary flow returns an honest validated candidate and usable STEP artifact. Secondary exports remain understandable.
4. MCP supports the same project-bound workflow, including a user question and resumable answer.
5. Reference photos can be added, listed, and retrieved in Studio, REST, and MCP, with strict image validation, size limits, revision checks, idempotent retries, image content exposed to agents for visual review, and no scale calibration.
6. The primary flow is verified in a real browser with Computer Use. Tests and static checks cover changed behavior.
7. Fixture removal accepts a separate fixture scan and a part scan containing the fixture, registers them, previews the removal mask, blocks unsafe scale/alignment/overlap, and labels occluded surfaces unknown.
8. Symmetry repair separates reflection across a confirmed plane from profile completion around a confirmed axis. Auto-detection is advisory and reports confidence; intentional asymmetric details can be excluded. A strong point-count imbalance across the four sectors is uncertainty, even when normalized profile shapes look alike; ask whether that sector is an incomplete scan or an intentional asymmetry. If axis auto-fit would hide a repair supported at the scan-center axis, ask before accepting the adjusted axis.
9. The rotation-axis proposal is editable as a line or a four-sector cross gizmo. Cross mode starts at the scan center, compares the four quadrants for approximate profile similarity, and proposes a bounded translation or rotation. The user can adjust the gizmo and review the proposal before confirming it; the quadrants are geometry regions, not physical samples.
10. Both repairs show before/after, removals/additions, confidence, and unknown areas before confirmation. Inferred points are visibly overlaid in orange and labelled as estimates, never scanned data. If no supported rotational repair is found, keep the axis editable but disable candidate creation. Repairs create a new immutable candidate, preserve originals and older candidates, validate geometry, and expose STEP only after confirmation.
11. MCP supports both flows through proposal, one-question clarification/resume, status, confirmation, validation, and exact artifact paths under existing project authorization and revision checks.
12. Focused tests cover success, ambiguity, scale mismatch, weak alignment, occlusion, intentional asymmetry, and return to the prior candidate. Actual MCP and browser/Computer Use exercise the complete flows.
6. Existing workspace changes remain intact. No unsupported production, certification, or physical metrology claims appear.

## Scope

Audit the whole application, then close the highest-impact usability and reliability gaps in complete slices. Cover the main scan-to-CAD journey, project and candidate handling, specialist tools, exports, MCP integration, and failure recovery. Record intentional advanced-only or unavailable capabilities rather than hiding them behind unclear UI.

## Initial evidence

- Current branch: `master`, HEAD `a8f8657cefde506c0d9664aba51921f3e5cd591f`.
- Checkout is already dirty with 22 modified or untracked paths. Preserve that baseline.
- Existing Hub product plan has no tasks; the plan file is `.local-ai-hub/plans/plan_scan2cad-completion-2026-11.plan.json`.
- Existing primary web flow and `scan_to_cad` MCP tool exist. Their presence alone does not prove whole-app usability or full feature parity.
- Symmetry-axis interaction is a user-adjustable line or cross gizmo; cross mode compares four directions and offers an estimated correction. It is not four independently assumed measurements.

## Open audit questions

- Which specialist functions should remain in Studio, move under advanced controls, or be reachable only through MCP?
- Which supported scan types and reconstruction modes work reliably on the actual configured runtime?
- Which project, revision, validation, or artifact states are unclear or unrecoverable in the UI?

## Expanded completion requirements (2026-11-09)

Keep this section synchronized with the single current completion plan in `docs/SCAN2CAD_COMPLETION_PLAN.md`. The legacy Hub plan `plan_scan2cad-completion-2026-11` currently fails schema validation; do not treat its task statuses as current or edit its storage directly. Preserve the dirty checkout and all user data. Do not create another parallel plan or replace existing implementations wholesale.

### Ordered milestones

1. **Independent multi-scan import and registration.** Import 2–8 separate PLY, OBJ, or STL scans of the same object into one project. Preserve each exact source, ID, photo, and older candidate. Align with rigid transforms only. Never fit or hide scale. Use overlapping-pair registration so adjacent views can form a chain even when they do not all overlap the first scan. Report pair overlap, residuals, coverage, and heuristic confidence. Detect scale conflict, a different object, periodic or symmetric false matches, weak overlap, and ambiguous poses. Stop and ask one concrete question or allow a bounded manual correction. A confirmed merge is a new observed-points source; it is not a CAD candidate and does not fill missing surfaces.
2. **Coverage and unknown regions.** Show observed, missing, and occluded areas separately. Do not invent geometry for unseen or hidden regions without an independent scan or other adequate evidence.
3. **Candidate and iteration flow.** Generate a reviewable CAD candidate from registered observations through the existing reconstruction pipeline. Each repair or design edit creates a new candidate revision. Keep older candidates available and provide undo/rollback. Show before/after, uncertainty, and affected regions; require explicit confirmation. Validate B-Rep, solid count, and STEP before making the exact artifact path available. Label deviation as an estimate unless backed by a real calibrated measurement; never claim certification.
4. **Photographs and annotations.** Preserve originals. Offer reversible derived crops, segmentations, background removal, and light denoising. Allow view tags (front, back, side, top, bottom, detail) and region tags (hole, groove, lock, fixture). Link a photo region to scan geometry only when the correspondence is supported. A photo alone never establishes depth or scale.
5. **3D feedback.** Let a user select a point, brush, or rectangle by mouse and keyboard where practical, then attach a text correction bound to the current candidate revision. Persist it in the project and expose it through MCP. Convert feedback to a proposal; preview and confirm before creating the next candidate.
6. **Layered viewer.** Toggle raw scans, aligned scans, CAD, overlap, coverage, and unknown regions. Keep zoom and rotation. Support accessible selection and visible focus. Use clear Czech labels for beginners; put expert diagnostics under expandable help.
7. **Two separate heatmaps.** Candidate-to-scan deviation and symmetry comparison are distinct modes. Mirror-plane mode compares reflection pairs. Mirror-cross mode shows four quadrants and compares both perpendicular mirror planes. Rotational mode compares the profile around a confirmed axis. The user can move and rotate the line/cross; automatic axis detection is only a confidence-labelled proposal. Exclude intentional holes, grooves, locks, and other asymmetries. Show only observed deviation with a legend and units. Unobserved or occluded geometry is neutral `Neznámé`, never red error.
8. **Reversible scan cleaning.** Show raw/cleaned previews, proposed removals, and confidence before applying. Provide conservative outlier/noise filtering, uniform sampling, edge preservation, component separation, and part/fixture/background separation. Derive thresholds from point density and geometry; preserve thin edges and small features. Every result is a derived version; raw scan is immutable and undo is available.
9. **Optional local AI.** First inspect installed and permitted runtimes. Install or download nothing. Local AI may propose segmentation, features, symmetry, dimensions, design intent, or cleaning with rationale and confidence. It never supplies verified geometry by assertion. Deterministic geometry checks and STEP validation remain authoritative. Keep processing local under existing security rules.
10. **Secured MCP continuation.** Expose import, registration proposal, status, questions/answers, annotation, repair, confirmation, candidate validation, and exact output paths through the same project/revision-bound rules as Studio. Agents resume by workflow/question ID and expected revision. MCP never bypasses user confirmation.
11. **Real regression and unresolved validator conflict.** Preserve the existing 83,875,984-byte `Mesh_Project_20261108193219.stl` and its six reference photos as a single-scan regression dataset. Verify import integrity, photo use, first estimated candidate, intentional asymmetries, unknown areas, iterative edits, rollback, candidate validation, and STEP. Investigate why the attached MCP validator reported zero solids and positive volume for `cad-495b2253ece8434db61175f2` while differing from the source server. Do not promote that candidate until the discrepancy is resolved. Real multi-scan acceptance waits for the user's independent Creality Ferret scans.
12. **Evidence and release gate.** Test two- and three-view success, chain overlap, rigid registration without scale fitting, weak/ambiguous overlap, wrong object, scale conflict, periodic geometry, occlusion, intentional-asymmetry exclusions, unknown-versus-deviation heatmaps, reversible cleaning, revision-bound annotations, MCP resume, rollback, and validated STEP path. Exercise actual MCP stdio, browser, and Computer Use. Track each item as planned, implemented, verified, blocked, or awaiting user scans. Keep the overall goal open until all relevant gates pass.

### Current multi-scan slice status

- Implemented: project import of multiple independent scan files, conservative rigid registration proposal, resumable REST/MCP proposal status and explicit confirmation, registered observed-points PLY creation, original-source preservation, preview payload, and weak/scale/ambiguous fail-closed cases.
- Verified: focused synthetic registration/workflow tests, REST propose-preview-confirm, actual MCP stdio propose-status-confirm, Python compilation, and JavaScript syntax check.
- Not verified: browser/Computer Use review of the new wizard (Computer Use was stopped by Escape in the prior turn); real Ferret scans; end-to-end STEP creation from a merged scan; photo workflow against the real dataset; and the conflicting validator result.
- Current merge creates an observed-points source only. It does not claim a CAD candidate or fill unknown surfaces.
