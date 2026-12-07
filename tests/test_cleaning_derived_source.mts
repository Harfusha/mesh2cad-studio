import assert from 'node:assert/strict';
import test from 'node:test';
import { createCleaningDerivedSourceAction } from '../web/dist/app/cleaning-derived-source.mjs';

interface Asset { asset_id: string; original_name: string }

function fixture() {
  let projectId: string | null = 'project-1';
  let currentAssetId: string | undefined = 'scan-original';
  let generation = 7;
  let response: unknown = { status: 'CREATED', revision: 5, asset_id: 'derived-1' };
  let assets: readonly Asset[] = [{ asset_id: 'derived-1', original_name: 'Derived model' }];
  let previewError = false;
  let apiHook: (() => void) | null = null;
  let previewHook: (() => void) | null = null;
  const calls: unknown[][] = [];
  const effects: unknown[][] = [];
  const reports: string[] = [];
  const action = createCleaningDerivedSourceAction({
    projectId: () => projectId,
    assetId: () => currentAssetId,
    generation: () => generation,
    revision: () => 4,
    api: async (path: string, method: 'POST', body: unknown): Promise<unknown> => {
      calls.push([path, method, body]);
      apiHook?.();
      return response;
    },
    updateRevision: value => effects.push(['revision', value]),
    localizedError: render => new Error(render()),
    translate: key => key,
    report: render => reports.push(render()),
    invalidateCleaningReview() { generation += 1; effects.push(['invalidate']); },
    async refreshAssets() { effects.push(['refresh-assets']); return assets; },
    setAssetSelection: value => effects.push(['select-value', value]),
    selectAsset: value => { currentAssetId = value.asset_id; effects.push(['select-asset', value.asset_id]); },
    resetCleaningRegions() { effects.push(['reset-regions']); },
    showDerivedAsset: name => effects.push(['show-derived', name]),
    selectManualCleaning() { effects.push(['manual']); },
    openCleaningWorkflow() { effects.push(['open-cleaning']); },
    setReviewMessage: render => effects.push(['review', render()]),
    async loadAssetPreview(assetId, expectedGeneration) {
      effects.push(['preview', assetId, expectedGeneration]);
      previewHook?.();
      if (previewError) throw new Error('preview unavailable');
    },
  });
  return {
    action, calls, effects, reports,
    setProject(value: string | null) { projectId = value; },
    setAsset(value: string | undefined) { currentAssetId = value; },
    setGeneration(value: number) { generation = value; },
    setResponse(value: unknown) { response = value; },
    setAssets(value: readonly Asset[]) { assets = value; },
    setPreviewError(value: boolean) { previewError = value; },
    setApiHook(value: () => void) { apiHook = value; },
    setPreviewHook(value: () => void) { previewHook = value; },
    get generation() { return generation; },
  };
}

test('derived source action preserves project, revision, selection and preview sequence', async () => {
  const state = fixture();
  await state.action('candidate-1');
  assert.deepEqual(state.calls, [[
    '/projects/project-1/cad/candidates/candidate-1/derived-source', 'POST', { expected_revision: 4 },
  ]]);
  assert.deepEqual(state.effects, [
    ['revision', 5], ['invalidate'], ['refresh-assets'], ['select-value', 'derived-1'],
    ['select-asset', 'derived-1'], ['reset-regions'], ['show-derived', 'Derived model'],
    ['manual'], ['open-cleaning'], ['review', 'app.useCandidateForCleaning.propose.or.select.a.boundary.for.the.next'],
    ['preview', 'derived-1', 8],
  ]);
  assert.match(state.reports[0] ?? '', /ready.for.further.manual.editing/);
});

test('malformed derived-source receipt fails before project state changes', async () => {
  const state = fixture();
  state.setResponse({ status: 'CREATED', revision: Number.NaN, asset_id: 'derived-1' });
  await assert.rejects(state.action('candidate-1'), /app.useCandidateForCleaning.the.model.could.not.be.prepared.for.further/);
  assert.deepEqual(state.effects, []);
});

test('derived source action stops after project changes while request is pending', async () => {
  const state = fixture();
  state.setApiHook(() => state.setProject('project-2'));
  await state.action('candidate-1');
  assert.deepEqual(state.effects, []);
  assert.deepEqual(state.reports, []);
});

test('derived source action rejects invalid status and missing or stale asset', async () => {
  const invalid = fixture();
  invalid.setResponse({ status: 'FAILED', revision: 4, asset_id: 'derived-1' });
  await assert.rejects(invalid.action('candidate-1'), /model.could.not.be.prepared/);
  assert.deepEqual(invalid.effects, []);

  const changed = fixture();
  changed.setApiHook(() => changed.setAsset('other-scan'));
  await changed.action('candidate-1');
  assert.equal(changed.effects.some(effect => effect[0] === 'refresh-assets'), false);
  assert.match(changed.reports[0] ?? '', /model.is.saved.in.the.project.select/);

  const missing = fixture();
  missing.setAssets([]);
  await assert.rejects(missing.action('candidate-1'), /derived.model.was.not.found/);
});

test('preview failure keeps derived model available and reports missing preview only while current', async () => {
  const state = fixture();
  state.setPreviewError(true);
  await state.action('candidate-1');
  assert.match(state.reports[0] ?? '', /model.is.ready.but.its.preview.could/);
  assert.equal(state.effects.some(effect => effect[0] === 'select-asset'), true);

  const stale = fixture();
  stale.setPreviewError(true);
  stale.setPreviewHook(() => stale.setGeneration(99));
  await stale.action('candidate-1');
  assert.deepEqual(stale.reports, []);
});
