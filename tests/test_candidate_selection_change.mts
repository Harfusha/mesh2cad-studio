import assert from "node:assert/strict";
import test from "node:test";
import {
  createCandidateSelectionChangeHandler,
  type CandidateSelectionChangeDependencies,
} from "../web/app/candidate-selection-change.mts";

function fixture(pending: CandidateSelectionChangeDependencies["pendingChange"] extends () => infer T ? T : never = null) {
  const calls: string[] = [];
  let selectedCandidateId = "candidate-b";
  let currentPending = pending;
  const dependencies: CandidateSelectionChangeDependencies = {
    incrementGeneration: () => calls.push("generation"),
    clearViewerNbvOverlay: () => calls.push("clear-nbv"),
    hideAutotune: () => calls.push("hide-autotune"),
    clearCandidate: () => calls.push("clear-candidate"),
    updateModelIdentity: () => calls.push("model-identity"),
    clearRebuildParameters: () => calls.push("clear-rebuild-parameters"),
    pendingChange: () => currentPending,
    selectedCandidateId: () => selectedCandidateId,
    setRebaseDisabled: disabled => calls.push(`rebase-disabled:${disabled}`),
    cancelFeatureSelection: () => calls.push("cancel-feature-selection"),
    disableFeatureSelection: () => calls.push("disable-feature-selection"),
    clearFeatureTree: () => calls.push("clear-feature-tree"),
    setFeatureStatus: render => calls.push(`feature-status:${render()}`),
    controls: () => calls.push("controls"),
    translate: key => key,
  };
  return {
    change: createCandidateSelectionChangeHandler(dependencies),
    calls,
    pending: () => currentPending,
    setPending: (value: typeof currentPending) => { currentPending = value; },
    setSelectedCandidateId: (value: string) => { selectedCandidateId = value; },
  };
}

test("candidate change clears stale view and disables empty rebase selection", () => {
  const state = fixture({ stale: true, rebaseReady: true, rebaseCandidateId: "candidate-a" });
  state.setSelectedCandidateId("");

  state.change();

  assert.deepEqual(state.calls, [
    "generation", "clear-nbv", "hide-autotune", "clear-candidate", "model-identity", "clear-rebuild-parameters",
    "rebase-disabled:true", "cancel-feature-selection", "disable-feature-selection", "clear-feature-tree",
    "feature-status:app.module.load.the.model.and.its.cad.surface.preview", "controls",
  ]);
  assert.deepEqual(state.pending(), { stale: true, rebaseReady: true, rebaseCandidateId: "" });
});

test("candidate change leaves non-stale proposal untouched", () => {
  const pending = { stale: false, rebaseReady: true, rebaseCandidateId: "candidate-a" };
  const state = fixture(pending);

  state.change();

  assert.deepEqual(state.pending(), pending);
  assert.equal(state.calls.some(call => call.startsWith("rebase-disabled:")), false);
});
