import assert from "node:assert/strict";
import test from "node:test";
import { updateCleaningMode } from "../web/dist/app/cleaning-mode.mjs";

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
