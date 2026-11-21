# S2C-054 — Automatic section validation design

Status: **IMPLEMENTED — review-only geometric check**

## Goal

Compare the final reconstructed mesh with its scaled source mesh at deterministic cross-sections. Keep this a geometric fit check; it is not physical metrology or proof of unseen features.

## Behavior

- Apply to reconstruction paths whose input is an observed triangle mesh in millimeters. Point-cloud-derived surfaces stay `NOT_ASSESSED` until a section can be tied to the original observed points without treating generated triangles as independent source evidence.
- Select section planes in X, Y, and Z from fixed interior fractions of the source bounds. Skip source planes that are coplanar, ambiguous, or have no contour; require at least one usable plane per axis.
- Compare source contours to the exported candidate STL with the existing symmetric section-distance checker. Use the existing automatic planar fit tolerance as the allowed geometric deviation, and use the same value as section sample spacing. Record units, planes, per-plane results, and tolerance in `validation.json`.
- Aggregate `WITHIN_TOLERANCE` only when every required axis has a usable comparison and all comparisons pass. A measured deviation above tolerance or a missing candidate section is `INVALID`, shown as **Nevyhověl**. Ambiguous sections, insufficient usable axes, or a sample budget limit are `NOT_ASSESSED` / `REVIEW_REQUIRED`, shown as **Neověřeno**.
- Preserve generated files for inspection. Propagate the aggregate validation state to the shared reconstruction assessment so an unverified or failed section check cannot become a validated candidate.
- User-selected handling (2026-11-18): this check never approves a candidate for release. The candidate remains a review-only draft even when sections pass; explicit candidate approval is a separate action.

## Verification

Test a stepped source and its faithful reconstruction, then a candidate missing a step. Test ambiguity and no-usable-section behavior. Keep independent real-scan and CMM acceptance gates open.

## Limits

Finite sections can miss local defects between sampled planes. The report is sampled geometric evidence, never a completeness certificate or manufacturing tolerance.
