# Scan2Cad MCP Capability Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split 87 registered MCP tools into capability modules while preserving each published name, schema, default and authorization boundary.

**Architecture:** Keep one FastMCP instance and `main()` in `mcp_server.py`. Move tool implementations into `mcp_tools/` registration modules that accept a shared `McpContext`. Move reusable candidate-to-scan operation into a domain service imported by API and MCP, eliminating API-to-MCP implementation coupling.

**Tech Stack:** Python 3.11, FastMCP, Pydantic, pytest.

**Spec:** `docs/SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md`

## Global Constraints

- Preserve dirty baseline and local data; no destructive git operation or commit.
- Preserve stdio/HTTP transport behavior, tool names, descriptions, arguments, JSON schemas and error codes.
- Continue to require explicit auth/consent, root confinement, revision CAS and hashed artifacts.
- No local AI Hub calls or fabricated receipts; it is unavailable in this session.

## Review Focus

- `tools/list` remains the same 87 unique tools and schema hashes.
- A tool invoked with no data dir still resolves the same default workspace.
- Path traversal, symlink, invalid content and missing consent remain fail-closed.
- Server import does not create a workspace or start a runtime.
- API and MCP candidate-to-scan paths produce identical derived asset lineage and hashes.

### Task 1: Capture MCP public contract

**Files:**
- Create: `tests/test_mcp_tool_contract.py`
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- Canonical tool contract: ordered `(name, inputSchema, description)` records produced by the current FastMCP registry.

- [ ] **Step 1:** Query current tool registry in-process and serialize sorted tool contract fixtures; assert 87 unique names and schemas.
- [ ] **Step 2:** Run against current server and confirm fixture matches.
- [ ] **Step 3:** Add representative invocation contract checks for `scan_import`, `cad_validate`, and `scan_to_cad`.

### Task 2: Extract shared candidate source service

**Files:**
- Create: `scan2cad_recovery/services/candidate_source_service.py`
- Modify: `scan2cad_recovery/api.py`
- Modify: `scan2cad_recovery/mcp_server.py`
- Test: `tests/test_api_flow.py`, `tests/test_mcp_server.py`

**Interfaces:**
- `candidate_to_scan(store: Store, project_id: str, candidate_id: str, expected_revision: int) -> dict[str, Any]`.

- [ ] **Step 1:** Add parity tests for source asset bytes, lineage, hash, and project revision from API and MCP calls.
- [ ] **Step 2:** Run the tests and confirm they fail because API imports the implementation from `mcp_server`.
- [ ] **Step 3:** Move logic to the service module; preserve errors and transactions; keep a narrow re-export only if repository callers require it.
- [ ] **Step 4:** Re-run API/MCP parity tests and the MCP contract snapshot.

### Task 3: Split tool registration by capability

**Files:**
- Create: `scan2cad_recovery/mcp_tools/context.py`
- Create: `scan2cad_recovery/mcp_tools/scans.py`
- Create: `scan2cad_recovery/mcp_tools/geometry.py`
- Create: `scan2cad_recovery/mcp_tools/cad.py`
- Create: `scan2cad_recovery/mcp_tools/workflows.py`
- Modify: `scan2cad_recovery/mcp_server.py`

**Interfaces:**
- `McpContext` owns the current store factory, data root resolver, project/path policy and shared candidate-source service; each module exports `register_tools(mcp: FastMCP, context: McpContext) -> None`.

- [ ] **Step 1:** Move scan, photo, frame and project tools to `scans.py`; geometry/metrology tools to `geometry.py`; CAD/constraint tools to `cad.py`; workflow/cleaning/AI tools to `workflows.py`.
- [ ] **Step 2:** Preserve typed argument declarations and decorator metadata; replace hidden module globals with explicit `McpContext`.
- [ ] **Step 3:** Register modules in one deterministic order from `mcp_server.py`.
- [ ] **Step 4:** Compare full registry contract and run `uv run --locked pytest -m unit tests/test_mcp_server.py tests/test_mcp_preview_payload.py tests/test_mcp_file_scope.py --no-testmon --tb=short -q`.

### Task 4: Integration and import-safety

**Files:**
- Test: `tests/test_mcp_server.py`, `tests/test_mcp_local_ai_tools.py`, `tests/test_cross_symmetry_mcp.py`.

- [ ] **Step 1:** Run MCP integration selections and a stdio initialize/list-tools/call/close session.
- [ ] **Step 2:** Verify importing `scan2cad_recovery.mcp_server` does not bind sockets or start CUDA/AI runtime.
- [ ] **Step 3:** Run the combined Python and E2E suite after the module split.

