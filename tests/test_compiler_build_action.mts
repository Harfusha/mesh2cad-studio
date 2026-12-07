import assert from 'node:assert/strict';
import test from 'node:test';
import { createCompilerBuildAction } from '../web/dist/app/compiler-build-action.mjs';

function fixture() {
  let projectId: string | null = 'project-1';
  let generation = 3;
  let pending = false;
  let confirmed = true;
  let revision = 8;
  const validation: string[] = [];
  const reports: string[] = [];
  const results: unknown[] = [];
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  const action = createCompilerBuildAction({
    projectId: () => projectId,
    projectGeneration: () => generation,
    confirmed: () => confirmed,
    cadIrJson: () => '{"family":"CYLINDER"}',
    revision: () => revision,
    updateRevision: value => { revision = value; },
    setConfirmed: value => { confirmed = value; },
    pending: () => pending,
    setPending: value => { pending = value; },
    refreshControls: () => undefined,
    bindValidation: render => validation.push(render()),
    translate: key => key,
    localizedError: render => new Error(render()),
    api: async (path, method, body): Promise<unknown> => {
      calls.push([path, method, body]);
      const response = responses.shift();
      if (projectId === 'change-on-response') projectId = 'project-2';
      return response;
    },
    run: async (operation, isCurrent) => {
      if (!isCurrent || isCurrent()) await operation();
    },
    onCompiled: (result, isCurrent) => results.push([result, isCurrent()]),
    report: render => reports.push(render()),
  });
  return {
    action, calls, responses, validation, reports, results,
    state: () => ({ projectId, generation, pending, confirmed, revision }),
    setProjectId(value: string | null) { projectId = value; },
    setGeneration(value: number) { generation = value; },
    setConfirmed(value: boolean) { confirmed = value; },
  };
}

test('compiler build sends confirmed IR and restores controls after success', async () => {
  const state = fixture();
  const result = {
    candidate_id: 'candidate-1', revision: 9, validation: { status: 'VALID' },
    artifacts: { 'model.step': { url: '/artifact/step', sha256: 'abc12345' } },
  };
  state.responses.push(result);
  await state.action.build();

  assert.deepEqual(state.calls, [['/projects/project-1/cad/compile', 'POST', {
    expected_revision: 8, cad_ir: { family: 'CYLINDER' }, user_confirmed: true,
  }]]);
  assert.deepEqual(state.results, [[result, true]]);
  assert.deepEqual(state.validation, ['compiler.building', JSON.stringify(result.validation, null, 2)]);
  assert.deepEqual(state.reports, ['app.module.cad.model.compiled.and.verified']);
  assert.deepEqual(state.state(), { projectId: 'project-1', generation: 3, pending: false, confirmed: false, revision: 9 });
});

test('compiler build refuses missing project or confirmation before starting', async () => {
  const state = fixture();
  state.setProjectId(null);
  await assert.rejects(state.action.build(), /create.or.open.a.project/);
  state.setProjectId('project-1');
  state.setConfirmed(false);
  await assert.rejects(state.action.build(), /explicitly.confirm.building/);
  assert.equal(state.calls.length, 0);
  assert.equal(state.state().pending, false);
});

test('compiler build rejects malformed response and always restores controls', async () => {
  const state = fixture();
  state.responses.push({ candidate_id: 'candidate-1', revision: -1, validation: {} });
  await assert.rejects(state.action.build(), /missing required fields/);
  assert.equal(state.state().revision, 8);
  assert.equal(state.state().pending, false);
  assert.equal(state.state().confirmed, true);
});

test('compiler build discards results after project selection changes', async () => {
  const state = fixture();
  state.setProjectId('change-on-response');
  state.responses.push({ candidate_id: 'stale', revision: 9, validation: {} });
  await state.action.build();
  assert.equal(state.results.length, 0);
  assert.deepEqual(state.reports, []);
  assert.equal(state.state().revision, 8);
  assert.equal(state.state().pending, false);
});
