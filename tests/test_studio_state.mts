import assert from "node:assert/strict";
import test from "node:test";
import { createStudioState } from "../web/app/studio-state.mts";

test("studio state starts with explicit nullable records and empty collections", () => {
  const state = createStudioState();
  assert.deepEqual(state.projects, []);
  assert.equal(state.project, null);
  assert.equal(state.asset, null);
  assert.equal(state.proposal, null);
  assert.equal(state.candidate, null);
  assert.equal(state.designProposal, null);
  assert.equal(state.frame, null);
  assert.equal(state.cleanWorkflow, null);
  assert.equal(state.multiscan, null);
  assert.equal(state.reconstructionJob, null);
  assert.equal(state.reconstructionJobId, null);
  assert.equal(state.reconstructionPrompt, null);
  assert.equal(state.workflowBusy, false);
  assert.equal(state.cadReconstructionAvailable, null);
  assert.equal(state.smartReconstructionAvailable, null);
  assert.equal(state.smartGpuReconstructionAvailable, null);
});
