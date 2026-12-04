import assert from "node:assert/strict";
import test from "node:test";
import { TOOL_CATALOG, searchTools, toolStage, toolUnavailableReason, type StudioTool, type ToolContext } from "../web/dist/app/tool-catalog.mjs";
import { deriveWorkflow } from "../web/dist/app/workflow.mjs";
import { messages } from "../web/dist/app/locales/tool-search.mjs";

const project = { id: "project-a" };
const scan = { asset_id: "scan-a", calibrated: false };
const model = { candidate_id: "model-a" };

function context(
  state: Parameters<typeof deriveWorkflow>[0] = {},
  stage = 1,
  extra: Partial<Omit<ToolContext, "workflow" | "stage">> = {},
): ToolContext {
  return {
    workflow: deriveWorkflow(state),
    stage,
    derived: state.asset?.source_kind === "DERIVED_CAD",
    hasPhotos: false,
    ...extra,
  };
}

function tool(id: string): StudioTool {
  const found = TOOL_CATALOG.find(item => item.id === id);
  assert.ok(found, `missing tool: ${id}`);
  return found;
}

test("all capability groups have translated navigation destinations in both languages", () => {
  assert.equal(new Set(TOOL_CATALOG.map(item => item.id)).size, TOOL_CATALOG.length);
  for (const group of ["project", "prepare", "build", "review", "settings"]) {
    assert.ok(TOOL_CATALOG.some(item => item.group === group));
  }
  for (const item of TOOL_CATALOG) {
    for (const locale of ["en", "cs"] as const) {
      assert.ok(messages[locale][item.key], `${locale}: ${item.key}`);
      assert.ok(messages[locale][`toolSearch.group.${item.group}`]);
    }
    assert.ok(item.target);
    assert.equal("action" in item, false, "Search destinations must not execute application operations");
  }
});

test("search finds English and Czech tasks regardless of displayed language or accents", () => {
  const ctx = context({ project, asset: scan });
  const queries = [
    ["měřítko", "units"], ["meritko", "units"], ["scale", "units"], ["podstavec", "cleaning"],
    ["lasso", "cleaning"], ["json", "definition"], ["zaloha", "backup"], ["dxf", "exportTools"],
  ] as const;
  for (const [query, id] of queries) {
    for (const locale of ["en", "cs"] as const) {
      const other = locale === "en" ? "cs" : "en";
      const found = searchTools(query, ctx, key => messages[locale][key] || key, key => messages[other][key] || key);
      assert.ok(found.some(item => item.tool.id === id), `${locale}: ${query} → ${id}`);
    }
  }
  assert.deepEqual(searchTools("nonexistent xyztool", ctx, key => messages.en[key] || key), []);
});

test("missing data explains unavailable tools without gating independent settings", () => {
  const empty = context();
  assert.equal(toolUnavailableReason(tool("units"), empty), "toolSearch.needProject");
  assert.equal(toolUnavailableReason(tool("backup"), empty), "");
  assert.equal(toolUnavailableReason(tool("terminal"), empty), "");
  const created = context({ project });
  assert.equal(toolUnavailableReason(tool("units"), created), "toolSearch.needScan");
  assert.equal(toolUnavailableReason(tool("build"), created), "toolSearch.needScan");
  assert.equal(toolUnavailableReason(tool("editModel"), created), "toolSearch.needModel");
  assert.equal(toolUnavailableReason(tool("photoAnnotations"), created), "toolSearch.needPhoto");
  assert.equal(toolUnavailableReason(tool("definition"), created), "");
  assert.equal(toolUnavailableReason(tool("constraints"), created), "");
});

test("stage choice respects readiness and keeps contextual tools reachable", () => {
  const selected = context({ project, asset: scan }, 2);
  assert.equal(toolUnavailableReason(tool("build"), selected), "workflow.needScale");
  assert.equal(toolStage(tool("build"), selected), null);
  assert.equal(toolStage(tool("units"), selected), 2);
  assert.equal(toolStage(tool("constraints"), selected), 1);
  const reviewing = context({ project, asset: { ...scan, calibrated: true }, candidate: model }, 4);
  assert.equal(toolStage(tool("constraints"), reviewing), 4);
  assert.equal(toolStage(tool("frame"), reviewing), 4);
  assert.equal(toolStage(tool("units"), reviewing), 2);
});

test("saved scans open source library without leaving the current stage", () => {
  const savedScans = tool("savedScans");
  const reviewing = context({ project, asset: { ...scan, calibrated: true }, candidate: model }, 4);
  assert.equal(toolStage(savedScans, reviewing), null);
  assert.equal(savedScans.sidebar, true);
  assert.equal(savedScans.target, "#wizard-saved-projects > summary");
});

test("measurement search explains unavailable preview while keeping layers reachable", () => {
  const loadingPreview = context({ project, asset: scan }, 2, { canMeasurePreview: false });
  assert.equal(toolUnavailableReason(tool("measure"), loadingPreview), "toolSearch.needVisiblePreview");
  assert.equal(toolUnavailableReason(tool("layers"), loadingPreview), "");
});

test("derived models retain supported editing while original-source tools remain restricted", () => {
  const derived = context({ project, asset: { ...scan, source_kind: "DERIVED_CAD", calibrated: true }, candidate: model }, 4);
  for (const id of ["units", "alignment", "shape", "frame"]) {
    assert.equal(toolUnavailableReason(tool(id), derived), "toolSearch.needOriginal");
  }
  assert.equal(toolUnavailableReason(tool("cleaning"), derived), "", "Manual cuts on derived models remain supported; individual modes own their restrictions");
  assert.equal(toolUnavailableReason(tool("export"), derived), "");
});

test("running and interrupted work remains reachable without allowing new builds", () => {
  for (const status of ["RUNNING", "PAUSED", "INTERRUPTED", "CANCEL_REQUESTED"]) {
    const ctx = context({ project, asset: { ...scan, calibrated: true }, reconstructionJob: { status } }, 2);
    assert.equal(ctx.workflow.canBuild, false);
    assert.equal(toolUnavailableReason(tool("build"), ctx), "");
    assert.equal(toolStage(tool("build"), ctx), 3);
  }
});
