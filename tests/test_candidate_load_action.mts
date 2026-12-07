import assert from "node:assert/strict";
import test from "node:test";
import {
  createCandidateLoadAction,
  type CandidateLoadDependencies,
} from "../web/app/candidate-load-action.mts";

function fixture(overrides: Partial<CandidateLoadDependencies> = {}) {
  const calls: string[] = [];
  const effects: string[] = [];
  let projectId: string | null = "project-a";
  let selectedCandidateId = "candidate-a";
  let projectGeneration = 2;
  let candidateGeneration = 4;
  const dependencies: CandidateLoadDependencies = {
    currentProjectId: () => projectId,
    selectedCandidateId: () => selectedCandidateId,
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    advanceCandidateGeneration: () => ++candidateGeneration,
    run: async (operation, shouldReport) => {
      try { await operation(); } catch (error) { if (shouldReport()) effects.push(`error:${String(error)}`); }
    },
    readCandidateForReview: async (currentProjectId, candidateId) => {
      calls.push(`read:${currentProjectId}:${candidateId}`);
      return { candidate_id: candidateId, validation: { status: "VALID" } };
    },
    renderCandidate: (candidate) => effects.push(`candidate:${candidate.candidate_id}`),
    setWizardResultCopy: (candidate) => effects.push(`copy:${candidate.candidate_id}`),
    renderWizardDownloads: (candidate) => effects.push(`downloads:${candidate.candidate_id}`),
    setWizardStep: (step) => effects.push(`step:${step}`),
    loadCandidatePreviews: (candidate, currentProjectId, candidateId, isCurrent) => {
      effects.push(`preview:${candidate.candidate_id}:${currentProjectId}:${candidateId}:${isCurrent()}`);
    },
    localizedError: (render) => new Error(render()),
    translate: (key) => key,
    report: (render) => effects.push(`report:${render()}`),
    ...overrides,
  };
  return {
    action: createCandidateLoadAction(dependencies),
    calls,
    effects,
    setProject: (value: string | null) => { projectId = value; },
    setSelectedCandidate: (value: string) => { selectedCandidateId = value; },
    setProjectGeneration: (value: number) => { projectGeneration = value; },
    setCandidateGeneration: (value: number) => { candidateGeneration = value; },
  };
}

test("load candidate verifies and renders selected candidate with preview", async () => {
  const state = fixture();

  await state.action();

  assert.deepEqual(state.calls, ["read:project-a:candidate-a"]);
  assert.deepEqual(state.effects, [
    "candidate:candidate-a", "copy:candidate-a", "downloads:candidate-a", "step:4",
    "report:app.module.model.loaded.it.remains.unchanged.until.you.confirm",
    "preview:candidate-a:project-a:candidate-a:true",
  ]);
});

test("load candidate ignores a result after project or candidate selection changes", async () => {
  const staleProject = fixture({
    readCandidateForReview: async () => {
      staleProject.setProjectGeneration(3);
      return { candidate_id: "candidate-a" };
    },
  });
  await staleProject.action();
  assert.deepEqual(staleProject.effects, []);

  const staleCandidate = fixture({
    readCandidateForReview: async () => {
      staleCandidate.setCandidateGeneration(6);
      return { candidate_id: "candidate-a" };
    },
  });
  await staleCandidate.action();
  assert.deepEqual(staleCandidate.effects, []);
});

test("load candidate reports missing project or selection", async () => {
  const state = fixture({ currentProjectId: () => null });

  await state.action();

  assert.deepEqual(state.effects, ["error:Error: app.module.choose.a.parent.model"]);
});
