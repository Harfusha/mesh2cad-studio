# Unified Scan2CAD Studio and Strict Source Design

## Goal

Make Scan2CAD one coherent desktop/PCVR product, remove hand-authored JavaScript source in favor of strictly checked TypeScript, strengthen static checks and behavioral tests across the codebase, and optimize every viable runtime path with evidence.

## Current source boundaries

- The Tauri desktop shell starts a packaged Python service and serves the Studio UI.
- The Unity PCVR companion connects to that same local service and project data, but has its own interface and release path.
- At plan start, the web source had 32 JavaScript/MJS files and two TypeScript files. The repository also had 25 JavaScript test files and one JavaScript benchmark script. The first heatmap migration has since removed one UI JS file and one CJS test.
- The existing Rust/CUDA optimization plan already records measured candidates, parity and hardware limits. Continue that plan; do not infer benefit from language choice alone.

## Decisions

1. Treat desktop and PCVR as one Scan2CAD product with a shared project model, backend, authentication boundary, workflow contracts, release identity and coordinated lifecycle. Keep modality-specific shells: Tauri for desktop and Unity/OpenXR for Quest PCVR. The desktop shell should be the entry point for launching and observing the PCVR companion where packaging and target runtime allow it. Do not promise a standalone Quest APK.
2. Convert first-party browser UI, JavaScript tests and JavaScript tooling to TypeScript. TypeScript must type-check before build/test. Compiled JavaScript remains a required WebView/Node runtime artifact; generated output and third-party code do not count as authored JavaScript source.
3. Use the strongest practical static checks at each language boundary. Ratchet gradually while preserving clear runtime contracts and tests. Do not hide unsafe values behind ambient `any` declarations.
4. Evaluate Rust candidates through the existing exhaustive inventory, representative repeated benchmarks, output parity and end-to-end cost. Accept repeatable measurable gains, including small gains, only when they exceed timing noise and do not weaken behavior, portability or fallback safety. Reject or defer candidates without evidence.
5. Preserve source scans, physical calibration, candidate lineage, data integrity, public API contracts and working user changes throughout migration.

## Acceptance

- Desktop and PCVR behave as two modality-specific clients of one product: they use the same local project/backend identity and expose compatible workflow state; the desktop can launch and report the companion's lifecycle when supported.
- No first-party hand-authored `.js`, `.mjs` or `.cjs` source remains in the application, frontend tests or repository-owned frontend tooling. WebView/Node generated JavaScript is built from checked TypeScript.
- Strict TypeScript checks cover production modules, tests and tooling. CI runs type-check, tests, build, and emitted-asset/package consistency checks.
- Python, C# and Rust static checks cover the full maintained source scope at the strictest practical level; gaps and staged ratchets are explicit.
- Every production optimization candidate is benchmarked and checked for behavior parity, or has a documented evidence-based reason for rejection. Rust changes retain safe ABI checks and fallbacks where applicable.
- Product docs, development commands and release packaging describe the resulting architecture and distinguish automated checks from desktop/Quest hardware acceptance.

## Risks and boundaries

- TypeScript always emits JavaScript for the WebView. Eliminating JavaScript at runtime would require replacing the browser UI with a different native UI architecture and is outside this TypeScript migration.
- Unity/OpenXR hardware and lifecycle behavior cannot be established by static checks alone; real Link/headset acceptance remains a separate gate.
- Maximum strictness may expose existing typing gaps across many files. Introduce gates in reviewable batches without silently weakening checks.
