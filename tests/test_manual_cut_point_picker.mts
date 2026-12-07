import assert from 'node:assert/strict';
import test from 'node:test';
import { createManualCutPointPicker, type ManualCutPointPickerDependencies } from '../web/app/manual-cut-point-picker.mts';

function fixture(overrides: Partial<ManualCutPointPickerDependencies> = {}) {
  const calls: unknown[][] = [];
  let projectId: string | undefined = 'project-a';
  let assetId = 'asset-a';
  let generation = 2;
  let onPoint: ((point: readonly [number, number, number]) => void) | undefined;
  const deps: ManualCutPointPickerDependencies = {
    projectId: () => projectId,
    assetId: () => assetId,
    generation: () => generation,
    loadPreview: async (id, options) => { calls.push(['preview', id, options]); return {}; },
    startPointSelection: callback => { onPoint = callback; calls.push(['select']); return true; },
    setPoint: point => calls.push(['point', point]),
    markChanged: () => calls.push(['changed']),
    updateGizmo: () => calls.push(['gizmo']),
    scrollToViewport: () => calls.push(['scroll']),
    missingAssetError: () => new Error('Choose a source scan first.'),
    unavailablePreviewError: () => new Error('The scan preview is unavailable.'),
    ...overrides,
  };
  return {
    calls,
    pick: createManualCutPointPicker(deps),
    clickPoint(point: readonly [number, number, number]) { onPoint?.(point); },
    changeProject(id: string | undefined) { projectId = id; },
    changeAsset(id: string) { assetId = id; },
    changeGeneration(value: number) { generation = value; },
  };
}

test('loads the cleaning preview and applies the selected point to the cut inputs', async () => {
  const subject = fixture();
  await subject.pick();
  subject.clickPoint([1.25, 2.5, 3.75]);
  assert.deepEqual(subject.calls, [
    ['preview', 'asset-a', { cleaning: true, generation: 2 }], ['select'], ['scroll'],
    ['point', [1.25, 2.5, 3.75]], ['changed'], ['gizmo'],
  ]);
});

test('does not start selection when loading the cleaning preview returns no document', async () => {
  const subject = fixture({ loadPreview: async () => null });
  await subject.pick();
  assert.deepEqual(subject.calls, []);
});

test('ignores a point picked after the cleaning generation changes', async () => {
  const subject = fixture();
  await subject.pick();
  subject.changeGeneration(3);
  subject.clickPoint([1, 2, 3]);
  assert.equal(subject.calls.some(call => call[0] === 'point'), false);
});

test('fails clearly when a point cannot be selected in the viewer', async () => {
  const subject = fixture({ startPointSelection: () => false });
  await assert.rejects(subject.pick(), /scan preview is unavailable/);
});

test('requires a selected source scan', async () => {
  const subject = fixture({ assetId: () => '' });
  await assert.rejects(subject.pick(), /Choose a source scan/);
  assert.deepEqual(subject.calls, []);
});
