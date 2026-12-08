import assert from 'node:assert/strict';
import test from 'node:test';
import { createAssetPreviewLoader, createScanViewLoadAction, type AssetPreviewDependencies, type ScanViewLoadDependencies } from '../web/app/asset-preview-loader.mts';

interface Deferred<T> { promise: Promise<T>; resolve(value: T): void }
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(accept => { resolve = accept; });
  return { promise, resolve };
}

function fixture(overrides: Partial<AssetPreviewDependencies> = {}) {
  const calls: unknown[][] = [];
  let project: string | undefined = 'project-a';
  let projectGeneration = 1;
  let candidateGeneration = 1;
  let previewGeneration = 0;
  let cleaningGeneration = 2;
  let selectedAsset: string | undefined = 'asset-a';
  const deps: AssetPreviewDependencies = {
    projectId: () => project,
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    nextPreviewGeneration: () => ++previewGeneration,
    previewGeneration: () => previewGeneration,
    cleaningGeneration: () => cleaningGeneration,
    selectedAssetId: () => selectedAsset,
    invalidateCleaningReview: () => calls.push(['invalidate-cleaning']),
    resetCleaningRegions: () => calls.push(['reset-cleaning-regions']),
    requestPreview: async path => { calls.push(['request', path]); return { points: [1] }; },
    waitForViewer: async () => ({ setPreview: document => calls.push(['preview', document]) }),
    renderCleaningRegions: () => calls.push(['render-cleaning-regions']),
    missingSelectionError: () => new Error('Select a project and scan first.'),
    ...overrides,
  };
  return {
    calls,
    load: createAssetPreviewLoader(deps),
    setProject(value: string | undefined) { project = value; },
    setProjectGeneration(value: number) { projectGeneration = value; },
    setCandidateGeneration(value: number) { candidateGeneration = value; },
    setCleaningGeneration(value: number) { cleaningGeneration = value; },
    setSelectedAsset(value: string | undefined) { selectedAsset = value; },
  };
}

test('loads selected scan with cleaning invalidation and preview rendering', async () => {
  const subject = fixture();
  const result = await subject.load('asset-a');
  assert.deepEqual(result, { points: [1] });
  assert.deepEqual(subject.calls, [
    ['invalidate-cleaning'], ['reset-cleaning-regions'],
    ['request', '/projects/project-a/assets/asset-a/preview?max_points=3000'],
    ['preview', { points: [1] }], ['render-cleaning-regions'],
  ]);
});

test('requests scan-frame preview without invalidating the active cleaning review', async () => {
  const subject = fixture();
  await subject.load('asset-a', { cleaning: true, generation: 2 });
  assert.deepEqual(subject.calls, [
    ['reset-cleaning-regions'],
    ['request', '/projects/project-a/assets/asset-a/preview?max_points=3000&scan_frame=true'],
    ['preview', { points: [1] }], ['render-cleaning-regions'],
  ]);
});

test('waits for viewer readiness before applying the loaded scan preview', async () => {
  const viewer = deferred<{ setPreview(document: unknown): void }>();
  const subject = fixture({ waitForViewer: () => viewer.promise });
  const result = subject.load('asset-a');

  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(subject.calls, [
    ['invalidate-cleaning'], ['reset-cleaning-regions'],
    ['request', '/projects/project-a/assets/asset-a/preview?max_points=3000'],
  ]);

  viewer.resolve({ setPreview: document => subject.calls.push(['preview', document]) });
  assert.deepEqual(await result, { points: [1] });
  assert.deepEqual(subject.calls.slice(-2), [
    ['preview', { points: [1] }], ['render-cleaning-regions'],
  ]);
});

test('does not apply an awaited viewer preview after project selection changes', async () => {
  const viewer = deferred<{ setPreview(document: unknown): void }>();
  const subject = fixture({ waitForViewer: () => viewer.promise });
  const result = subject.load('asset-a');
  await new Promise(resolve => setImmediate(resolve));
  subject.setProjectGeneration(2);
  viewer.resolve({ setPreview: document => subject.calls.push(['preview', document]) });
  assert.equal(await result, null);
  assert.equal(subject.calls.some(call => call[0] === 'preview'), false);
});

test('rejects missing project or scan selection', async () => {
  const subject = fixture();
  subject.setProject(undefined);
  await assert.rejects(subject.load('asset-a'), /Select a project/);
  subject.setProject('project-a');
  await assert.rejects(subject.load(undefined), /Select a project/);
});

function scanViewActionFixture(overrides: Partial<ScanViewLoadDependencies> = {}) {
  const calls: unknown[][] = [];
  const deps: ScanViewLoadDependencies = {
    hasSelection: () => true,
    assetId: () => 'asset-a',
    loadAssetPreview: async assetId => { calls.push(['load', assetId]); return { points: [1] }; },
    displayedCount: () => 42,
    missingSelectionError: () => new Error('Select a project and scan first.'),
    translate: key => key,
    report: render => calls.push(['report', render()]),
    ...overrides,
  };
  return { calls, load: createScanViewLoadAction(deps) };
}

test('loads selected scan and reports displayed point count', async () => {
  const subject = scanViewActionFixture();
  await subject.load();
  assert.deepEqual(subject.calls, [
    ['load', 'asset-a'],
    ['report', 'app.module.scan.preview42app.module.points.dimensions.are.approximate'],
  ]);
});

test('does not report when preview becomes stale', async () => {
  const subject = scanViewActionFixture({ loadAssetPreview: async () => null });
  await subject.load();
  assert.deepEqual(subject.calls, []);
});

test('rejects scan preview without a project or selected scan', async () => {
  const subject = scanViewActionFixture({ hasSelection: () => false });
  await assert.rejects(subject.load(), /Select a project/);
  assert.deepEqual(subject.calls, []);
});
