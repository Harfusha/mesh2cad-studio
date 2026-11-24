# Organic scan benchmark bundle

Contains five Smithsonian natural-history scan meshes paired with 15 deterministic synthetic point clouds, plus nine genuine organic point-cloud captures from the LSU XYZ Cloud Forest Library. Point clouds span 9.18 million points total; the largest has 5.31 million points.

The 15 tiered clouds are synthetic partial-view samples from the Smithsonian meshes, not scanner captures. LSU inputs are real-world specimen captures: one terrestrial laser scan and eight mobile-image NeRF reconstructions. They contain diverse plants (fern, iris, maple, succulent, flowers, cactus, and a large sycamore). Source pages and hashes are in `SCAN_MANIFEST.json` and `ATTRIBUTION.json`.

The LSU point clouds have no matched ground-truth CAD mesh in this bundle, so use them for real-input/runtime stress and smoke coverage, not geometry accuracy scoring. Coordinate units are not verified. The Smithsonian paired reference meshes are all open surfaces; three conversions to millimeters are inferred, and Panulirus scale is unresolved.
