import assert from "node:assert/strict";
import test from "node:test";
import { createStudioState, requireStudioProject, selectStudioAsset } from "../web/app/studio-state.mts";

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

test("project-required callbacks fail clearly when no project is selected", () => {
  const project = { id: "project-a", name: "Project A", revision: 1 };
  assert.equal(requireStudioProject(project), project);
  assert.throws(() => requireStudioProject(null), /No active project/);
});

test("selecting an asset clears frame and preserves only matching multiscan state", () => {
  const state = createStudioState();
  state.frame = { status: "REGISTERED", frame_id: "old" };
  state.pendingMultiscanAssetIds = ["scan-a", "scan-b"];
  state.pendingMultiscanCalibratedIds = ["scan-a"];
  const asset = { asset_id: "scan-b", original_name: "part.ply", calibrated: false };

  selectStudioAsset(state, asset);

  assert.equal(state.asset, asset);
  assert.equal(state.frame, null);
  assert.deepEqual(state.pendingMultiscanAssetIds, ["scan-a", "scan-b"]);
  assert.deepEqual(state.pendingMultiscanCalibratedIds, ["scan-a"]);

  selectStudioAsset(state, { asset_id: "scan-c", original_name: "other.ply", calibrated: false });

  assert.equal(state.asset?.asset_id, "scan-c");
  assert.equal(state.pendingMultiscanAssetIds, null);
  assert.equal(state.pendingMultiscanCalibratedIds, null);
});
