import assert from "node:assert/strict";
import test from "node:test";
import { createClearAsset, type ClearAssetState } from "../web/app/clear-asset.mts";

test("clear asset resets workspace state and UI in order", () => {
  const state: ClearAssetState = {
    frame: { status: "REGISTERED", id: "frame" },
    asset: { asset_id: "asset" },
    reconstructionJob: { id: "job" },
    reconstructionJobId: "job",
    reconstructionPrompt: "prompt",
    workflowBusy: true,
  };
  const effects: string[] = [];
  let assetMessage: (() => string) | undefined;
  const clearAsset = createClearAsset({
    state,
    resetCandidatePreview: () => effects.push("reset-preview"),
    clearViewer: () => effects.push("clear-viewer"),
    clearEditorAssetId: () => effects.push("clear-editor-asset-id"),
    updateAssetLabel: (message) => {
      effects.push("update-asset-label");
      assetMessage = message;
    },
    clearAssetList: () => effects.push("clear-asset-list"),
    clearDraft: () => effects.push("clear-draft"),
    unknownAssetMessage: () => "app.clearAsset.no.scan.selected.yet",
  });

  clearAsset();

  assert.deepEqual(state, {
    frame: null,
    asset: null,
    reconstructionJob: null,
    reconstructionJobId: null,
    reconstructionPrompt: null,
    workflowBusy: false,
  });
  assert.deepEqual(effects, [
    "reset-preview",
    "clear-viewer",
    "clear-editor-asset-id",
    "update-asset-label",
    "clear-asset-list",
    "clear-draft",
  ]);
  assert.equal(assetMessage?.(), "app.clearAsset.no.scan.selected.yet");
});
