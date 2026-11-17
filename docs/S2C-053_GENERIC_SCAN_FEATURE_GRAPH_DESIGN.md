# S2C-053: Generic scan feature graph

**Status:** Approved. Evidence graph, closed-cylinder proposals, and one evidence-bounded hollow-cylinder `CYLINDER → CUT` chain implemented; broader editable operation graph remains open.

## Current evidence

- `general_reconstruction.detect_geometric_primitives` detects measured planar and cylindrical patches and some hole candidates with fit confidence, uncertainty, support faces, and stable feature IDs.
- The arbitrary B-Rep reconstruction writes one `GENERAL_BREP_SOLID` or surface feature plus a source-bound primitive graph. Graph edges record shared triangle adjacency between detected planar/cylindrical patches.
- A fully covered, closed mesh with exactly one high-confidence cylindrical patch, two end planes, and no unsupported faces can also propose one unconfirmed `CYLINDER` operation. Its axis, origin, radius, height, support IDs, and fit tolerance come from measured mesh evidence. The operation compiler accepts arbitrary cylinder axes.
- A fully covered, closed mesh with exactly two high-confidence coaxial cylindrical patches, two end planes, and no unsupported faces can propose outer and inner `CYLINDER` operations followed by `CUT`. Both cylinders share measured end planes; the cut depends on both generated solids. The existing B-Rep remains the reconstruction result and fallback.
- `smart_cad_engine` stores `primitives_detected`, but its CAD IR has no editable feature graph.
- `cad_worker.build_general_arbitrary` compiles an explicitly supplied IR. The general CAD API route rejects bounding-box-only proposals with `GENERAL_ARBITRARY_REQUIRES_SCAN_RECONSTRUCTION`.
- `CadCompiler` already compiles explicit operation graphs, including extrusion, cylinder, revolve, hole pattern, cut, and union.

## Proposed design

Create one family-independent graph builder from scan-derived feature evidence. Reuse existing detectors, stable geometry IDs, and the existing IR schema; do not add a second operation language or per-family builder switch. The current implementation adds a source-hash-bound evidence graph and source-supported patch-adjacency edges. It proposes an editable cylinder operation only when its measured surface patches cover the closed source mesh; the existing B-Rep remains the result and fallback.

Emit family-independent editable nodes for the plan's sequence—sketch, extrude or revolve, hole or pocket, and fillet—only when the source contains sufficient observed geometry for that operation and its dependencies. Bind each node to the source hash and stable scan feature ID, plus support faces, measured parameters, fit confidence, and uncertainty. IDs must derive from source geometry, not list position. Require user confirmation before proposed values become locked design parameters.

Preserve unsupported or under-observed source geometry as the current B-Rep/tessellated result. Mark the graph partial and retain unknown regions; never infer hidden faces, nominal dimensions, operation order, or feature relationships from bounding boxes or model output alone. Compilation must fail closed when a proposed graph cannot reproduce the source within its recorded tolerance.

Use the same builder at the general reconstruction boundary so mesh-based and GPU primitive evidence share graph semantics. Keep existing API payloads and artifact names unless implementation evidence proves a contract change is necessary.

## Acceptance evidence

- Synthetic mesh tests: graph covers observed sketch→extrude/revolve→hole/pocket→fillet dependencies; graph is deterministic for identical source geometry; source-to-feature IDs survive ordering changes; supported observed features compile and round-trip; unsupported and uncertain regions remain unknown and cannot be promoted silently.
- Candidate tests: output IR remains hash-bound to the imported source and confirmation state; failed or partial graph does not replace the source or claim physical/metrological acceptance.
- Real Ferret scans, registered photos, and independent CMM data remain separate physical acceptance gates; synthetic tests cannot close them.

## Explicitly out of scope

- Automatically guessing a complete feature history for arbitrary geometry.
- Treating a tessellated/B-Rep fallback as a fully parametric model.
- Adding shape-family-specific routes or a downloadable sidecar PLY.
