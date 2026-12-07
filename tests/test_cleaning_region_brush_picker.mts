import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createCleaningRegionBrushPicker,
  type CleaningRegionBrushDependencies,
  type CleaningRegionBrushStroke,
} from '../web/app/cleaning-region-brush-picker.mts';

function fixture(overrides: Partial<CleaningRegionBrushDependencies> = {}) {
  let projectId: string | undefined = 'project-a';
  let assetId = 'asset-a';
  let generation = 10;
  let callback: ((point: readonly [number, number, number]) => boolean) | undefined;
  const strokes: { remove: CleaningRegionBrushStroke[]; keep: CleaningRegionBrushStroke[] } = { remove: [], keep: [] };
  const calls: unknown[][] = [];
  const deps: CleaningRegionBrushDependencies = {
    projectId: () => projectId,
    assetId: () => assetId,
    asset: () => ({ asset_id: 'asset-a', calibrated: true, sha256: 'digest-a' }),
    isOriginalRaw: () => true,
    cleaningKind: () => 'manual',
    radius: () => 0.5,
    generation: () => generation,
    resetRegions: () => { generation += 1; calls.push(['reset']); },
    loadPreview: async (id, options) => { calls.push(['preview', id, options]); return {}; },
    startMultiPointSelection: handler => { callback = handler; calls.push(['start']); return true; },
    role: () => 'remove',
    strokes: role => strokes[role],
    rememberStep: () => calls.push(['remember']),
    invalidateReview: options => { generation += 1; calls.push(['invalidate', options]); },
    renderStrokes: () => calls.push(['render']),
    showLimit: () => calls.push(['limit']),
    scrollToViewport: () => calls.push(['scroll']),
    reportStarted: () => calls.push(['report']),
    invalidInputError: reason => new Error(reason),
    unavailablePreviewError: () => new Error('preview'),
    ...overrides,
  };
  return {
    calls,
    strokes,
    pick: createCleaningRegionBrushPicker(deps),
    click(point: readonly [number, number, number]) { return callback?.(point); },
    changeProject(value: string | undefined) { projectId = value; },
    changeAsset(value: string) { assetId = value; },
    changeGeneration(value: number) { generation = value; },
  };
}

test('loads selected scan and records brush strokes in undoable reviewed state', async () => {
  const subject = fixture();
  await subject.pick();
  assert.equal(subject.click([1, 2, 3]), true);
  assert.equal(subject.click([4, 5, 6]), true);
  assert.deepEqual(subject.strokes.remove, [
    { center: [1, 2, 3], radius: 0.5 }, { center: [4, 5, 6], radius: 0.5 },
  ]);
  assert.deepEqual(subject.calls, [
    ['reset'], ['preview', 'asset-a', { cleaning: true, generation: 11 }], ['start'], ['scroll'], ['report'],
    ['remember'], ['invalidate', { keepPicker: true }], ['render'],
    ['remember'], ['invalidate', { keepPicker: true }], ['render'],
  ]);
});

test('requires original scan, calibration and positive brush radius', async () => {
  await assert.rejects(fixture({ projectId: () => undefined }).pick(), /project-asset/);
  await assert.rejects(fixture({ isOriginalRaw: () => false }).pick(), /original/);
  await assert.rejects(fixture({ asset: () => ({ asset_id: 'asset-a', calibrated: false }), cleaningKind: () => 'manual' }).pick(), /calibration/);
  await assert.rejects(fixture({ radius: () => 0 }).pick(), /radius/);
});

test('allows outlier brush on an uncalibrated original scan', async () => {
  const subject = fixture({ asset: () => ({ asset_id: 'asset-a', calibrated: false }), cleaningKind: () => 'outlier' });
  await subject.pick();
  assert.equal(subject.calls.some(call => call[0] === 'start'), true);
});

test('stops stale callback after project, asset or generation changes', async () => {
  const subject = fixture();
  await subject.pick();
  subject.changeAsset('asset-b');
  assert.equal(subject.click([1, 2, 3]), false);
  assert.equal(subject.strokes.remove.length, 0);
  const next = fixture();
  await next.pick();
  next.changeProject('project-b');
  assert.equal(next.click([1, 2, 3]), false);
  const last = fixture();
  await last.pick();
  last.changeGeneration(99);
  assert.equal(last.click([1, 2, 3]), false);
});

test('caps each brush role at 32 points and reports unavailable preview', async () => {
  const subject = fixture();
  await subject.pick();
  subject.strokes.remove.push(...Array.from({ length: 32 }, () => ({ center: [0, 0, 0] as const, radius: 0.5 })));
  assert.equal(subject.click([4, 5, 6]), true);
  assert.equal(subject.strokes.remove.length, 32);
  assert.equal(subject.calls.some(call => call[0] === 'limit'), true);
  await assert.rejects(fixture({ startMultiPointSelection: () => false }).pick(), /preview/);
});

test('does not start picker when scan preview is unavailable', async () => {
  const subject = fixture({ loadPreview: async () => null });
  await subject.pick();
  assert.equal(subject.calls.some(call => call[0] === 'start'), false);
});
