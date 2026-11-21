# Scan2CAD Studio — Audit 10 handoff

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Latest follow-up:** [AUDIT11_AGENT_REMAINING.md](./AUDIT11_AGENT_REMAINING.md) fixes a near-plane clipping regression introduced by the ROI chunking rewrite and caps pathological RLE face-mask serialization. It also records the first completed audit-10 CI run's inaccessible job logs.


Date: 2026-11-15
Base commit: 2089097f9cc61730ae49ccce6bb967cbe11975c4 (audit 9).
Status: IMPLEMENTED_UNVERIFIED pending actual Python/Rust/JavaScript full suite and Windows E2E.
This file adds to docs/AUDIT9_AGENT_REMAINING.md; always operate on latest master HEAD.

## Implemented this round

### S2C-515: Same-depth visibility conflicts

Files: scan2cad_recovery/photo_projection.py; tests/test_photo_topology_roi.py.

- _find_depth_ties now handles similar-depth distinct triangles within the same 16-pixel image tile as AMBIGUOUS, not definitely visible. Previously it handled only duplicate geometry.
- Uses NumPy lexsort + adjacent depth comparisons, with per-face tolerance; avoids quadratic brute force.
- Rejects invalid cell/tolerance/depth input.
- Tests cover same-depth distinct triangles, different tiles/depths, nonfinite tolerance.
- Conservative false-unknowns are possible for disjoint faces sharing one tile. Replace coarse grid with bounded triangle rasterization / z-buffer and near-plane clipping before claiming certain visibility.
- An isolated NumPy numerical smoke confirmed two same-tile near-depth faces become ambiguous while a third tile is not. Full integration tests not yet executed.

### S2C-503: Source-bound camera approval restoration

Files: scan2cad_recovery/photo_pose_review.py, web/app.js, tests/test_photo_projection.py, tests/test_photo_pose_ui.py.

- When both source selectors are absent, active_photo_pose_confirmation discovers the source asset and multiscan registration saved in the confirmed workflow. Source hash, pose fingerprint, project revision and photo identity are still revalidated server-side.
- Explicit caller-selected asset and registration remain strict: an old receipt cannot silently authorize another scan.
- UI restores source/registration selections only if they do not conflict with current explicit selections; this fixes multi-asset browser reload.
- Photo editor clears the old image when switching photos and validates both project and photo IDs on asynchronous image loads; restored approval status is not overwritten by generic status text.
- Added REST/Store autodiscovery tests, wrong-source refusal, UI contract guards. Real browser/WebView2 session replay and multiscan fixtures remain unverified.

### S2C-505/533: Self-kNN immutable snapshot

Files: scan2cad_recovery/gpu_pointcloud.py; tests/test_performance_and_scheduling.py.

- Cached kNN already hashes and builds its tree from one private source_snapshot. Self-kNN now uses that same snapshot for its query points; previously the query could remain a live NumPy view that changed after the tree was constructed.
- New deterministic regression test mutates original tensor via a hash hook. In-flight self-neighbor distances must remain zero; subsequent queries must observe changed SHA and rebuild.
- Independently supplied query/ref tensors still require ownership/synchronization against concurrent modification.

### S2C-418 numerical distance status

- Audit 9 direct Euclidean calculation correction retained. Isolated Python/PyTorch CPU test confirmed old false zero at 0.010009765625 mm and correct nonzero cdist result.
- GPU speed/parity benchmark remains OPEN.

## P0 blockers

1. GitHub Actions: prior run 43737176579 was queued with rust-check, python-windows and frontend jobs all still queued. Older failures had no steps/logs. Verify GitHub runners, billing/usage, workflow permissions and repository policy in GitHub UI. Do not assume test failures without runner output.
2. Run complete tests at exact HEAD and collect logs: uv sync --locked --extra test; uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml; node --check web/app.js; cargo fmt and cargo check for src-tauri.
3. Real photo + multiscan browser E2E: create calibrated assets, registration, photo annotations and camera approval; reload and ensure correct source restoration and rejection on stale revision.
4. Native clean Windows 11 installer E2E with sidecar, import, reconstruction, candidate review, STEP export and independent CAD B-Rep readback.
5. Independent physical metrology: 15 measured CMM samples (last verified 0/15) and pre-fit holdout split against real exported CAD.

## P1 backlog

- Bounded triangle-level raster occlusion oracle, homogeneous clipping and UNKNOWN handling.
- Measured P50/P95/RSS/VRAM for exact GPU distance and kNN cached snapshots.
- Cross-process VRAM coordination including external AI.
- Exact actual-model GGUF/digest identity; per-photo K and distortion calibration provenance.
- Unified scan/metrology/CAD domain services and signed independently attested release receipts.

## Acceptance rule

List for every item: audit ID, exact source commit SHA, executed test command, runner log / independent evidence, and status VERIFIED / IMPLEMENTED_UNVERIFIED / OPEN / EXTERNAL_BLOCKED. Static source checks, isolated numerical demonstrations and synthetic fixtures do not prove a release.
