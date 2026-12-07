import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createAddCleaningExclusion,
  createPickCleaningExclusion,
  type CleaningExclusion,
  type PickCleaningExclusionDependencies,
} from '../web/app/cleaning-exclusion-actions.mts';

test('adds only finite positive-radius exclusions and keeps the 32 item limit', () => {
  let fields = ['1.5', '-2', '3', '0.25'];
  const exclusions: CleaningExclusion[] = [];
  let changed = 0;
  const add = createAddCleaningExclusion({
    fields: () => fields,
    count: () => exclusions.length,
    add: value => exclusions.push(value),
    render: () => undefined,
    markChanged: () => { changed += 1; },
    invalidInputError: reason => new Error(reason),
  });
  add();
  assert.deepEqual(exclusions, [{ center: [1.5, -2, 3], radius: 0.25 }]);
  assert.equal(changed, 1);
  fields = ['1', '2', '3', '0'];
  assert.throws(add, /invalid/);
  fields = ['', '2', '3', '1'];
  assert.throws(add, /empty/);
  exclusions.push(...Array.from({ length: 31 }, () => ({ center: [0, 0, 0] as const, radius: 1 })));
  fields = ['1', '2', '3', '1'];
  assert.throws(add, /limit/);
});

function pickerFixture(overrides: Partial<PickCleaningExclusionDependencies> = {}) {
  let workflow: { workflow_id: string } | null = { workflow_id: 'workflow-a' };
  let generation = 4;
  let callback: ((point: readonly [number, number, number]) => void) | undefined;
  const calls: unknown[][] = [];
  const deps: PickCleaningExclusionDependencies = {
    workflow: () => workflow,
    generation: () => generation,
    showBefore: () => calls.push(['before']),
    startPointSelection: handler => { callback = handler; calls.push(['start']); return true; },
    setCoordinate: (axis, value) => calls.push(['coordinate', axis, value]),
    showInstruction: () => calls.push(['instruction']),
    focusRadius: () => calls.push(['focus']),
    reportStarted: () => calls.push(['report']),
    unavailableWorkflowError: () => new Error('proposal-required'),
    unavailablePreviewError: () => new Error('preview-required'),
    ...overrides,
  };
  return {
    calls,
    pick: createPickCleaningExclusion(deps),
    choose(point: readonly [number, number, number]) { callback?.(point); },
    changeWorkflow(value: { workflow_id: string } | null) { workflow = value; },
    changeGeneration(value: number) { generation = value; },
  };
}

test('selects before-view point and writes fixed precision exclusion center', async () => {
  const subject = pickerFixture();
  await subject.pick();
  subject.choose([1.12345678, -2, 3]);
  assert.deepEqual(subject.calls, [
    ['before'], ['start'], ['report'], ['coordinate', 'x', 1.123457], ['coordinate', 'y', -2],
    ['coordinate', 'z', 3], ['instruction'], ['focus'],
  ]);
});

test('ignores selected point after workflow or generation changes', async () => {
  const subject = pickerFixture();
  await subject.pick();
  subject.changeGeneration(5);
  subject.choose([1, 2, 3]);
  assert.equal(subject.calls.some(call => call[0] === 'coordinate'), false);
  await subject.pick();
  subject.changeWorkflow(null);
  subject.choose([1, 2, 3]);
  assert.equal(subject.calls.some(call => call[0] === 'coordinate'), false);
});

test('requires a current cleaning proposal and an available viewer picker', async () => {
  const noWorkflow = pickerFixture({ workflow: () => null });
  await assert.rejects(noWorkflow.pick(), /proposal-required/);
  assert.deepEqual(noWorkflow.calls, []);
  const noViewer = pickerFixture({ startPointSelection: () => false });
  await assert.rejects(noViewer.pick(), /preview-required/);
});
