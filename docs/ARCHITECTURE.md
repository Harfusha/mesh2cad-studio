# Scan2CAD Studio — architecture

This document describes executable boundaries in `Harfusha/mesh2cad-studio`, reviewed against `9dcfd89e9aaa433d65576adea5b6d0635c099592` on 2026-12-01. Product requirements belong in the [product specification](SCAN2CAD_PRODUCT_SPEC.md); recorded verification belongs in [release evidence](RELEASE_EVIDENCE.md). Neither the presence of a module nor this source review establishes clean-machine, GPU, headset or physical-metrology acceptance.

Scan2CAD Studio turns scan evidence into reviewable CAD/surface candidates. It supports several representations and reconstruction paths. It does not promise that every arbitrary scan becomes a fully editable parametric solid.

## 1. Processes and interfaces

```mermaid
flowchart TD
    Browser["Browser Studio"] --> API["Python HTTP server"]
    Desktop["Tauri desktop shell"] --> API
    VR["Unity PCVR client"] --> API
    Agent["MCP client"] --> MCP["Python MCP process"]
    API --> Logic["Geometry and workflow code"]
    MCP --> Logic
    API --> Store["SQLite and project files"]
    MCP --> Store
    Logic --> CPU["CPU and native Rust geometry"]
    Logic --> CUDA["Optional CUDA operations"]
    Logic --> Models["Optional local AI runtimes"]
```

The diagram shows logical dependencies, not a promise that every computation runs in a separate process. HTTP background jobs, bounded subprocess workers and synchronous MCP calls coexist.

SMART reconstruction constructs and exports the OpenCASCADE solid and reopens the STEP file for validation in separate child processes. Each child enters the target directory itself and passes short filenames to OpenCASCADE so deeply nested Windows project paths work for both export and validation. In-flight HTTP job pause/cancel can stop those children; other stages retain safe-boundary handling. Targeted MCP lifecycle controls delegate to that API after verifying project ownership, so the API remains responsible for its worker and queue. STEP/STL publication uses a small recovery journal before replacing output files. The direct MCP SMART file tool fences simultaneous writes to the same output directory across processes; this is separate from project-workflow locks.

| Boundary | Current implementation | Responsibility |
|---|---|---|
| HTTP server | [`server.py`](../scan2cad_recovery/server.py), [`api.py`](../scan2cad_recovery/api.py) | Opens a retained socket on `127.0.0.1`; port `0` selects an available port. Serves Studio and project APIs. |
| HTTP route factories | [`routes/`](../scan2cad_recovery/routes/) | Project, scan, photo, AI, event, workflow and system routes using `ApiContext`. Many CAD/cleaning routes still live in `api.py`; the application is not fully split into router/service modules. |
| Shared services | [`services/`](../scan2cad_recovery/services/) | Project, scan, CAD, candidate-source and metrology operations used by callers. API and MCP also contain domain orchestration directly. |
| MCP process | [`mcp_server.py`](../scan2cad_recovery/mcp_server.py) | FastMCP tools call the same Python domain code and workspace store directly. MCP is not a proxy to a running HTTP server. |
| Browser UI | [`web/index.html`](../web/index.html), [`web/app.ts`](../web/app.ts), [`web/viewer.ts`](../web/viewer.ts), [`web/app/`](../web/app/) | Strict TypeScript application and viewer sources compile into ignored `web/dist/` assets; compiled rendering is separate from authoritative geometry. |
| Windows desktop | [`src-tauri/src/main.rs`](../src-tauri/src/main.rs), [`tauri.conf.json`](../src-tauri/tauri.conf.json) | Tauri **1.x** shell starts and verifies the packaged Python sidecar, waits for loopback readiness/health, and loads that server's Studio origin. |
| PCVR | [`pcvr/`](../pcvr/) and Python `quest_*` modules | Separate Unity/Meta Horizon Link client; accesses existing project/candidate/workflow APIs plus Quest capture and preview endpoints over local HTTP/WebSocket. See [PCVR documentation](../pcvr/README.md). |
| Native geometry | [`rust_geometry.py`](../scan2cad_recovery/rust_geometry.py), [`crates/scan2cad-geometry-core/`](../crates/scan2cad-geometry-core/) | In-process `ctypes` bridge to the Rust geometry DLL for selected hot paths. This is distinct from the Tauri shell. |

### Desktop and PCVR client boundary

Desktop and PCVR should present one project and reconstruction workflow through the shared Python API. The desktop client is the Tauri-hosted Studio; the PCVR client is Unity/C# and uses the same project, stage, candidate and workflow state, with VR capture and preview endpoints for device-specific operations. Keep rendering, input and spatial overlays native to each client. Keep stage names, readiness rules, candidate lineage and localized terminology coherent across the separate UI catalogs. This shares product behavior while fitting each device's interaction model.

The shared stage GET reads the latest project stage event through a partial
SQLite index. A successful POST acknowledges the transition it committed, even
if another client advances the shared stage before the response arrives. Project
store schema v3 adds the index during the normal migration and retains the
pre-upgrade database in the existing migration backup.

Browser UI source is TypeScript. `tsconfig.build.json` compiles the app entry and viewer helpers into JavaScript assets under ignored `web/dist/`; browsers and WebViews execute that output. Keep authored logic in `.ts`/`.mts` and update generated asset references through the build contract.

Studio and MCP share projects only when they use the same resolved data directory. [`data_paths.py`](../scan2cad_recovery/data_paths.py) handles explicit `--data-dir`, `SCAN2CAD_DATA_DIR`, and the per-user default. A shared source checkout alone does not select a shared workspace.
One HTTP server holds an OS lock on `.scan2cad-api.lock` during startup recovery and shutdown. A second HTTP server for the same workspace refuses startup with `API_WORKSPACE_ALREADY_RUNNING`. After forced termination, Windows may take time to release the byte range lock. MCP can still access that workspace directly. [Windows file locking reference](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex)

## 2. Data and geometry flow

### Intake, units and frames

Public project import accepts PLY, OBJ and STL. [`upload_guard.py`](../scan2cad_recovery/upload_guard.py) checks file type/signature, compressed input and bounded counts before expensive parsing. [`importers.py`](../scan2cad_recovery/importers.py) implements the parsers and deterministic sampling.

The upload endpoint streams the request to a private workspace stage. Validation, parsing, octree construction and publication run in a worker limited to one intake per server. Octree v2 stores float32 tile coordinates relative to the float64 `coordinate_origin` in its metadata; clients restore world coordinates by adding that origin. An early revision check avoids processing a queued stale upload. The publication transaction checks the revision again. The verified source is linked into the project on the same filesystem. An interrupted request body is discarded. When storage is exhausted, upload returns `INSUFFICIENT_STORAGE` (HTTP 507). On restart, [`upload_staging.py`](../scan2cad_recovery/upload_staging.py) reconciles unfinished stages under the workspace lock. It retains committed assets. For uncommitted imports it removes only the linked incoming file and restores the previous octree if publication had moved it.

The binary PLY exporter writes the header and contiguous little-endian coordinates separately. Its precision metadata uses the spacing between finite coordinates at the selected format's upper limit.

At the reviewed source revision the input file ceiling is **128 MiB**, the PLY/OBJ vertex/point ceiling is **500,000**, and the triangle ceiling is **2,000,000**. These are intake limits, not a claim that the UI draws every element or that every backend can process the maximum input within a fixed time. Preview and backend budgets are separate. Low-level parser helpers are not automatically supported public import formats.

Imported source coordinates are not silently treated as millimetres. The data model distinguishes `SCAN_RAW`, calibrated millimetres (`SCAN_CALIBRATED`), and a confirmed rigid part frame (`PART_LOCAL`). Scale and reference evidence are stored with the source asset. [`frame_registration.py`](../scan2cad_recovery/frame_registration.py) applies rigid transforms; registration is not a way to conceal a scale mismatch. Per-asset confirmed frame records are immutable; a different registration follows the explicit reimport path.

Multi-scan registration lives in [`multiscan_registration.py`](../scan2cad_recovery/multiscan_registration.py) and [`multiscan_workflow.py`](../scan2cad_recovery/multiscan_workflow.py). A proposal exposes alignment/overlap evidence and uncertainty; confirmation creates a derived observed-points source while preserving originals. Balanced sampling during confirmation uses each scan's quota and a shared float64 world-coordinate voxel grid, with Rust and a NumPy fallback. That merge is not itself a CAD candidate and does not fill unobserved surface.

### Reconstruction paths

The codebase contains both family-oriented reconstruction and general/adaptive processing. Keep their contracts distinct:

| Path | Main implementation | Result boundary |
|---|---|---|
| Family-oriented proposals and rebuilds | `geometry.py`, `sleeve_geometry.py`, `bracket_geometry.py`, `shaft_geometry.py`, `cad_worker.py` and shared contracts | Supported shapes/parameter sets have dedicated evidence and build rules. Parameter editing is limited to the families and operations supported by the selected tool. |
| General/smart reconstruction | `general_reconstruction.py`, `smart_cad_engine.py`, `universal_cad_reconstruction.py`, `reconstruction/` | Can preserve a mesh/open surface when evidence does not support a trustworthy solid. A successful file export is not a guarantee of analytic features or editable design intent. |
| Declarative CAD IR | [`cad_compiler.py`](../scan2cad_recovery/cad_compiler.py) | Validates CAD IR, parameters and feature dependencies, builds with CadQuery/OpenCASCADE and exports/validates the candidate. `CadCompiler.SUPPORTED_OPERATIONS` is the operation catalog. |
| Adaptive reconstruction | [`adaptive/pipeline.py`](../scan2cad_recovery/adaptive/pipeline.py), [`adaptive/workflow_service.py`](../scan2cad_recovery/adaptive/workflow_service.py) | Evaluates registered backends/candidates, records evidence and quality, asks for missing inputs, and resumes project-bound work. |

If the optional CadQuery or OpenCASCADE native library cannot be loaded during startup, the API still serves `/api/v1/version` with the affected CAD and smart reconstruction capabilities disabled.

The CAD IR compiler includes primitives, extrusions, revolve, hole patterns, rigid `TRANSFORM` features, Boolean operations, dress-up features, spline/torus operations and surface-backed operations. Rigid transforms use a finite 4×4 homogeneous matrix with an orthonormal, right-handed rotation. Adaptive CAD hypothesis scores compare a deterministic sample of up to 2,000 measured points bidirectionally with the tessellated B-Rep surface; RMS and worst-direction p95 guide candidate order, while independent validation remains the approval gate. Do not infer support from a handwritten operation count; the actual operation set is in the compiler. Raw Python execution through `cad_compile_script` is disabled; the MCP replacement is validated `cad_compile_ir`.

SMART reconstruction increases the detail of a rejected voxel reduction up to
80,000 faces. If the boundary or topology still differs, it tries CPU quadric
reduction once at 25,000 faces using the original vertices and faces. The
alternate candidate must pass the same mesh checks before B-Rep construction.
The validation report records the reduction backend and the original guard
that prompted the alternate attempt.

FreeCAD script export supports the terminal rigid transform of a supported single-body model. It validates the transform with the CAD IR compiler before emitting the rotation and translation.

[`adaptive/contracts.py`](../scan2cad_recovery/adaptive/contracts.py) distinguishes measured evidence (`RAW_MEASURED`, `REGISTERED_MEASURED`, `MULTIVIEW_TRIANGULATED`) from image constraints, AI priors, analytic inference, generated hypotheses and unknowns. Candidate representations include B-Rep solids/sheets, meshes, hybrid CAD/mesh, implicit surfaces and point clouds. They must retain their identity when ranked, validated and exported.

The adaptive pipeline registers surface, CAD, cleaning and photogrammetry backends, then uses [`BackendRegistry`](../scan2cad_recovery/adaptive/backends/registry.py) capability probes and resource estimates. Registration does not make a missing native extension or model weight available. Backend failures and unavailable capabilities must remain visible in the result/receipts rather than being described as successful use of the requested algorithm.

### Validation, review and exports

[`result_quality.py`](../scan2cad_recovery/result_quality.py) separates geometry quality from transfer/export success. The common assessment binds the source and candidate hashes, geometry state, validation state, STEP transport and user confirmation.

- `VALID_BREP` / `VALID` requires consistent solid/volume and STEP-roundtrip evidence.
- `OPEN_SURFACE` describes a surface with no valid solid claim. Tessellated AP242 STEP is a distinct surface representation.
- Unknown, inconsistent or failed metrics remain invalid/review-required; a positive-looking volume alone is not proof of a solid.
- `cad_confirm` approves the freshly validated, hash-bound B-Rep candidate after explicit user approval. It does not certify dimensional accuracy or manufacturing suitability.

Candidate artifacts may include `model.step`, `model.stl`, `model.cad.json`, `model.py`, `validation.json` and `lineage.json`, depending on the producing path. Do not assume every candidate contains a meaningful editable parameter tree or every export kind. DXF, drawings, bundles and metrology exports have candidate-specific prerequisites.

[`candidate_change.py`](../scan2cad_recovery/candidate_change.py) persists candidate-change proposals and binds preview/confirmation/rejection to the exact proposal and project revision. Accepted changes create a new candidate; prior source and candidate artifacts remain available. Viewer parameter selection is exposed only where the backend supplies an unambiguous binding, not for every visible triangle.

### Cleaning, photos and inference

Cleaning and symmetry use a proposal → review → confirmation flow. [`scan_cleaning.py`](../scan2cad_recovery/scan_cleaning.py), [`cleaning_proposal.py`](../scan2cad_recovery/cleaning_proposal.py) and MCP/API orchestration retain original data and reject stale confirmation hashes. Mirror-plane, mirror-cross and rotational proposals have different evidence requirements. An inferred repair is not relabelled as a measured surface; preview-only or unsupported results do not authorize candidate creation.

Photos are stored through [`reference_photos.py`](../scan2cad_recovery/reference_photos.py). Annotations and scan-photo correspondences feed the explicit camera-pose review in [`photo_pose_review.py`](../scan2cad_recovery/photo_pose_review.py). Projection requires a matching confirmed pose and current inputs. It labels approximate observed/occluded/unknown regions and does not alter geometry or infer physical scale from a photograph.

## 3. Execution, resources and continuation

HTTP reconstruction and adaptive jobs can run in background threads, with persisted workflow state and bounded status/preview payloads. Specific CAD/analysis/compiler operations use subprocess workers and configured time/memory limits. Other Python and native calls execute in-process. There is no universal “every expensive operation is isolated” rule or one fixed 35-second timeout across all paths.

[`worker_environment.py`](../scan2cad_recovery/worker_environment.py), [`process_isolation.py`](../scan2cad_recovery/process_isolation.py) and [`job_objects.py`](../scan2cad_recovery/job_objects.py) provide worker environment/process support where called. Windows Job Objects and Tauri's sidecar lifecycle are platform-specific; the existence of those helpers does not establish clean shutdown on every runtime path.

[`reconstruction_checkpoints.py`](../scan2cad_recovery/reconstruction_checkpoints.py) and the adaptive workflow service bind resumable state to inputs and pipeline identity. Candidate reuse also verifies input and geometry identities and the published artifacts. HTTP adaptive dispatch can run asynchronously; the corresponding MCP adaptive calls use synchronous execution. Both expose the stored resume result after the worker determines whether it reused a verified candidate, restored a compatible checkpoint, or restarted from the source. Generic MCP `workflow_resume` changes the state of supported guided records. `adaptive_workflow_resume` invokes the adaptive worker.

The acceleration layers are separate:

- CadQuery/OpenCASCADE geometry is CPU work.
- Selected point-cloud, registration, distance and reconstruction operations can use PyTorch/CUDA, subject to [`gpu_runtime.py`](../scan2cad_recovery/gpu_runtime.py) and [`gpu_scheduler.py`](../scan2cad_recovery/gpu_scheduler.py).
- `rust_geometry.py` loads the Windows geometry DLL through `ctypes`. Selected functions have Python/NumPy alternatives when the native capability is unavailable. CPU mesh clustering uses the optional Rust kernel to group signed voxel keys in the same lexicographic order as NumPy, including the IDs that keep protected boundary vertices separate. The voxel-cluster candidate check uses the source boundary edges already identified during clustering and independently extracts the candidate's boundary for exact coordinate comparison. Centroids and face order use the existing calculations. The native loader targets Windows.
- Measured evidence voxel accumulation uses float64 for the running centroid and variance. The Rust kernels keep points in input order within each voxel. Dense follow-up observations can update existing voxel statistics in batches while retaining first-seen order and provenance. The sequential float64 path handles sparse updates, sample-specific normals or covariance, and free-space conflicts.
- Backend-specific capability/resource reports decide whether an operation can use a CPU alternative or must report unavailability. GPU support is not a blanket claim that every path is accelerated or has an equivalent fallback.

Local AI runs through [`model_manager.py`](../scan2cad_recovery/model_manager.py) and the adaptive decision client. Ollama/llama.cpp profiles, installed model identity and successful inference are separate states. The adaptive tabular predictor uses versioned Ridge weights or cold-start priors. See [local AI runtimes and profiles](OFFLINE_MODELS_MANIFEST.md).

## 4. Persistence and upgrades

[`Store`](../scan2cad_recovery/store.py) owns `project.sqlite` and project files under `project_files/<project_id>/`. The database uses WAL, foreign keys and transactional revision checks. Mutating routes/tools whose schemas carry `expected_revision` check it against the current project; callers must consume the returned revision before their next dependent change. Some lower-level tools obtain the current revision internally, so do not assume every tool has an identical signature.

Stored file paths use the [`artifact registry`](../scan2cad_recovery/artifact_registry.py), generated IDs, confined path handling and size/hash checks. Publication writes and syncs a same-filesystem temporary file, then links to a unique final path without overwriting it. Database events record operations; filesystem integrity checks verify the files referenced by that state.

Database schema version, backup format, package version and release-manifest schema are different values. `Store` rejects a nonempty older schema with `DATABASE_SCHEMA_MIGRATION_REQUIRED`; normal startup does not silently migrate it. The explicit one-time upgrade is [`scripts/migrate_project_store.py`](../scripts/migrate_project_store.py), which takes a pre-migration database snapshot. Newer unsupported schemas are refused.

[`workspace_backup.py`](../scan2cad_recovery/workspace_backup.py) uses SQLite's backup API, a referenced-file manifest and SHA-256 verification. The current accepted archive formats are **`S2C-WORKSPACE/2`** and encrypted **`S2C-WORKSPACE/2-ENC`** with manifest schema 2. V1 archives are not accepted by the current verifier/restore path. Encryption is chunked authenticated AES-GCM; it is not an archive signature or proof of origin.

For a consistent operational backup/restore, follow the [backup and recovery instructions](TROUBLESHOOTING_AND_FAQ.md), stop writers as instructed, verify the archive and restore into a new, non-existing destination directory. A candidate export bundle does not back up the whole workspace. [`audit.py`](../scan2cad_recovery/audit.py) checks database/filesystem integrity; orphan collection has a separate explicit apply operation.

## 5. UI, PCVR and network boundaries

Studio is a local HTML interface with TypeScript build/type-check support. Its current guided journey is **Add scans → Prepare → Build → Review & export**, with a project library and secondary tools. English is the default and Czech is selectable through the localization modules in `web/app/`. Viewer transforms and sampled preview geometry must not be treated as changes to source coordinates or calibrated measurements.

The PCVR client remains a separate Unity application, not a browser page in VR or a standalone Quest APK delivered by the Windows build. The Tauri desktop can launch an optionally bundled Windows companion, passing its existing loopback backend URL and session token; it does not start a second backend. A complete selected project/asset/revision may be preselected in VR. Desktop close and backend restart stop the managed companion. Build the Windows player separately; the installer includes `dist/pcvr/` only when that complete distribution is present. It reuses project data and exposes the supported inspection/capture/workflow actions documented in [Quest PCVR realtime](QUEST_PCVR_REALTIME.md). Python `quest_workspace_api.py` provides preview/navigation and specific calibration/environment helpers; `quest_live.py` accepts bounded stereo evidence and emits review-only guidance/points. Inspection-root manipulation remains distinct from capture registration. Physical camera availability, tracking and headset behavior require the [PCVR acceptance procedure](QUEST_PCVR_ACCEPTANCE.md).

The HTTP server binds to literal loopback. Its API uses bearer or session-cookie authentication, Host/Origin checks and a local Studio bootstrap cookie. The optional ConPTY terminal is disabled unless explicitly enabled at launch. Public health/version/manifest routes are distinct from authenticated project operations. Source entry points are [`server.py`](../scan2cad_recovery/server.py), [`api.py`](../scan2cad_recovery/api.py) and [`routes/system.py`](../scan2cad_recovery/routes/system.py). [`workflow_cli.py`](../scan2cad_recovery/workflow_cli.py) is an authenticated loopback client for the existing REST lifecycle controls; it does not own or run the worker.

[`network_policy.py`](../scan2cad_recovery/network_policy.py) supplies local URL checks, redirect checks, offline-environment helpers and a scoped socket guard. Selected model/other callers use these helpers; they are not an operating-system egress firewall and do not certify third-party runtime behavior. Explicit local-network use and installation/provisioning are separate from the default loopback model policy.

For the current HTTP contract, inspect the running server's `/openapi.json` and route definitions. [`contracts/openapi_generated.json`](../contracts/openapi_generated.json) is a generated snapshot; regenerate it when intentionally changing the API contract. Do not maintain handwritten endpoint totals in prose. The [MCP reference](MCP_CAPABILITY_MATRIX.md) inventories the actual tool registrations and explains the interface gaps.

## 6. Packaging, identity and evidence

[`pyproject.toml`](../pyproject.toml) allows Python 3.11+ at package level, but the current `uv` lock environment is Windows x64 / Python **3.11** with `uv` **0.11.30**. This is the reproducible release target. The packaged desktop is Tauri 1.x with a Python sidecar and bundled web/native assets; the PCVR build is separate. See the [Windows guide](WINDOWS_CLEAN_INSTALL_GUIDE.md) and [installer architecture](MODULAR_INSTALLER_ARCHITECTURE.md) for exact commands and artifact layout.

[`release_manifest.py`](../scan2cad_recovery/release_manifest.py) separates product version (`1.0.0`), engine version (`0.6.0`), build identity, channel, product status, metrology status and installer hash. The default `beta` / `BETA_NON_CERTIFIED` label is not proof that release acceptance has passed. [`runtime_identity.py`](../scan2cad_recovery/runtime_identity.py) exposes comparable loaded-code/build identity so clients can detect a stale process.

[`release_gate.py`](../scan2cad_recovery/release_gate.py), acceptance validators and hash-bound receipts determine what was actually verified. A synthetic geometric test, native compilation, source-only smoke test, Windows clean install and physical/CMM acceptance are different evidence. Preserve that distinction in status reports; do not promote old test counts or “RELEASED” snapshots to current results.

Relevant regression areas include `tests/test_mcp_tool_contract.py`, `tests/test_adaptive_workflow_integration.py`, `tests/test_reconstruction_result_quality.py`, `tests/test_workspace_backup.py`, `tests/test_package_resources.py`, and the browser/PCVR suites. Their presence documents coverage intent; only a recorded run establishes a pass for a particular revision and environment. The [implementation status](IMPLEMENTATION_STATUS.md) links current interfaces and remaining evidence boundaries.
