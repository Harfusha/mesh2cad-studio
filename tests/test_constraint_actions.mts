import assert from 'node:assert/strict';
import test from 'node:test';
import { createConstraintActions } from '../web/dist/app/constraint-actions.mjs';

function fixture() {
  const values = new Map<string, string>([
    ['const-type', 'DIMENSION'], ['const-target', 'radius'], ['const-op', '>='],
    ['const-val', ' 4 '], ['const-desc', 'minimum radius'],
  ]);
  const reports = new Map<string, string>();
  const messages: string[] = [];
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  let projectId: string | null = 'project-1';
  let revision = 12;
  const actions = createConstraintActions({
    value: id => values.get(id) ?? '',
    projectId: () => projectId,
    revision: () => revision,
    updateRevision: value => { revision = value; },
    api: async (path, method, body): Promise<unknown> => {
      calls.push([path, method, body]);
      return responses.shift();
    },
    bindReport: render => { reports.set('const-report', render()); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    report: render => messages.push(render()),
    localizedError: render => new Error(render()),
  });
  return {
    actions, values, reports, messages, calls, responses,
    revision: () => revision,
    setProjectId(value: string | null) { projectId = value; },
  };
}

test('constraint actions add typed values, list project rules, and solve them', async () => {
  const state = fixture();
  state.responses.push(
    { id: 'constraint-1', revision: 13 },
    [{ id: 'constraint-1' }],
    { status: 'SOLVED' },
  );

  await state.actions.add();
  assert.deepEqual(state.calls[0], ['/projects/project-1/constraints', 'POST', {
    type: 'DIMENSION', target: 'radius', operator: '>=', value: 4,
    description: 'minimum radius', expected_revision: 12,
  }]);
  assert.equal(state.revision(), 13);
  assert.match(state.reports.get('const-report') ?? '', /constraint-1/);
  assert.match(state.messages[0] ?? '', /constraint.added/);

  await state.actions.list();
  assert.deepEqual(state.calls[1], ['/projects/project-1/constraints', undefined, undefined]);
  assert.match(state.messages[1] ?? '', /loaded.project.constraints.*1/);

  await state.actions.solve();
  assert.deepEqual(state.calls[2], ['/projects/project-1/constraints/solve', 'POST', undefined]);
  assert.match(state.messages[2] ?? '', /constraints.solved.status.*SOLVED/);
});

test('constraint actions fail closed without an open project and preserve text values', async () => {
  const state = fixture();
  state.setProjectId(null);
  await assert.rejects(state.actions.add(), /create.or.open.a.project/);
  await assert.rejects(state.actions.list(), /create.or.open.a.project/);
  await assert.rejects(state.actions.solve(), /create.or.open.a.project/);
  assert.equal(state.calls.length, 0);

  state.setProjectId('project-1');
  state.values.set('const-val', ' M6 ');
  state.responses.push({ id: 'constraint-2', revision: 13 });
  await state.actions.add();
  assert.equal((state.calls[0]?.[2] as { value: unknown }).value, 'M6');
});

test('constraint actions reject malformed API responses before changing revision', async () => {
  const state = fixture();
  state.responses.push({ id: 'constraint-1', revision: -1 });
  await assert.rejects(state.actions.add(), /invalid/);
  assert.equal(state.revision(), 12);

  state.responses.push({ status: 1 });
  await assert.rejects(state.actions.solve(), /invalid/);
});
