# S2C-051 — Mesh evidence for fillets and grooves

## Goal

Detect fillet and groove candidates on triangulated meshes. Preserve source mesh and hash. Emit evidence for review; never create or label a confirmed parametric CAD operation from this detector.

## Chosen approach

Use local mesh topology and curvature evidence. Candidate patches must connect supported neighboring surfaces and fit a consistent transition profile within the existing scan-derived tolerance. Distinguish an outward fillet from an inward groove only when neighboring support and profile orientation make the distinction unambiguous. Otherwise emit no candidate or mark it uncertain.

Typed `PROPOSED` fillet/groove evidence requires a watertight, consistently wound single-body mesh so signed volume can normalize global winding and establish the material side. Open or ambiguous meshes produce no typed proposal. Radius covariance is labeled as a mesh-fit heuristic, never as calibrated physical uncertainty.

Run detection on original faces. Planar aggregation must not remove transition facets before feature analysis. Reuse deterministic feature IDs and the existing geometry-evidence contract.

## Evidence contract

Each candidate carries feature ID, kind, status, supporting face indices, fitted dimensions, fit residual, fit tolerance, uncertainty, confidence, and an explicit confidence basis. Support indices must refer to the immutable input mesh. Insufficient coverage, conflicting supports, or residual above tolerance cannot produce PROPOSED.

Fillet and groove candidates remain inferred, review-only evidence. They do not alter the mesh, select a CAD operation, or count as physical validation. No point-cloud-only recognition is claimed in this stage.

## Expected changes

- Extend detect_geometric_primitives in general_reconstruction.py to produce fillets and grooves without changing existing plane, cylinder, circle, or hole output.
- Keep geometry_evidence.py responsible for validating and exposing the feature evidence; add no new public API field unless current serialization drops these entries.
- Add focused synthetic mesh tests in test_general_primitive_evidence.py for positive fillet/groove cases, faceted rounded corners, weak/partial support, false positives, residual limits, support indices, and deterministic IDs.
- Run the focused unit and reconstruction integration tests. Keep S2C-051 PARTIAL until broader shape families and real scans are verified.

## Acceptance

1. Existing primitive, hole, and feature-graph tests remain green.
2. Synthetic fillet and groove candidates expose traceable support, residual, uncertainty, and deterministic IDs.
3. Faceted plane patches are not mistaken for confirmed supports, and transition facets remain available to the detector.
4. Partial, ambiguous, or out-of-tolerance evidence cannot become PROPOSED.
5. Output remains review-only and source-bound; no geometry or candidate is silently changed.
