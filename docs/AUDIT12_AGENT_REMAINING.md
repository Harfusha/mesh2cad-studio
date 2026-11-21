# Scan2CAD Studio — Audit 12: conservative face coverage and bounded ROI work

> **Archivní auditní snímek.** Jeho next-agent checklist nepoužívej bez nové kontroly. Aktuální otevřené položky a priority jsou v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy níže zůstávají historické.

**Follow-up:** [AUDIT13_AGENT_REMAINING.md](./AUDIT13_AGENT_REMAINING.md) adds post-compute project CAS checks, chunked vertex projection and a Windows local CI reproduction script. See audit 13 before assigning new work.


**Date:** 2026-11-15  
**Base SHA:** `1972d744cdd35d59d8b4c4bd96dcc7473bc1cbf4` (audit 11).  
**Validation status:** `IMPLEMENTED_UNVERIFIED` (source committed; full pytest, Windows/E2E and physical CAD acceptance not run).  
This file extends `AUDIT11_AGENT_REMAINING.md`. Always work on the latest real master HEAD.

## Completed source changes

### AUD12-01 — do not certify a whole mesh face from a partial image/ROI footprint

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_topology_roi.py`.

**Bug:** The prior classifier marked a whole face in `visible_face_indices` when the face's centroid or two vertices intersected a photo polygon. The face could in fact lie substantially outside that region or outside the camera image. This confuses evidence about a *partial face* with evidence about its entire surface.

**Fix:**

- Compute `fully_in_image` per face in bounded batches. All three projected face vertices must lie inside normalized [0,1] image bounds before the face can be considered wholly observed.
- Compute `fully_in_roi` only if the photo polygon is convex and **all three** triangle vertices are inside it. For concave polygons, even three inside vertices can span the excluded region, so never automatically certify a full face.
- Keep the existing centroid-depth grid for approximate occlusion; reclassify any partial-footprint visible or occluded face as `ambiguous_face_indices`, not certain `visible_face_indices`/`occluded_face_indices`.
- Keep `mask_rle`, `mask_sha256` derived exclusively from the conservative full-face visible set. API reports `partial_roi_or_image_face_uncertain` and `roi_is_convex`.
- A previously expected visible sliver crossing a thin ROI is now *correctly uncertain*; corresponding regression was updated to reflect this safety requirement.

**New tests:** a face crossing the image edge (centroid in image), a face crossing the ROI boundary (centroid within ROI), a U-shaped concave polygon enclosing triangle vertices but not their interior, and a small face fully contained in a convex ROI that remains visible.

**Isolated numerical smoke:** NumPy verification confirmed the U polygon is nonconvex, all three triangle vertices fall inside it, but the triangle centroid is in the excluded notch; convex rectangle and wholly inside triangle case also passed. This is NOT a full project test run.

**Deliberate limitation:** This conservative full-face rule can produce large UNKNOWN regions (especially concave or curved annotated areas). It is not a replacement for clipped sub-face geometry and a true z-buffer. The final visible category remains an approximate depth-grid observation, not a metrology-grade proof.

### AUD12-02 — aggregate CPU budget for ROI polygon tests

Files: `scan2cad_recovery/photo_projection.py`, `tests/test_photo_topology_roi.py`.

- `_inside_polygon` evaluates one edge against face centroids and three face vertices. The worst case 2M triangles × 64 ROI × 128 polygon vertices × 4 = 65,536,000,000 edge tests, even if no triangle/polygon overlaps.
- New preflight budget `_MAX_ROI_POLYGON_EDGE_CHECKS=50_000_000` rejects excessive combinations before vertex projection or point-in-polygon passes.
- Response: `PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED`, `regions=[]`, `geometry_changed=False`, with estimated work and limit.
- Test constructs 100,000 faces and a valid 128-sided ROI (51.2M estimated checks), and ensures the expensive projector is never called.
- This is a deterministic resource ceiling, not a benchmark. A more precise batch/time budget and user controls should be measured on actual hardware.

### AUD12-03 — improve front-end explanation of unknown/budget states

Files: `web/app.js`, `tests/test_photo_pose_ui.py`.

- Czech explanations for near-plane clipping, RLE output limit, ROI intersection limit and aggregate ROI preflight budget.
- The UI surfaces `partial_roi_or_image_face_uncertain` and warns when a concave ROI causes conservative classification.
- Static JavaScript parser check completed on current source after this change; a real browser/WebView2 UI test has **not** run.

### AUD12-04 — remove dead pixel-grid pass

File: `scan2cad_recovery/photo_projection.py`.

- Removed an unused per-pixel `visible_count` array, an `np.add.at` scatter and a 3×3 neighborhood sum. No downstream classifier read the result.
- Preserve the required `z_min_neighborhood` depth grid.
- Verify outputs with the entire photo projection test suite and include RSS/latency comparison in benchmarks.

## Immediate P0 verification

1. **GitHub Actions:** latest previously verified audit-11 workflow `43740711556` ended failure in all three jobs, but the API exposed no job steps/logs. Determine whether repository billing/runner capacity/policy is blocking execution. This symptom does NOT prove the Python tests failed; do not change source merely to make statuses green.
2. Execute source tests on exact HEAD:
   - `uv sync --locked --extra test`
   - `uv run --locked pytest -q --no-testmon tests/test_photo_projection.py tests/test_photo_topology_roi.py tests/test_photo_pose_ui.py`
   - `uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml`
   - `node --check web/app.js`
   - `cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check`
   - `cargo check --manifest-path src-tauri/Cargo.toml`
3. Validate behavior on a real 1–2M-face scan, 64 complex photo annotations, and physically calibrated 2D↔3D ties. Ensure unknown surface classifications cannot enter downstream candidate reconstruction as verified geometry.
4. Implement *actual* homogeneous near-plane clipping, bounded per-triangle z-buffer visibility, triangle/ROI intersection geometry and occlusion oracle. Add independent image-depth/ray-ground-truth tests, including curved/concave masks, partial image boundaries, true hidden faces, coplanar overlaps and numerical tolerances.
5. End-to-end Windows 11 clean VM build / installed Tauri+WebView2+Python sidecar / offline constraints / scan→CAD→STEP / independent CAD B-Rep readback.
6. Independent physical CMM reference set with 15 genuine parts (previous last verified evidence: **0/15**) and pre-fit withheld test data; synthetic comparisons are not metrological validation.

## Next architectural P1

- Make ROI complexity predictable with streaming tiles, spatial indices or per-polygon candidate bounding-box culling *before* full point-in-polygon scans.
- Surface `UNKNOWN`/partially observed sub-faces explicitly in downstream API contracts and UI.
- Benchmark NumPy ROI and GPU kNN paths with P50/P95 and peak RAM/VRAM for actual scans.
- Exact cross-process GPU resource ownership and runtime model verification; per-photo lens intrinsics/distortion provenance and uncertainty.
- Signed release receipts, independent build/installer/VM attestations, harmonized REST/MCP/CLI domain services.

## Definition of Done

Each row of work must include the audit ID, source commit, executed command, artifact/log, tested operating system/hardware, and status `VERIFIED`, `IMPLEMENTED_UNVERIFIED`, `OPEN` or `EXTERNAL_BLOCKED`. No claim of release-readiness without actual CI, native Windows test, independent CAD validation and physical metrology.
