import assert from 'node:assert/strict';
import test from 'node:test';
import { createMultiscanAdjustmentAction, type MultiscanAdjustmentDependencies } from '../web/app/multiscan-adjustment-action.mts';
import type { ActiveMultiscanReview } from '../web/app/multiscan-review-view.mts';

const baseReview: ActiveMultiscanReview = {
  workflowId: 'workflow-1', revision: 3,
  sources: [{ asset_id: 'scan-a' }, { asset_id: 'scan-b' }],
  proposal: { pairwise: [{ status: 'ALIGNED' }] },
  baselinePreview: {}, showingBaseline: false,
};

function fieldset(assetId: string, rotation: [number, number, number], translation: [number, number, number], accept = false) {
  return {
    dataset: { assetId },
    querySelector(selector: string) {
      if (selector === 'input[data-accept-current]') return { checked: accept };
      const kind = selector.includes('rotation') ? 'rotation' : 'translation';
      const axis = selector.match(/data-axis="([xyz])"/)?.[1] ?? 'x';
      const values = kind === 'rotation' ? rotation : translation;
      return { value: String(values[['x', 'y', 'z'].indexOf(axis as 'x' | 'y' | 'z')]) };
    },
  } as unknown as HTMLFieldSetElement;
}

function fixture(overrides: Partial<MultiscanAdjustmentDependencies> = {}) {
  let current: ActiveMultiscanReview | null = { ...baseReview, proposal: { ...baseReview.proposal } };
  let projectId: string | null = 'project-1';
  let revision = 3;
  const controls: HTMLFieldSetElement[] = [];
  const button = { disabled: false } as HTMLButtonElement;
  const confirmation = { disabled: false } as HTMLButtonElement;
  const calls: unknown[][] = [];
  const updates: number[] = [];
  const rendered: unknown[] = [];
  const reports: string[] = [];
  const responses: unknown[] = [];
  let refreshError: Error | null = null;
  const dependencies: MultiscanAdjustmentDependencies = {
    current: () => current,
    projectId: () => projectId,
    revision: () => revision,
    api: async (path, method, body) => { calls.push([path, method, body]); return responses.shift(); },
    updateRevision: value => { revision = value; updates.push(value); },
    adjustmentControls: () => controls,
    applyButton: () => button,
    disableConfirmation: () => { confirmation.disabled = true; },
    refreshPendingReview: async () => { if (refreshError) throw refreshError; },
    renderReview: value => rendered.push(value),
    localizedError: render => new Error(render()),
    translate: key => key,
    report: render => { reports.push(render()); },
    ...overrides,
  };
  const action = createMultiscanAdjustmentAction(dependencies);
  return {
    action, controls, button, confirmation, calls, updates, rendered, reports, responses,
    current: () => current,
    setCurrent(value: ActiveMultiscanReview | null) { current = value; },
    setProjectId(value: string | null) { projectId = value; },
    setRevision(value: number) { revision = value; },
    setRefreshError(value: Error | null) { refreshError = value; },
  };
}

test('applies changed and explicitly accepted scans, merges latest proposal and revision', async () => {
  const state = fixture();
  state.controls.push(fieldset('scan-b', [1, 0, 0], [0, 2, 0]), fieldset('scan-c', [0, 0, 0], [0, 0, 0], true));
  state.responses.push({ status: 'USER_ADJUSTED', revision: 4 }, { status: 'USER_ADJUSTED', revision: 5 });
  await state.action();
  assert.deepEqual(state.calls, [
    ['/projects/project-1/multiscan/workflow-1/adjust', 'POST', {
      expected_revision: 3, asset_id: 'scan-b', rotation_delta_deg: [1, 0, 0], translation_delta: [0, 2, 0],
    }],
    ['/projects/project-1/multiscan/workflow-1/adjust', 'POST', {
      expected_revision: 4, asset_id: 'scan-c', rotation_delta_deg: [0, 0, 0], translation_delta: [0, 0, 0],
    }],
  ]);
  assert.deepEqual(state.updates, [4, 5]);
  assert.equal((state.rendered[0] as Record<string, unknown>)['workflow_id'], 'workflow-1');
  assert.deepEqual((state.rendered[0] as Record<string, unknown>)['pairwise'], [{ status: 'ALIGNED' }]);
  assert.equal(state.button.disabled, false);
});

test('rejects an empty adjustment without sending a request', async () => {
  const state = fixture();
  state.controls.push(fieldset('scan-b', [0, 0, 0], [0, 0, 0]));
  await assert.rejects(state.action(), /app\.module\.adjust\.at\.least/);
  assert.equal(state.calls.length, 0);
  assert.equal(state.button.disabled, false);
});

test('does not report a refused first adjustment as a saved partial edit', async () => {
  const state = fixture();
  state.controls.push(fieldset('scan-b', [1, 0, 0], [0, 0, 0]));
  state.responses.push({ status: 'REFUSED', revision: 3, error: 'SCAN_REJECTED' });
  await assert.rejects(state.action(), /SCAN_REJECTED/);
  assert.equal(state.reports.length, 0);
  assert.equal(state.rendered.length, 0);
  assert.equal(state.button.disabled, false);
});

test('refreshes preview and reports partial saves after a later request fails', async () => {
  const state = fixture();
  state.controls.push(fieldset('scan-b', [1, 0, 0], [0, 0, 0]), fieldset('scan-c', [0, 1, 0], [0, 0, 0]));
  state.responses.push({ status: 'USER_ADJUSTED', revision: 4 });
  state.responses.push({ status: 'REFUSED', revision: 4 });
  await state.action();
  assert.deepEqual(state.updates, [4]);
  assert.deepEqual(state.reports, ['app.module.some.edits.were.saved.and.the.preview.was']);
  assert.equal(state.button.disabled, false);
});

test('keeps confirmation disabled and marks review stale when preview recovery fails', async () => {
  const state = fixture();
  state.controls.push(fieldset('scan-b', [1, 0, 0], [0, 0, 0]), fieldset('scan-c', [0, 1, 0], [0, 0, 0]));
  state.responses.push({ status: 'USER_ADJUSTED', revision: 4 }, { status: 'REFUSED', revision: 4 });
  state.setRefreshError(new Error('preview unavailable'));
  await assert.rejects(state.action(), /app\.module\.some\.edits\.were\.saved/);
  assert.equal(state.current()?.revision, -1);
  assert.equal(state.confirmation.disabled, true);
  assert.equal(state.button.disabled, true);
});
