import assert from 'node:assert/strict';
import test from 'node:test';
import { invalidateSymmetryForCalibration } from '../web/app/cleaning-calibration-invalidation.mts';

const symmetryKinds = [
  'MIRROR_PLANE', 'MIRROR_CROSS', 'ROTATIONAL_AXIS', 'MANUAL_FIXTURE_CUT', 'MANUAL_FIXTURE_REGION',
];

function fixture(kind: string, assetId = 'scan-1') {
  const calls: string[] = [];
  const state = { cleanWorkflow: { asset_id: assetId, kind } };
  invalidateSymmetryForCalibration({
    state,
    invalidateCleaningReview: () => calls.push('invalidate'),
    clearCleaningExclusions: () => calls.push('clear-exclusions'),
    showScaleChanged: () => calls.push('show-message'),
  }, 'scan-1');
  return calls;
}

test('invalidates all calibration-sensitive cleaning proposals in order', () => {
  for (const kind of symmetryKinds) {
    assert.deepEqual(fixture(kind), ['invalidate', 'clear-exclusions', 'show-message']);
  }
});

test('keeps proposals for another asset or non-symmetry operation unchanged', () => {
  assert.deepEqual(fixture('MIRROR_PLANE', 'scan-2'), []);
  assert.deepEqual(fixture('REMOVE_COMPONENT'), []);
});
