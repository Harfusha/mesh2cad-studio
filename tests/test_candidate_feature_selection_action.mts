import assert from "node:assert/strict";
import test from "node:test";
import {
  createCandidateFeatureSelectionAction,
  type CandidateFeatureSelectionDependencies,
  type CandidateFeatureBinding,
} from "../web/app/candidate-feature-selection-action.mts";

function fixture(overrides: Partial<CandidateFeatureSelectionDependencies> = {}) {
  const calls: string[] = [];
  let picker: ((binding: CandidateFeatureBinding) => boolean) | undefined;
  const dependencies: CandidateFeatureSelectionDependencies = {
    startCadFeatureSelection: callback => { picker = callback; calls.push("start"); return true; },
    input: key => key === "thickness" ? { focus: () => calls.push("focus") } : null,
    hasParameter: key => key === "thickness",
    selectFeature: featureId => calls.push(`feature:${featureId}`),
    setStatus: render => calls.push(`status:${render()}`),
    translate: (key, values) => `${key}:${values?.p1 ?? ""}:${values?.p2 ?? ""}:${values?.p3 ?? ""}`,
    parameterLabel: key => key === "thickness" ? "Thickness" : key,
    ...overrides,
  };
  return { action: createCandidateFeatureSelectionAction(dependencies), calls, picker: () => picker };
}

test("feature picker highlights the matching face and focuses its editable parameter", () => {
  const state = fixture();

  state.action();
  const pick = state.picker();
  assert.ok(pick);
  assert.equal(pick({ parameter_key: "thickness", feature_id: "face-3", source_kind: "SCAN_POINT", label: "Outer wall" }), false);

  assert.deepEqual(state.calls, [
    "start",
    "status:app.module.click.a.parametric.cad.face.or.a.matching:::",
    "feature:face-3",
    "status:app.module.selected.edits.parameter.enter.a.value.and.confirm:app.module.scan.region.corresponding.to.the.feature::::Outer wall:Thickness",
    "focus",
  ]);
});

test("feature picker refuses uneditable parameter and reports unavailable preview", () => {
  const missing = fixture();
  missing.action();
  assert.equal(missing.picker()?.({ parameter_key: "diameter", feature_id: "face-2", source_kind: "CAD_FACE", label: "Bore" }), false);
  assert.equal(missing.calls.includes("focus"), false);
  assert.equal(missing.calls.includes("feature:face-2"), false);

  const unavailable = fixture({ startCadFeatureSelection: () => false });
  unavailable.action();
  assert.deepEqual(unavailable.calls, ["status:app.module.this.preview.has.no.verified.link.between.the:::"]);
});
