import assert from "node:assert/strict";
import test from "node:test";
import { createProjectSnapshotApplier, type ProjectSnapshotApplierDependencies } from "../web/app/project-snapshot-applier.mts";
import type { ProjectSnapshot } from "../web/app/project-library.mts";

function fixture(overrides: Partial<ProjectSnapshotApplierDependencies> = {}) {
  const events: string[] = [];
  const state = { projectId: "project-a", projectGeneration: 3, candidateGeneration: 8 };
  const snapshot: ProjectSnapshot = {
    project: { id: "project-a", name: "Project A", revision: 6 },
    assets: [{ asset_id: "asset-a", original_name: "part.ply", calibrated: false }], candidates: [], photos: { photos: [] }, workflows: [], questions: [],
    reconstruction: {
      id: "job-a", type: "SMART_GPU_RECONSTRUCTION", status: "RUNNING", updated_at: "2026-12-07T00:00:00Z",
      payload: { asset_id: "asset-a" },
    },
    job: { status: "RUNNING" },
  };
  const dependencies: ProjectSnapshotApplierDependencies = {
    uploadGeneration: () => "upload-1",
    clearUploadProgress: generation => events.push(`upload:${generation}`),
    resetCleaning: () => events.push("reset-cleaning"),
    advanceGenerations: () => { state.projectGeneration += 1; state.candidateGeneration += 1; events.push("advance"); },
    clearSavedState: () => events.push("clear-saved"),
    setProject: project => { state.projectId = project["id"] as string; events.push("project"); },
    clearMultiscan: () => events.push("clear-multiscan"),
    clearCompilerState: () => events.push("clear-compiler"),
    clearPendingMultiscan: () => events.push("clear-pending-multiscan"),
    syncWorkspaceVisibility: () => events.push("sync-workspace"),
    clearAsset: () => events.push("clear-asset"),
    updateRevision: revision => events.push(`revision:${String(revision)}`),
    setProjectSelectors: id => events.push(`selectors:${id}`),
    renderAssets: () => events.push("assets"),
    renderCandidates: () => events.push("candidates"),
    renderReferencePhotos: () => events.push("photos"),
    setWizardStep: step => events.push(`step:${step}`),
    clearWorkflowFeedback: () => events.push("clear-feedback"),
    selectAsset: asset => events.push(`select:${asset["asset_id"]}`),
    setSelectedAssetId: id => events.push(`selected-asset:${id}`),
    setReconstructionJob: (id, _prompt) => events.push(`job:${id}`),
    renderReconstructionProgress: () => events.push("progress"),
    renderSavedItems: () => events.push("saved-items"),
    renderProjectsOverview: () => events.push("projects-overview"),
    currentProjectId: () => state.projectId,
    projectSelectionGeneration: () => state.projectGeneration,
    candidateSelectionGeneration: () => state.candidateGeneration,
    activeJobStates: ["RUNNING", "PAUSED"],
    pollReconstructionJob: async () => { events.push("poll"); return { candidate_id: "candidate-a" }; },
    reconstructionPrompt: () => () => "review the result",
    makeReconstructionPrompt: () => () => "review the result",
    showCandidateResult: async () => { events.push("candidate-result"); },
    reportError: () => events.push("report"),
    ...overrides,
  };
  return { events, state, snapshot, apply: createProjectSnapshotApplier(dependencies) };
}

test("applies project snapshot and resumes its active reconstruction for the same project", async () => {
  const subject = fixture();
  subject.apply(subject.snapshot);
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(subject.events.includes("upload:upload-1"));
  assert.ok(subject.events.includes("select:asset-a"));
  assert.ok(subject.events.includes("selected-asset:asset-a"));
  assert.ok(subject.events.includes("job:job-a"));
  assert.ok(subject.events.includes("saved-items"));
  assert.ok(subject.events.includes("candidate-result"));
});

test("does not show a reconstruction result after project selection changes", async () => {
  const subject = fixture({
    pollReconstructionJob: async () => { subjectState.projectId = "project-b"; return { candidate_id: "candidate-a" }; },
  });
  const subjectState = subject.state;
  subject.apply(subject.snapshot);
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(!subject.events.includes("candidate-result"));
});

test("uses the default reconstruction prompt when the saved prompt is absent", async () => {
  const subject = fixture({
    reconstructionPrompt: () => null,
    showCandidateResult: async (_result, prompt) => { subject.events.push(prompt?.() ?? "missing-prompt"); },
  });
  subject.apply(subject.snapshot);
  await new Promise(resolve => setImmediate(resolve));

  assert.ok(subject.events.includes("review the result"));
  assert.ok(!subject.events.includes("missing-prompt"));
});

test("rejects snapshots without a project ID before changing session state", () => {
  const subject = fixture();
  subject.snapshot.project["id"] = "";
  assert.throws(() => subject.apply(subject.snapshot), /missing its project ID/);
  assert.deepEqual(subject.events, []);
  assert.equal(subject.state.projectId, "project-a");
});
