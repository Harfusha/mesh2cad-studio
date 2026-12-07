import assert from "node:assert/strict";
import test from "node:test";
import { invalidateCleaningReview, invalidateManualRegionReview } from "../web/dist/app/cleaning-review-invalidation.mjs";

type FakeElement = { hidden: boolean; disabled: boolean; checked: boolean; text?: string };

function createHarness(kind: string | null) {
  const workflow = kind ? { kind, status: "READY", mesh_review: { candidate: true } } : null;
  const state = { cleanWorkflow: workflow };
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let element = elements.get(id);
    if (!element) { element = { hidden: false, disabled: false, checked: true }; elements.set(id, element); }
    return element;
  };
  const calls: string[] = [];
  const invalidate = (options?: { keepPicker?: boolean }) => calls.push(`invalidate:${options?.keepPicker === true}`);
  return {
    workflow, state, get, calls,
    run(keepPicker = false) {
      invalidateManualRegionReview({
        state,
        element: id => get(id) as unknown as HTMLElement,
        bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
        translate: key => key,
        viewer: () => ({ cancelPointSelection: () => calls.push("cancel-point"), clearProposalPreview: () => calls.push("clear-preview") }),
        incrementGeneration: () => calls.push("generation"),
        invalidateCleaningReview: invalidate,
      }, { keepPicker });
    },
  };
}

test("manual region change invalidates mesh review and requires a fresh confirmation", () => {
  const harness = createHarness("MANUAL_FIXTURE_REGION");
  harness.run();
  assert.equal(harness.workflow?.mesh_review, null);
  assert.equal(harness.workflow?.status, "NEEDS_REVIEW");
  assert.equal(harness.get("clean-confirm").checked, false);
  assert.equal(harness.get("clean-confirm-faces").checked, false);
  assert.equal(harness.get("clean-accept").disabled, true);
  assert.equal(harness.get("clean-confirm-wrap").hidden, true);
  assert.equal(harness.get("clean-comparison").hidden, true);
  assert.equal(harness.get("clean-review").text, "app.invalidateManualRegionReview.selection.changed.preview.the.proposal.again.and.review");
  assert.deepEqual(harness.calls, ["generation", "cancel-point", "clear-preview"]);
});

test("non-manual workflow delegates invalidation and honors picker retention", () => {
  const harness = createHarness("ROTATIONAL_AXIS");
  harness.run(true);
  assert.deepEqual(harness.calls, ["generation", "invalidate:true"]);
  assert.equal(harness.workflow?.status, "READY");
});

test("missing workflow only advances generation and cancels point selection", () => {
  const harness = createHarness(null);
  harness.run();
  assert.deepEqual(harness.calls, ["generation", "cancel-point"]);
});

test("cleaning review invalidation resets candidate confirmation and symmetry state", () => {
  const workflow = { kind: "ROTATIONAL_AXIS", status: "REVIEW_REQUIRED", mesh_review: { candidate: true } };
  const state = { cleanWorkflow: workflow };
  const cleanState = { axisOrigin: [1, 2, 3], axisDirection: [0, 0, 1], crossNormals: [[1, 0, 0], [0, 1, 0]] };
  const elements = new Map<string, FakeElement & { replaceChildren(): void; cleared?: boolean }>();
  const get = (id: string) => {
    let element = elements.get(id);
    if (!element) { element = { hidden: false, disabled: false, checked: true, replaceChildren() { this.cleared = true; } }; elements.set(id, element); }
    return element;
  };
  const calls: string[] = [];

  invalidateCleaningReview({
    state,
    cleanState,
    element: id => get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: key => key,
    configureSymmetryMapControls: kind => calls.push(`symmetry:${String(kind)}`),
    viewer: () => ({ cancelPointSelection: () => calls.push("cancel-point"), clearProposalPreview: () => calls.push("clear-preview"), clearAxisGizmo: () => calls.push("clear-axis") }),
    incrementGeneration: () => calls.push("generation"),
  });

  assert.equal(state.cleanWorkflow, null);
  assert.equal(cleanState.axisOrigin, null);
  assert.equal(cleanState.axisDirection, null);
  assert.equal(cleanState.crossNormals, null);
  assert.equal(get("clean-confirm").checked, false);
  assert.equal(get("clean-accept").disabled, true);
  assert.equal(get("clean-mask-controls").cleared, true);
  assert.equal(get("clean-review").text, "app.invalidateCleaningReview.selection.changed.create.a.new.proposal.for.review");
  assert.deepEqual(calls, ["symmetry:null", "generation", "cancel-point", "clear-preview", "clear-axis"]);
});
