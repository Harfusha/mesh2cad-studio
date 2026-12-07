import assert from "node:assert/strict";
import test from "node:test";
import {
  createCandidateRebuildAction,
  type CandidateRebuildDependencies,
  type CandidateRebuildModel,
} from "../web/app/candidate-rebuild-action.mts";

const candidate = (candidateId: string): CandidateRebuildModel => ({
  candidate_id: candidateId,
  revision: 5,
  validation: { status: "VALID" },
  cad_ir: { family: "PLATE_FOUR_HOLES", parameters: { thickness: { value: 5 }, hole_diameter: { value: 2 } } },
});

function fixture(overrides: Partial<CandidateRebuildDependencies> = {}) {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const effects: string[] = [];
  let projectGeneration = 2;
  let candidateGeneration = 4;
  let selectedCandidate: CandidateRebuildModel | null = candidate("candidate-a");
  let revision = 5;
  let confirmed = true;
  let unlocked = true;
  const dependencies: CandidateRebuildDependencies = {
    currentProjectId: () => "project-a",
    currentCandidate: () => selectedCandidate,
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    confirmed: () => confirmed,
    unlocked: () => unlocked,
    parameterKeys: () => ["thickness", "hole_diameter"],
    value: (key) => key === "thickness" ? "6" : "2",
    revision: () => revision,
    updateRevision: (next) => { revision = next; effects.push(`revision:${next}`); },
    api: async (path, method, body) => {
      calls.push({ path, ...(method ? { method } : {}), ...(body ? { body } : {}) });
      return { revision: 6, candidate_id: "candidate-b", validation: { status: "VALID" }, artifacts: { step: "model.step" } };
    },
    clearConfirmation: () => { confirmed = false; unlocked = false; effects.push("clear-confirmation"); },
    bindValidation: (render) => effects.push(`validation:${render()}`),
    showDownloads: (artifacts) => effects.push(`downloads:${String((artifacts as { step: string }).step)}`),
    refreshCandidates: async () => { effects.push("refresh"); return []; },
    readCandidateForReview: async (projectId, candidateId) => {
      effects.push(`read:${projectId}:${candidateId}`);
      return candidate(candidateId);
    },
    renderReviewedCandidate: (loaded, validation) => {
      selectedCandidate = loaded;
      effects.push(`render:${loaded.candidate_id}:${String(validation)}`);
    },
    loadCandidatePreviews: (loaded, projectId, candidateId, isCurrent) => {
      effects.push(`preview:${loaded.candidate_id}:${projectId}:${candidateId}:${isCurrent()}`);
    },
    localizedError: (render) => new Error(render()),
    translate: (key) => key,
    report: (render) => effects.push(`report:${render()}`),
    ...overrides,
  };
  return {
    action: createCandidateRebuildAction(dependencies),
    calls,
    effects,
    setProjectGeneration: (value: number) => { projectGeneration = value; },
    setCandidateGeneration: (value: number) => { candidateGeneration = value; },
    setCandidate: (value: CandidateRebuildModel | null) => { selectedCandidate = value; },
    setConfirmed: (value: boolean) => { confirmed = value; },
    setUnlocked: (value: boolean) => { unlocked = value; },
  };
}

test("rebuild sends only changed positive dimensions and reloads the derived candidate", async () => {
  const state = fixture();

  await state.action();

  assert.deepEqual(state.calls, [{
    path: "/projects/project-a/cad/candidates/candidate-a/rebuild",
    method: "POST",
    body: { expected_revision: 5, changes: { thickness: 6 }, unlock_parameters: ["thickness"], user_confirmed: true },
  }]);
  assert.deepEqual(state.effects, [
    "revision:6", "clear-confirmation", 'validation:{\n  "status": "VALID"\n}', "downloads:model.step", "refresh",
    "read:project-a:candidate-b", "render:candidate-b:[object Object]", "preview:candidate-b:project-a:candidate-b:true",
    "report:app.module.new.cad.modelcandidate-bapp.module.created.originalcandidate-aapp.module.preserved",
  ]);
});

test("rebuild requires explicit confirmation and a changed valid dimension", async () => {
  const unconfirmed = fixture({ confirmed: () => false });
  await assert.rejects(unconfirmed.action(), /app\.module\.explicitly\.unlock/);
  assert.deepEqual(unconfirmed.calls, []);

  const locked = fixture({ unlocked: () => false });
  await assert.rejects(locked.action(), /app\.module\.explicitly\.unlock/);
  assert.deepEqual(locked.calls, []);

  const unchanged = fixture({ value: (key) => key === "thickness" ? "5" : "2" });
  await assert.rejects(unchanged.action(), /app\.module\.no\.parameters\.have\.changed/);
  assert.deepEqual(unchanged.calls, []);
});

test("rebuild ignores stale project result and refreshes after candidate switch", async () => {
  const staleProject = fixture({
    api: async () => {
      staleProject.setProjectGeneration(3);
      return { revision: 6, candidate_id: "candidate-b", validation: {}, artifacts: {} };
    },
  });
  await staleProject.action();
  assert.deepEqual(staleProject.effects, []);

  const switchedCandidate = fixture({
    api: async () => {
      switchedCandidate.setCandidateGeneration(6);
      return { revision: 6, candidate_id: "candidate-b", validation: {}, artifacts: {} };
    },
  });
  await switchedCandidate.action();
  assert.equal(switchedCandidate.effects[0], "revision:6");
  assert.ok(switchedCandidate.effects.includes("refresh"));
  assert.equal(switchedCandidate.effects.includes("render:candidate-b:[object Object]"), false);
});

test("rebuild rejects malformed API result before accepting its revision", async () => {
  const state = fixture({ api: async () => ({ revision: -1 }) });
  await assert.rejects(state.action(), /Candidate rebuild response is invalid/);
  assert.equal(state.effects.some(effect => effect.startsWith("revision:")), false);
  assert.deepEqual(state.effects, []);
});
