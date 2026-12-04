import assert from "node:assert/strict";
import test from "node:test";
import { canVisitStage, deriveWorkflow, deriveWorkflowForScale, nextAction } from "../web/dist/app/workflow.mjs";

const project = { id: "project-1" };
const asset = { asset_id: "scan-1", source_kind: "ORIGINAL_RAW", calibrated: false };
const ready = () => ({ project, asset: { ...asset, calibrated: true }, cadReconstructionAvailable: true });

test("empty, selected and confirmed scans unlock only evidence-backed stages", () => {
  const empty = deriveWorkflow({ project });
  assert.equal(canVisitStage(empty, 1), true);
  const canVisitUnknownStage = canVisitStage as (workflow: typeof empty, stage: unknown) => boolean;
  for (const stage of [2, 3, 4, 0, 5, "2"]) assert.equal(canVisitUnknownStage(empty, stage), false);
  const selected = deriveWorkflow({ project, asset, cadReconstructionAvailable: true }, { scaleSelected: true });
  assert.equal(selected.canPrepare, true);
  assert.equal(selected.canBuild, false);
  assert.deepEqual(selected.completed, [true, false, false, false]);
  assert.equal(canVisitStage(selected, 3), false);
  assert.equal(deriveWorkflow(ready()).canBuild, true);
});

test("estimated units, derived input and pending alignment cannot start reconstruction", () => {
  assert.equal(deriveWorkflow({ project, asset }, { scaleSelected: true, estimatedScale: true }).canPrepare, false);
  assert.equal(deriveWorkflow({ ...ready(), asset: { ...asset, calibrated: true, source_kind: "DERIVED_CAD" } }).canBuild, false);
  const multiple = deriveWorkflow({ ...ready(), pendingMultiscanAssetIds: ["a", "b"] });
  assert.equal(multiple.canBuild, false);
  assert.equal(multiple.canPrepare, true);
  assert.equal(multiple.completed[1], false);
});

test("running and paused jobs retain recovery paths and prevent duplicate submissions", () => {
  for (const status of ["QUEUED", "RUNNING", "PAUSE_REQUESTED", "CANCEL_REQUESTED"] as const) {
    const flow = deriveWorkflow({ ...ready(), reconstructionJob: { status } });
    assert.equal(flow.canBuild, false);
    assert.equal(flow.canPrepare, false);
    assert.equal(nextAction(flow, 3).action, "wait");
  }
  for (const status of ["PAUSED", "INTERRUPTED"] as const) {
    const flow = deriveWorkflow({ ...ready(), reconstructionJob: { status } });
    assert.equal(flow.canBuild, false);
    assert.equal(nextAction(flow, 3).action, "resume");
  }
  for (const status of ["FAILED_TERMINAL", "CANCELLED"] as const) {
    const flow = deriveWorkflow({ ...ready(), reconstructionJob: { status } });
    assert.equal(flow.canBuild, true);
    assert.equal(nextAction(flow, 3).key, "workflow.retry");
    if (status === "CANCELLED") assert.equal(flow.failed, true);
  }
});

test("completion is not inferred from stage visits or merely having a candidate", () => {
  const candidate = { candidate_id: "candidate-1", result_assessment: { user_confirmed: false } };
  const flow = deriveWorkflow({ ...ready(), candidate });
  assert.deepEqual(flow.completed, [true, true, true, false]);
  assert.equal(flow.recommendedStage, 4);
  const approved = deriveWorkflow({ ...ready(), candidate: { ...candidate, result_assessment: { user_confirmed: true } } });
  assert.equal(approved.completed[3], true);
});

test("unverified capability yields an actionable explanation rather than building", () => {
  for (const capability of [false, null] as const) {
    const flow = deriveWorkflow({ ...ready(), cadReconstructionAvailable: capability });
    assert.equal(flow.canBuild, false);
    assert.equal(nextAction(flow, 3).action, "capability");
  }
});

test("scale form readiness requires a positive value, reference and visible selection", () => {
  const form = {
    value: "12.5",
    reference: " measured edge ",
    unitPresetSelected: true,
    customScaleVisible: false,
  };
  const rawScan = { project, asset, cadReconstructionAvailable: true };
  const selected = deriveWorkflowForScale(rawScan, form, () => false);
  assert.equal(selected.canPrepare, true);

  assert.equal(deriveWorkflowForScale(rawScan, { ...form, reference: " " }, () => false).canPrepare, false);
  assert.equal(deriveWorkflowForScale(rawScan, { ...form, value: "0" }, () => false).canPrepare, false);
  assert.equal(deriveWorkflowForScale(rawScan, { ...form, unitPresetSelected: false }, () => false).canPrepare, false);
  assert.equal(deriveWorkflowForScale(rawScan, { ...form, unitPresetSelected: false, customScaleVisible: true }, () => false).canPrepare, true);
  assert.equal(deriveWorkflowForScale(rawScan, form, () => true).canPrepare, false);
});
