import assert from 'node:assert/strict';
import test from 'node:test';
import { createCandidateConfirmation } from '../web/app/candidate-confirmation.mts';
import type { CandidateResultAssessment, CandidateResultDocument } from '../web/app/candidate-result.mjs';

const candidate: CandidateResultDocument = {
  candidate_id: 'candidate-1',
  revision: 4,
  validation: { status: 'VALID' },
  result_assessment: {
    geometry_status: 'VALID_BREP',
    validation_status: 'VALID',
    transport_status: 'STEP_ROUNDTRIP_VALID',
    candidate_sha256: 'a'.repeat(64),
  },
};

function fixture(assessment: CandidateResultAssessment | null = candidate.result_assessment ?? null) {
  const calls: { path: string; method?: string; body?: unknown }[] = [];
  const updates: number[] = [];
  const rendered: CandidateResultDocument[] = [];
  const reports: string[] = [];
  const current: CandidateResultDocument = { ...candidate, result_assessment: assessment };
  const confirm = createCandidateConfirmation({
    candidate: () => current,
    project: () => ({ id: 'project-1' }),
    projectGeneration: () => 1,
    candidateGeneration: () => 1,
    revision: () => 4,
    api: async (path, method, body) => {
      calls.push({ path, ...(method ? { method } : {}), ...(body ? { body } : {}) });
      return { revision: 5, result_assessment: { ...candidate.result_assessment, user_confirmed: true } };
    },
    updateRevision: revision => updates.push(revision),
    renderCandidate: value => rendered.push(value),
    localizedError: render => new Error(render()),
    translate: key => key,
    report: render => reports.push(render()),
  });
  return { confirm, current, calls, updates, rendered, reports };
}

test('confirms only a round-trip validated B-Rep and binds confirmation to its hash and revision', async () => {
  const state = fixture();
  await state.confirm();

  assert.deepEqual(state.calls, [{
    path: '/projects/project-1/cad/candidates/candidate-1/confirm',
    method: 'POST',
    body: { expected_revision: 4, candidate_sha256: 'a'.repeat(64) },
  }]);
  assert.deepEqual(state.updates, [5]);
  assert.equal(state.current.validation?.['revision'], 5);
  assert.equal(state.current.result_assessment?.['user_confirmed'], true);
  assert.equal(state.rendered[0], state.current);
  assert.deepEqual(state.reports, ['app.module.you.confirmed.the.exact.verified.cad.candidate']);
});

test('rejects open or incompletely validated candidates before sending a request', async () => {
  const state = fixture({ geometry_status: 'OPEN_SURFACE', validation_status: 'VALID', transport_status: 'STEP_ROUNDTRIP_VALID' });

  await assert.rejects(state.confirm, /app\.module\.only\.a\.candidate\.with\.verified\.brep\.geometry\.and/);
  assert.deepEqual(state.calls, []);
  assert.deepEqual(state.updates, []);
  assert.deepEqual(state.rendered, []);
});
