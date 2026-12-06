import assert from "node:assert/strict";
import test from "node:test";
import { createCleaningAreaSelection, type CleaningAreaSelectionDependencies, type CleaningRegionStroke } from "../web/app/cleaning-area-selection.mts";

function harness(overrides: Partial<CleaningAreaSelectionDependencies> = {}) {
  const events: string[] = [];
  const state: {
    projectId: string | null;
    assetId: string;
    asset: { asset_id: string; calibrated: boolean } | null;
    generation: number;
    role: "remove" | "keep";
    strokes: Record<"remove" | "keep", CleaningRegionStroke[]>;
    select: ((points: [number, number, number][]) => void) | null;
    limit: number;
    mode: "rectangle" | "lasso" | null;
    failure: boolean;
  } = {
    projectId: "project-a", assetId: "asset-a", asset: { asset_id: "asset-a", calibrated: true },
    generation: 7, role: "remove", strokes: { remove: [], keep: [] }, select: null,
    limit: 0, mode: null, failure: false,
  };
  const dependencies: CleaningAreaSelectionDependencies = {
    projectId: () => state.projectId,
    assetId: () => state.assetId,
    asset: () => state.asset,
    isOriginalRawAsset: () => true,
    cleaningKind: () => "region",
    radius: () => 2,
    generation: () => state.generation,
    resetRegions: () => events.push("reset"),
    loadPreview: async () => { events.push("preview"); return {}; },
    role: () => state.role,
    strokes: role => state.strokes[role],
    startAreaSelection: (mode, callback, limit) => {
      state.mode = mode; state.select = callback; state.limit = limit; events.push("start"); return !state.failure;
    },
    rememberStep: () => events.push("remember"),
    invalidateReview: () => events.push("invalidate"),
    renderStrokes: () => events.push("render"),
    setStatus: render => events.push(`status:${render()}`),
    localizedError: render => new Error(render()),
    translate: key => key,
    scrollToViewport: () => events.push("scroll"),
    report: render => events.push(`report:${render()}`),
    ...overrides,
  };
  return { events, state, select: createCleaningAreaSelection(dependencies) };
}

test("area selection caps visible points and stores them in selected region role", async () => {
  const subject = harness();
  subject.state.strokes.keep = Array.from({ length: 31 }, () => ({ center: [0, 0, 0], radius: 1 }));
  subject.state.role = "keep";
  await subject.select("rectangle");
  assert.equal(subject.state.mode, "rectangle");
  assert.equal(subject.state.limit, 1);
  subject.state.select?.([[1, 2, 3], [4, 5, 6]]);
  assert.deepEqual(subject.state.strokes.keep.at(-1), { center: [1, 2, 3], radius: 2 });
  assert.equal(subject.state.strokes.keep.length, 32);
  assert.ok(subject.events.includes("remember"));
  assert.ok(subject.events.includes("invalidate"));
  assert.ok(subject.events.includes("render"));
});

test("empty selection reports status without changing region history", async () => {
  const subject = harness();
  await subject.select("lasso");
  subject.state.select?.([]);
  assert.deepEqual(subject.state.strokes.remove, []);
  assert.ok(subject.events.includes("status:app.startCleaningAreaSelection.no.visible.scan.points.were.inside.the.selection"));
  assert.ok(!subject.events.includes("remember"));
});

test("selection callback ignores changed project and rejects unavailable layers", async () => {
  const stale = harness();
  await stale.select("lasso");
  stale.state.projectId = "project-b";
  stale.state.select?.([[1, 2, 3]]);
  assert.deepEqual(stale.state.strokes.remove, []);

  const unavailable = harness({ startAreaSelection: () => false });
  await assert.rejects(unavailable.select("rectangle"), /scan.preview.is.unavailable/i);
});
