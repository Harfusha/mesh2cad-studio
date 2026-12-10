import assert from "node:assert/strict";
import test from "node:test";
import { createScanUploadProgress } from "../web/app/scan-upload-progress.mts";
import { createSingleScanUploadHandler } from "../web/app/scan-upload-workflow.mts";
import type { ScanFileUploadResult, ScanProject, ScanUploadFile } from "../web/app/scan-file-uploader.mts";

const file: ScanUploadFile = { name: "part.stl", size: 12, slice: () => new Blob(["scan"]) };
const result: ScanFileUploadResult = {
  asset: { asset_id: "asset-a", original_name: "part.stl", calibrated: false, revision: 1 }, metadataScaleDetected: false,
  previewBounds: null, previewUnits: null,
};

function harness(overrides: Partial<Parameters<typeof createSingleScanUploadHandler>[0]> = {}) {
  const events: string[] = [];
  const state: { generation: number; selection: number; projectId: string | null; assetId: string | null } = {
    generation: 0, selection: 2, projectId: "project-a", assetId: "asset-a",
  };
  const handler = createSingleScanUploadHandler({
    nextGeneration: () => ++state.generation,
    currentGeneration: () => state.generation,
    currentProjectId: () => state.projectId,
    projectSelectionGeneration: () => state.selection,
    currentAssetId: () => state.assetId,
    run: async (action, _isCurrent) => { await action(); },
    upload: async (_file, _isCurrent, _onProjectCreated) => { events.push("upload"); return result; },
    onProjectCreated: () => { events.push("created"); },
    start: () => { events.push("start"); },
    render: () => { events.push("render"); },
    clear: () => { events.push("clear"); },
    ...overrides,
  });
  return { events, state, handler };
}

test("current upload renders result then clears progress", async () => {
  const subject = harness();
  await subject.handler(file);
  assert.deepEqual(subject.events, ["start", "upload", "render", "clear"]);
});

test("newly created project refreshes the captured selection", async () => {
  const subject = harness({
    currentProjectId: () => subject.state.projectId,
    projectSelectionGeneration: () => subject.state.selection,
    upload: async (_file, isCurrent, onProjectCreated) => {
      const created: ScanProject = { id: "project-new", name: "New", revision: 0 };
      subject.state.projectId = created.id;
      subject.state.selection += 1;
      onProjectCreated(created);
      assert.equal(isCurrent(), true);
      return result;
    },
    onProjectCreated: project => subject.events.push(`created:${project.id}`),
  });
  subject.state.projectId = null;
  await subject.handler(file);
  assert.deepEqual(subject.events, ["start", "created:project-new", "render", "clear"]);
});

test("stale upload result does not render for a different selected asset", async () => {
  const subject = harness({
    upload: async () => { subject.state.assetId = "asset-b"; return result; },
  });
  await subject.handler(file);
  assert.deepEqual(subject.events, ["start", "clear"]);
});


test("only the current scan upload can hide its progress", () => {
  const element: Pick<HTMLElement, "hidden" | "dataset"> = { hidden: true, dataset: {} };
  const progress = createScanUploadProgress(() => element);
  progress.show(7);
  progress.show(8);

  progress.clear(7);
  assert.equal(element.hidden, false);
  assert.equal(progress.generation(), "8");

  progress.clear("8");
  assert.equal(element.hidden, true);
  assert.equal(progress.generation(), undefined);
});
