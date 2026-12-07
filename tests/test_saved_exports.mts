import assert from "node:assert/strict";
import test from "node:test";
import {
  createCandidateLibraryActions,
  type SavedExportsDependencies,
} from "../web/app/candidate-library-actions.mts";

function fixture(overrides: Partial<SavedExportsDependencies> = {}) {
  const calls: string[] = [];
  const effects: string[] = [];
  let projectGeneration = 1;
  let candidateGeneration = 2;
  const candidate = { candidate_id: "candidate-a", validation: { status: "VALID" }, artifacts: { step: "a.step" } };
  const dependencies: SavedExportsDependencies = {
    currentProjectId: () => "project-1",
    selectedCandidateId: () => "candidate-a",
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    readCandidateForReview: async (projectId, candidateId) => {
      calls.push(`/projects/${projectId}/cad/candidates/${candidateId}`);
      return candidate;
    },
    useCandidateForCleaning: async candidateId => { calls.push(`clean:${candidateId}`); },
    refreshCandidates: async () => { calls.push("refresh"); return []; },
    renderReviewedCandidate: (document, validation) => effects.push(`render:${document.candidate_id}:${String(validation)}`),
    loadCandidatePreviews: (document, projectId, candidateId, isCurrent) => {
      assert.equal(document.candidate_id, candidateId);
      effects.push(`preview:${projectId}:${candidateId}:${isCurrent()}`);
    },
    localizedError: (render) => new Error(render()),
    translate: (key) => key,
    report: (render) => effects.push(`report:${render()}`),
    ...overrides,
  };
  return {
    actions: createCandidateLibraryActions(dependencies),
    calls,
    effects,
    setProjectGeneration: (value: number) => { projectGeneration = value; },
    setCandidateGeneration: (value: number) => { candidateGeneration = value; },
  };
}

test("saved exports load and render only for explicitly selected candidate", async () => {
  const state = fixture();

  await state.actions.loadExports();

  assert.deepEqual(state.calls, ["/projects/project-1/cad/candidates/candidate-a", "refresh"]);
  assert.deepEqual(state.effects, [
    "render:candidate-a:[object Object]",
    "preview:project-1:candidate-a:true",
    "report:app.module.saved.exports.restored.from.project.files",
  ]);
});

test("saved exports discard stale candidate and project responses", async () => {
  const candidateChanged = fixture({
    readCandidateForReview: async () => {
      const state = candidateChanged;
      state.setCandidateGeneration(3);
      return { candidate_id: "candidate-a" };
    },
  });
  await candidateChanged.actions.loadExports();
  assert.deepEqual(candidateChanged.calls, []);
  assert.deepEqual(candidateChanged.effects, []);

  const projectChanged = fixture({
    readCandidateForReview: async () => {
      const state = projectChanged;
      state.setProjectGeneration(2);
      return { candidate_id: "candidate-a" };
    },
  });
  await projectChanged.actions.loadExports();
  assert.deepEqual(projectChanged.calls, []);
  assert.deepEqual(projectChanged.effects, []);
});

test("saved exports require selected project and candidate", async () => {
  const state = fixture({ currentProjectId: () => null });
  await assert.rejects(state.actions.loadExports(), /app\.module\.choose\.a\.model\.to\.edit/);
  assert.deepEqual(state.calls, []);
});

test("refresh candidate list reports the number of loaded versions", async () => {
  const state = fixture({ refreshCandidates: async () => [{ candidate_id: "a" }, { candidate_id: "b" }] });

  await state.actions.refreshCandidates();

  assert.deepEqual(state.effects, ["report:app.module.loaded2app.module.immutable.cad.candidates"]);
});

test("continue to cleaning requires and uses the selected candidate", async () => {
  const selected = fixture();
  await selected.actions.continueCandidateToCleaning();
  assert.deepEqual(selected.calls, ["clean:candidate-a"]);

  const missing = fixture({ selectedCandidateId: () => "" });
  await assert.rejects(missing.actions.continueCandidateToCleaning(), /app\.module\.choose\.a\.model\.to\.edit/);
  assert.deepEqual(missing.calls, []);
});
