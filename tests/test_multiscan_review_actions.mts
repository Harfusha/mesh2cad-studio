import assert from 'node:assert/strict';
import test from 'node:test';
import { createMultiscanReviewActions } from '../web/app/multiscan-review-actions.mts';

const review = { workflowId: 'workflow-1', revision: 3 };

function fixture(changeGenerationOnConfirm = false) {
  const calls: string[] = [];
  const updates: number[] = [];
  const steps: number[] = [];
  let generation = 7;
  let current: typeof review | null = review;
  const actions = createMultiscanReviewActions({
    current: () => current,
    projectId: () => 'project-1',
    projectSelectionGeneration: () => generation,
    revision: () => 3,
    api: async (path, _method, body) => {
      calls.push(path);
      if (path.endsWith('/confirm')) {
        if ((body as { confirmed?: boolean } | null)?.confirmed === false) return { status: 'CANCELLED', revision: 4 };
        if (changeGenerationOnConfirm) generation += 1;
        return {
          status: 'CONFIRMED', revision: 4, derived_asset_id: 'merged-1', source_unchanged: true,
          asset: { asset_id: 'merged-1', calibrated: true }, surface_mesh: { status: 'READY' },
        };
      }
      if (path.endsWith('/assets')) return [{ asset_id: 'merged-1' }];
      return { preview: 'merged preview' };
    },
    updateRevision: revision => updates.push(revision),
    renderAssets: () => calls.push('render assets'),
    selectAsset: asset => calls.push(`select ${(asset as { asset_id: string }).asset_id}`),
    setPreview: preview => calls.push(`preview ${(preview as { preview: string }).preview}`),
    setReviewVisible: visible => calls.push(`visible ${visible}`),
    setCurrent: value => { current = value; },
    clearViewer: () => calls.push('clear viewer'),
    setWizardStep: step => steps.push(step),
    readiness: result => result === null ? 'NOT_CONFIRMED' : 'READY',
    resolveAsset: (_result, assets) => Array.isArray(assets) ? assets[0] : undefined,
    localizedError: message => new Error(message()),
    translate: key => key,
    report: render => calls.push(render()),
    run: async action => { await action(); },
  });
  return {
    actions,
    calls,
    updates,
    steps,
    get current() { return current; },
    changeGeneration() { generation += 1; },
  };
}

test('confirms a reviewed merge, selects its stored asset and advances by readiness', async () => {
  const state = fixture();
  await state.actions.confirm();

  assert.deepEqual(state.calls, [
    '/projects/project-1/multiscan/workflow-1/confirm',
    '/projects/project-1/assets',
    '/projects/project-1/assets/merged-1/preview?max_points=5000',
    'render assets',
    'select merged-1',
    'preview merged preview',
    'visible false',
    'workflow.alignmentSaved',
  ]);
  assert.deepEqual(state.updates, [4]);
  assert.deepEqual(state.steps, [2, 3]);
  assert.equal(state.current, null);
});

test('ignores a confirmation after the project selection changes during the request', async () => {
  const state = fixture(true);
  await state.actions.confirm();

  assert.deepEqual(state.updates, []);
  assert.deepEqual(state.steps, []);
  assert.deepEqual(state.calls, ['/projects/project-1/multiscan/workflow-1/confirm']);
});

test('cancels the persisted review and clears the viewer only after server confirmation', async () => {
  const state = fixture();
  await state.actions.cancel();

  assert.deepEqual(state.calls, [
    '/projects/project-1/multiscan/workflow-1/confirm',
    'visible false',
    'clear viewer',
    'app.module.alignment.proposal.cancelled.original.scans.remain.in.the',
  ]);
  assert.deepEqual(state.updates, [4]);
  assert.equal(state.current, null);
});
