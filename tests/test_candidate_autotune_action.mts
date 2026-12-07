import assert from "node:assert/strict";
import test from "node:test";
import {
  createCandidateAutotuneAction,
  type CandidateAutotuneDependencies,
} from "../web/app/candidate-autotune-action.mts";

function fixture(overrides: Partial<CandidateAutotuneDependencies> = {}) {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const effects: string[] = [];
  let revision = 12;
  let projectGeneration = 3;
  let candidateGeneration = 5;
  const dependencies: CandidateAutotuneDependencies = {
    currentProjectId: () => "project-a",
    selectedCandidateId: () => "candidate-a",
    currentCandidate: () => ({ candidate_id: "candidate-a", cad_ir: { family: "PLATE_FOUR_HOLES" } }),
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    revision: () => revision,
    updateRevision: (nextRevision) => { revision = nextRevision; effects.push(`revision:${nextRevision}`); },
    api: async (path, method, body) => {
      calls.push({ path, ...(method ? { method } : {}), ...(body ? { body } : {}) });
      return path.endsWith("/cad/autotune")
        ? { status: "PROPOSAL", candidate_id: "candidate-a", proposal_id: "proposal-1", proposal_revision: 13,
          autotune: { initial_rms_mm: 2, proposed_rms_mm: 1.5, sample_count: 40 } }
        : { preview: true };
    },
    showChangePreview: (_preview, message) => effects.push(`preview:${message}`),
    report: (render) => effects.push(`report:${render()}`),
    translate: (key, values) => `${key}:${values?.p1 ?? ""}:${values?.p2 ?? ""}:${values?.p3 ?? ""}`,
    localizedError: (render) => new Error(render()),
    ...overrides,
  };
  return {
    action: createCandidateAutotuneAction(dependencies),
    calls,
    effects,
    setProjectGeneration: (value: number) => { projectGeneration = value; },
    setCandidateGeneration: (value: number) => { candidateGeneration = value; },
  };
}

test("autotune posts against current revision and previews matching proposal", async () => {
  const state = fixture();

  await state.action();

  assert.deepEqual(state.calls, [
    { path: "/projects/project-a/cad/autotune", method: "POST", body: { candidate_id: "candidate-a", expected_revision: 12 } },
    { path: "/projects/project-a/candidate-changes/proposal-1?expected_revision=13" },
  ]);
  assert.deepEqual(state.effects, [
    "revision:13",
    "preview:app.module.auto.tune.estimated.rms.mm.points.this.is:2.000:1.500:40",
    "report:app.module.the.auto.tune.proposal.is.waiting.for.review:::",
  ]);
});

test("autotune refuses stale or unsupported candidate before network calls", async () => {
  const wrongCandidate = fixture({ currentCandidate: () => ({ candidate_id: "candidate-b", cad_ir: { family: "PLATE_FOUR_HOLES" } }) });
  await assert.rejects(wrongCandidate.action(), /app\.module\.load\.the\.candidate/);
  assert.equal(wrongCandidate.calls.length, 0);

  const unsupported = fixture({ currentCandidate: () => ({ candidate_id: "candidate-a", cad_ir: { family: "OTHER" } }) });
  await assert.rejects(unsupported.action(), /app\.module\.auto\.tune\.is\.available/);
  assert.equal(unsupported.calls.length, 0);
});

test("autotune ignores response after project selection changes", async () => {
  const state = fixture({
    api: async (path) => {
      if (path.endsWith("/cad/autotune")) state.setProjectGeneration(4);
      return { status: "NO_CHANGES" };
    },
  });

  await state.action();

  assert.deepEqual(state.effects, []);
});

test("autotune reports no-change result and rejects malformed proposals", async () => {
  const noChanges = fixture({ api: async () => ({ status: "NO_CHANGES" }) });
  await noChanges.action();
  assert.deepEqual(noChanges.effects, ["report:app.module.auto.tune.found.no.improvement.within.the.permitted:::"]);

  const malformed = fixture({ api: async () => ({ status: "PROPOSAL", candidate_id: "candidate-a" }) });
  await assert.rejects(malformed.action(), /app\.module\.auto\.tune\.did\.not\.return\.a\.proposal/);
  assert.deepEqual(malformed.effects, []);
});
