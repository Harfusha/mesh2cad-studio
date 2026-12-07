import assert from "node:assert/strict";
import test from "node:test";
import { createStudioState } from "../web/app/studio-state.mts";
import { createStudioAssetSelector } from "../web/dist/app/asset-selection.mjs";

type FakeElement = {
  dataset: Record<string, string>;
  value: string;
  hidden: boolean;
  checked: boolean;
  text?: string;
  disabled?: boolean;
  classList: { remove(...tokens: string[]): void };
  setAttribute(name: string, value: string): void;
};

function makeElement(): FakeElement {
  return { dataset: {}, value: "stale", hidden: false, checked: true, classList: { remove() {} }, setAttribute() {} };
}

test("selecting an asset resets calibration UI while retaining its multiscan session", () => {
  const state = createStudioState();
  state.pendingMultiscanAssetIds = ["scan-a", "scan-b"];
  state.pendingMultiscanCalibratedIds = ["scan-a"];
  state.frame = { status: "REGISTERED", previous: true };
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let element = elements.get(id);
    if (!element) { element = makeElement(); elements.set(id, element); }
    return element;
  };
  const calls: string[] = [];
  const preset = { classList: { remove: (...tokens: string[]) => calls.push(`preset:${tokens.join(",")}`) }, setAttribute: () => calls.push("preset-attribute") };
  const document = { querySelectorAll: () => [preset] } as unknown as Document;
  const selector = createStudioAssetSelector({
    state,
    document,
    element: id => get(id) as unknown as HTMLElement,
    incrementSelectionGeneration: () => calls.push("generation"),
    resetCandidatePreview: () => calls.push("candidate-preview"),
    viewer: () => ({ clear: () => calls.push("viewer") }),
    clearDraft: () => calls.push("draft"),
    resetScaleCalculator: () => calls.push("scale-calculator"),
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: key => key,
    controls: () => calls.push("controls"),
    updateWizardRunAvailability: () => calls.push("availability"),
  });
  const asset = { asset_id: "scan-b", original_name: "part.ply", calibrated: true, source_kind: "ORIGINAL_RAW" };

  selector(asset);

  assert.equal(state.asset, asset);
  assert.equal(state.frame, null);
  assert.deepEqual(state.pendingMultiscanAssetIds, ["scan-a", "scan-b"]);
  assert.deepEqual(state.pendingMultiscanCalibratedIds, ["scan-a"]);
  assert.equal(get("editor-panel").dataset["pcvrAssetId"], "scan-b");
  assert.equal(get("wizard-scale-input").value, "");
  assert.equal(get("wizard-scale-reference").value, "");
  assert.equal(get("wizard-custom-scale-input").value, "");
  assert.equal(get("wizard-custom-scale-reference").value, "");
  assert.equal(get("wizard-custom-scale-panel").hidden, true);
  assert.equal(get("frame-confirm").checked, false);
  assert.equal(get("calibration-report").text, "app.selectAsset.scale.is.saved.in.the.project");
  assert.equal(get("asset").text, "part.ply");
  assert.deepEqual(calls, ["generation", "candidate-preview", "viewer", "draft", "preset:is-selected", "preset-attribute", "scale-calculator", "controls", "availability"]);
});
