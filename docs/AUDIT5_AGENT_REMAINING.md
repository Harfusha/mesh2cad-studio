# Scan2CAD Studio — audit 5 handoff for next development agent

**Updated:** 2026-11-15. **Baseline:** `66fb79c565b413bc11f8559dea1144646a9fa6ba`.
This document describes work **remaining after direct commits to `master`**, not a claim of a complete implementation or a passed build. Always inspect the actual latest HEAD and commit diffs before acting.

## Already changed in source; run tests before claiming VERIFIED

- S2C-501/527: pytest-testmon is opt-in, CI invokes `--no-testmon`.
- S2C-504: section distances now use exact AABB/BVH pruning; new long-segment tests. Benchmark and random oracle still require execution.
- S2C-505/533: explicit-only cKDTree cache with tensor-version key and estimated 256 MiB cap. Check `tensor.data`, GC and RAM accuracy.
- S2C-506/509: in-process VRAM leases are now atomically reserved and inputs validated. This is **not** a cross-process hard guarantee.
- S2C-507: main `get_torch_device()` observes `SCAN2CAD_FORCE_CPU`; extend to all GPU workers.
- S2C-510/511: llama.cpp inference refuses unverified or approximate model matches; test runtime digest, reload races and alias policy.
- S2C-513/514: Brown-Conrady camera correction uses camera intrinsics K; unsupported camera-center uncertainty in mm returns UNKNOWN/None.
- S2C-516/517/536: legacy v1 smoke receipts are rejected for offline E2E. User-set clean-VM flags are not independent attestations. Desktop lifecycle smoke cannot claim complete pass.
- S2C-502: installer acceptance script now exercises the existing REST API routes, isolated workspace and a labeled synthetic cube. **A real successful Windows E2E has not been demonstrated.**
- S2C-518–520/537: removed invented build SHA and unverified sidecar installer hash trust, distinguished physical measurement from formal certification.
- S2C-521/532: previously stored audit3 release report marked as HISTORICAL, not current.
- S2C-522: REST project create/list/get now delegate to ProjectService; service ID uses CSPRNG.
- S2C-523–525: CadService validates actual OCCT-imported geometry; MetrologyService/ScanService reject nonfinite/invalid inputs.
- S2C-531: validation train/holdout are measured against one frozen training-derived reference, pending real B-Rep oracle.
- S2C-528/535: README and AGENTS no longer claim unsupported Linux desktop or unverified zero outbound network traffic.

## P0 — complete before other work

1. **CI:** capture real runner/job logs and make Windows Python/Rust and Linux frontend checks green on exact HEAD. Prior jobs repeatedly reported `failure` with `steps:[]`; reason was not available. Check runner availability/settings before assuming code failures.
2. **Photo pose confirmation:** implement persisted immutable `PhotoPoseProposal`, explicit revision/SHA/user confirmation, use confirmed pose in `propose_project_photo_regions`, expose REST/MCP/UI action, stale-source invalidation. Current project flow re-estimates unconfirmed poses.
3. **Exact geometric metrology:** run BVH random/adversarial oracle, degenerate and zero-length segments, rotation/translation invariance and 10k×500 performance without sacrificing exactness.
4. **Windows E2E:** run actual NSIS/Tauri/WebView2 and frozen sidecar with a representative scan. Verify import -> calibration -> reconstruction -> candidate review -> valid closed-solid STEP download and independent readback, alongside OPEN_SURFACE negative case. Correct real defects encountered.
5. **GPU:** validate and stress cKDTree invalidation and concurrent leases. Extend advisory in-process VRAM accounting to cross-process workers and external AI runtimes or explicitly downgrade capability status.

## P1 — essential production closure

6. S2C-507/508: shared ComputeContext + GPU scheduler across RANSAC, normals, metrology and reconstruction; verify forced CPU and external-memory behavior.
7. S2C-510/511: exact runtime GGUF/digest identity and stability across requests.
8. S2C-512/513/514: persist per-photo K, distortion and source binding; calibrated camera poses and real uncertainty/UNKNOWN state.
9. S2C-515: bounded occlusion/visibility oracle, beyond coarse centroid grid.
10. S2C-516–521/532/537: signed release manifest and independently attested clean Windows VM, host vs desktop vs full E2E receipts with build/installer SHA binding. Keep formal certification distinct from 15 physical tests.
11. S2C-522/523/525/526/534: migrate scan/candidate/metrology REST, MCP and CLI paths to shared domain services, preserving CAS, SHA, event history, OPEN_SURFACE vs SOLID.
12. S2C-524/530/531: proper geometry reference from CAD/B-Rep, contour-only holdout and dimension-aware tolerance methodology.
13. S2C-533: immutable snapshot strategy and byte-accurate bounded LRU with memory stress.

## P2 — finish and verify product quality

14. S2C-528: clean Windows installation instructions; Linux source-only explicitly experimental until proven.
15. S2C-529: representative real/synthetic benchmark suite with accuracy, P50/P95, RSS/VRAM, CPU/GPU parity.
16. S2C-535: offline network trace incl. optional AI runtimes, privacy transparency.
17. S2C-538: three real workflows including parametric editable B-Rep, photographs + multiscan and external CAD verification.

## External blockers, never fake

- Independently measured physical/CMM reference corpus (the last published report said 0/15).
- Trusted clean Windows VM and signing/attestation infrastructure.
- Representative real Ferret scan and reference photos; real installed GPU/AI runtime for contention validation.
- External CAD readback of actual parametric solids.

## Minimum commands (Windows)

```powershell
uv sync --locked --extra test
uv run --locked pytest -q --no-testmon --junitxml=reports/junit.xml
cargo fmt --manifest-path src-tauri/Cargo.toml --all -- --check
cargo check --manifest-path src-tauri/Cargo.toml
```

Do not change failing test expectations merely to make CI pass. A code change is IMPLEMENTED_UNVERIFIED until tests are actually executed. Document each audit ID `S2C-501..538` with commit SHA, test evidence and status; if physical evidence is missing, use EXTERNAL_BLOCKED. No claim of RELEASED/certified without independent proof.
