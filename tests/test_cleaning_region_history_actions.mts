import assert from 'node:assert/strict';
import test from 'node:test';
import { createCleaningRegionHistoryActions, type CleaningRegionHistoryDependencies } from '../web/app/cleaning-region-history-actions.mts';

function fixture(overrides: Partial<CleaningRegionHistoryDependencies> = {}) {
  let switched = true;
  let undone = true;
  const calls: unknown[][] = [];
  const actions = createCleaningRegionHistoryActions({
    controller: {
      switchAsset: assetId => { calls.push(['switch', assetId]); return switched; },
      remember: assetId => calls.push(['remember', assetId]),
      undo: assetId => { calls.push(['undo', assetId]); return undone; },
      clear: () => calls.push(['clear-history']),
    },
    incrementGeneration: () => calls.push(['generation']),
    cancelAreaSelection: () => calls.push(['cancel-area']),
    cancelPointSelection: () => calls.push(['cancel-point']),
    invalidateReview: () => calls.push(['invalidate']),
    renderStrokes: () => calls.push(['render']),
    clearHistorySelection: () => calls.push(['clear-selection']),
    reportFinished: () => calls.push(['report-finished']),
    ...overrides,
  });
  return {
    actions,
    calls,
    setSwitched(value: boolean) { switched = value; },
    setUndone(value: boolean) { undone = value; },
  };
}

test('switches asset by cancelling pickers, advancing generation and rendering', () => {
  const subject = fixture();
  subject.actions.reset('asset-b');
  assert.deepEqual(subject.calls, [
    ['switch', 'asset-b'], ['generation'], ['cancel-area'], ['cancel-point'], ['render'],
  ]);
});

test('does not disturb current picker state when same asset remains active', () => {
  const subject = fixture();
  subject.setSwitched(false);
  subject.actions.reset('asset-a');
  assert.deepEqual(subject.calls, [['switch', 'asset-a']]);
});

test('remembers and restores region state for selected asset', () => {
  const subject = fixture();
  subject.actions.remember('asset-a');
  subject.actions.undo('asset-a');
  assert.deepEqual(subject.calls, [
    ['remember', 'asset-a'], ['switch', 'asset-a'], ['generation'], ['cancel-area'], ['cancel-point'], ['render'],
    ['undo', 'asset-a'], ['invalidate'], ['render'],
  ]);
});

test('renders unchanged state without invalidating when no undo snapshot exists', () => {
  const subject = fixture();
  subject.setUndone(false);
  subject.actions.undo('asset-a');
  assert.deepEqual(subject.calls, [
    ['switch', 'asset-a'], ['generation'], ['cancel-area'], ['cancel-point'], ['render'], ['undo', 'asset-a'], ['render'],
  ]);
});

test('clears active asset regions after preserving undo state', () => {
  const subject = fixture();
  subject.actions.clear('asset-a', () => true, () => subject.calls.push(['clear-state']));
  assert.deepEqual(subject.calls, [
    ['switch', 'asset-a'], ['generation'], ['cancel-area'], ['cancel-point'], ['render'],
    ['remember', 'asset-a'], ['clear-state'], ['invalidate'], ['render'],
  ]);
});

test('does not save empty state as undo before clear', () => {
  const subject = fixture();
  subject.actions.clear('asset-a', () => false, () => subject.calls.push(['clear-state']));
  assert.equal(subject.calls.some(call => call[0] === 'remember'), false);
  assert.equal(subject.calls.some(call => call[0] === 'clear-state'), true);
});

test('clears all region history, active pickers and history selection', () => {
  const subject = fixture();
  subject.actions.clearAll();
  assert.deepEqual(subject.calls, [
    ['generation'], ['cancel-area'], ['cancel-point'], ['clear-history'], ['clear-selection'], ['render'],
  ]);
});

test('stops point and area selection before reporting completion', () => {
  const subject = fixture();
  subject.actions.stop();
  assert.deepEqual(subject.calls, [['cancel-point'], ['cancel-area'], ['report-finished']]);
});
