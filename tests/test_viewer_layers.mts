import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type LayerName = "scan" | "cad" | "proposal" | "uncertainty" | "unknown" | "protected" | "axis";
type LayerRecord = Record<LayerName, boolean>;
type Control = {
  dataset: Record<string, string>;
  checked: boolean;
  disabled: boolean;
  attributes: Map<string, string>;
  setAttribute(name: string, value: string): void;
  removeAttribute(name: string): void;
};
interface ViewerLayersApi {
  choosePreviewMode(mode: unknown, scanAvailable: boolean, modelAvailable: boolean): { scan: boolean; cad: boolean } | null;
  syncLayerControls(options: {
    availability: LayerRecord;
    visibility: LayerRecord;
    layerControls: readonly Control[];
    previewModeControls: readonly Control[];
    fitViewButton: { disabled: boolean } | null;
    caliperButton: { disabled: boolean } | null;
    caliperMode: boolean;
    disableCaliperMode(): void;
    translate(key: string): string;
  }): void;
}
interface ViewerLayersContext extends vm.Context { Scan2CADViewerLayers?: ViewerLayersApi }

const context = {} as ViewerLayersContext;
context["globalThis"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/viewer-layers.js"), "utf8"), context);
const layers = context["Scan2CADViewerLayers"];
assert.ok(layers);

function control(data: Record<string, string> = {}): Control {
  const value: Control = {
    dataset: data,
    checked: false,
    disabled: false,
    attributes: new Map(),
    setAttribute(name, content) { value.attributes.set(name, content); },
    removeAttribute(name) { value.attributes.delete(name); },
  };
  return value;
}

test("preview mode requires the visible data and returns only layer visibility", () => {
  const scanMode = layers.choosePreviewMode("scan", true, false);
  const modelMode = layers.choosePreviewMode("model", false, true);
  const compareMode = layers.choosePreviewMode("compare", true, true);
  assert.deepEqual(scanMode && { scan: scanMode.scan, cad: scanMode.cad }, { scan: true, cad: false });
  assert.deepEqual(modelMode && { scan: modelMode.scan, cad: modelMode.cad }, { scan: false, cad: true });
  assert.deepEqual(compareMode && { scan: compareMode.scan, cad: compareMode.cad }, { scan: true, cad: true });
  assert.equal(layers.choosePreviewMode("compare", true, false), null);
  assert.equal(layers.choosePreviewMode("unknown", true, true), null);
});

test("layer controls reflect availability and force caliper off when no layer is measurable", () => {
  const availability: LayerRecord = { scan: false, cad: false, proposal: true, uncertainty: false, unknown: false, protected: false, axis: true };
  const visibility: LayerRecord = { scan: true, cad: true, proposal: false, uncertainty: true, unknown: true, protected: true, axis: false };
  const scan = control({ viewLayer: "scan" });
  const proposal = control({ viewLayer: "proposal" });
  const unsupported = control({ viewLayer: "unrecognized" });
  const scanMode = control({ viewMode: "scan" });
  const modelMode = control({ viewMode: "model" });
  const compareMode = control({ viewMode: "compare" });
  const fitViewButton = { disabled: true };
  const caliperButton = { disabled: false };
  let disabledCaliper = false;

  layers.syncLayerControls({
    availability,
    visibility,
    layerControls: [scan, proposal, unsupported],
    previewModeControls: [scanMode, modelMode, compareMode],
    fitViewButton,
    caliperButton,
    caliperMode: true,
    disableCaliperMode() { disabledCaliper = true; },
    translate: (key) => key,
  });

  assert.equal(scan.checked, true);
  assert.equal(scan.disabled, true);
  assert.equal(proposal.checked, false);
  assert.equal(proposal.disabled, false);
  assert.equal(unsupported.disabled, false);
  assert.equal(fitViewButton.disabled, true);
  assert.equal(caliperButton.disabled, true);
  assert.equal(disabledCaliper, true);
  assert.equal(scanMode.disabled, true);
  assert.equal(scanMode.attributes.get("title"), "viewer.needScanPreview");
  assert.equal(modelMode.disabled, true);
  assert.equal(compareMode.disabled, true);
  assert.equal(compareMode.attributes.get("aria-pressed"), "false");
});
