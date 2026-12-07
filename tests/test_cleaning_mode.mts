import assert from "node:assert/strict";
import test from "node:test";
import { updateCleaningMode, updateCleaningSymmetryControls } from "../web/dist/app/cleaning-mode.mjs";

type FakeElement = { hidden: boolean; disabled: boolean; value: string; text?: string; querySelector(selector: string): FakeElement | null };

function createHarness(mode: string, calibrated: boolean) {
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let element = elements.get(id);
    if (!element) { element = { hidden: false, disabled: false, value: "", querySelector: () => null }; elements.set(id, element); }
    return element;
  };
  const removeRole = get("remove-role");
  get("cleaning-kind").value = mode;
  get("clean-region-role").value = "remove";
  get("clean-region-role").querySelector = selector => selector === 'option[value="remove"]' ? removeRole : null;
  const calls: string[] = [];
  updateCleaningMode({
    mode, calibrated, element: id => get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: key => key,
    applyCoordinateSpace: space => calls.push(`space:${space}`),
    renderRegionStrokes: () => calls.push("regions"),
    cleaningSymmetryChanged: () => calls.push("symmetry"),
    clearAxisGizmo: () => calls.push("clear-axis"),
  });
  return { get, calls };
}

test("outlier mode locks removal role and uses keep-only guidance", () => {
  const { get, calls } = createHarness("outlier", false);

  assert.equal(get("cleaning-fixture-fields").hidden, true);
  assert.equal(get("cleaning-region-fields").hidden, false);
  assert.equal(get("cleaning-outlier-fields").hidden, false);
  assert.equal(get("remove-role").hidden, true);
  assert.equal(get("clean-region-role").value, "keep");
  assert.equal(get("clean-region-mode-help").text, "app.cleaningModeChanged.use.the.keep.brush.to.mark.thin.features");
  assert.equal(get("cleaning-symmetry-fields").hidden, true);
  assert.deepEqual(calls, ["space:SOURCE_UNITS", "regions", "clear-axis"]);
});

test("symmetry mode reveals symmetry controls and updates symmetry setup", () => {
  const { get, calls } = createHarness("symmetry", true);

  assert.equal(get("cleaning-symmetry-fields").hidden, false);
  assert.equal(get("cleaning-region-fields").hidden, true);
  assert.deepEqual(calls, ["symmetry"]);
});

test("symmetry controls distinguish mirror plane, cross and rotational axis", () => {
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let element = elements.get(id);
    if (!element) { element = { hidden: false, disabled: false, value: "", querySelector: () => null }; elements.set(id, element); }
    return element;
  };
  const headings: string[] = [];
  const calls: string[] = [];
  const update = (mode: string) => updateCleaningSymmetryControls({
    mode, element: id => get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) headings.push(text()); },
    translate: key => key,
    updateAxisGizmoPreview: () => calls.push("update-axis"),
    clearAxisGizmo: () => calls.push("clear-axis"),
  });

  update("MIRROR_PLANE");
  assert.equal(get("clean-axis-controls").hidden, true);
  assert.equal(get("clean-plane-controls").hidden, false);
  assert.equal(get("clean-axis-gizmo").disabled, true);
  assert.equal(get("clean-axis-cross-view").hidden, true);
  assert.equal(get("clean-axis-line-view").hidden, true);

  update("MIRROR_CROSS");
  assert.equal(get("clean-axis-gizmo").disabled, true);
  assert.equal(get("clean-axis-cross-view").hidden, false);
  assert.equal(get("clean-axis-line-view").hidden, true);

  get("clean-axis-gizmo").value = "cross";
  update("ROTATIONAL_AXIS");
  assert.equal(get("clean-axis-gizmo").disabled, false);
  assert.equal(get("clean-axis-cross-view").hidden, false);
  assert.equal(get("clean-axis-line-view").hidden, true);
  get("clean-axis-gizmo").value = "line";
  update("ROTATIONAL_AXIS");
  assert.equal(get("clean-axis-cross-view").hidden, true);
  assert.equal(get("clean-axis-line-view").hidden, false);
  assert.deepEqual(headings, [
    "app.cleaningSymmetryChanged.adjust.axis.position.and.rotation",
    "app.cleaningSymmetryChanged.adjust.cross.position.and.rotation",
    "app.cleaningSymmetryChanged.adjust.axis.position.and.rotation",
    "app.cleaningSymmetryChanged.adjust.axis.position.and.rotation",
  ]);
  assert.deepEqual(calls, ["clear-axis", "update-axis", "update-axis", "update-axis"]);
});
