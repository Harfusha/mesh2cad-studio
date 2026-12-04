import assert from 'node:assert/strict';
import test from 'node:test';
import { derivePhotoPoseControlState, type PhotoPoseControlState } from '../web/dist/app/photo-pose-controls.mjs';

const annotation = (assetId: string, count: number) => ({
  geometry_link: { asset_id: assetId },
  scan_correspondences: Array.from({ length: count }, () => ({})),
});

const ready: PhotoPoseControlState = {
  annotations: [],
  cameraPoseProposal: { status: 'READY_FOR_REVIEW', pose_review_sha256: 'digest' },
  confirmedPoseWorkflowId: null,
};

test('one calibrated source enables estimate and explicit pose confirmation', () => {
  const result = derivePhotoPoseControlState({ ...ready, annotations: [annotation('asset-a', 6)] }, 'asset-a', '', []);
  assert.deepEqual(result, {
    registrationHidden: true,
    registrationValue: '',
    estimateHidden: false,
    estimateDisabled: false,
    confirmationHidden: false,
    confirmationDisabled: false,
    projectionHidden: true,
    projectionDisabled: true,
  });
});

test('multiple sources require a selected confirmed registration covering every source', () => {
  const state = { ...ready, annotations: [annotation('asset-a', 3), annotation('asset-b', 3)] };
  const registrations = [
    { workflow_id: 'partial', source_asset_ids: ['asset-a'] },
    { workflow_id: 'covering', source_asset_ids: ['asset-a', 'asset-b'] },
  ];
  const unselected = derivePhotoPoseControlState(state, 'asset-a', '', registrations);
  assert.equal(unselected.registrationHidden, false);
  assert.equal(unselected.estimateDisabled, true);

  const selected = derivePhotoPoseControlState(state, 'asset-a', 'covering', registrations);
  assert.equal(selected.registrationValue, 'covering');
  assert.equal(selected.estimateDisabled, false);
});

test('invalid registration clears and cannot unlock estimate', () => {
  const state = { ...ready, annotations: [annotation('asset-a', 6), annotation('asset-b', 1)] };
  const result = derivePhotoPoseControlState(state, 'asset-a', 'partial', [
    { workflow_id: 'partial', source_asset_ids: ['asset-a'] },
  ]);
  assert.equal(result.registrationValue, '');
  assert.equal(result.estimateDisabled, true);
});

test('approved pose hides confirmation and gates projection on asset and annotations', () => {
  const approved: PhotoPoseControlState = {
    ...ready,
    annotations: [annotation('asset-a', 6)],
    confirmedPoseWorkflowId: 'workflow-1',
  };
  const unavailable = derivePhotoPoseControlState(approved, '', '', []);
  assert.equal(unavailable.confirmationHidden, true);
  assert.equal(unavailable.confirmationDisabled, true);
  assert.equal(unavailable.projectionHidden, false);
  assert.equal(unavailable.projectionDisabled, true);

  assert.equal(derivePhotoPoseControlState(approved, 'asset-a', '', []).projectionDisabled, false);
});

test('missing or unapproved pose keeps approval actions hidden', () => {
  const result = derivePhotoPoseControlState({ annotations: [], cameraPoseProposal: null }, 'asset-a', '', []);
  assert.equal(result.confirmationHidden, true);
  assert.equal(result.confirmationDisabled, true);
  assert.equal(result.projectionHidden, true);
  assert.equal(result.projectionDisabled, true);
});
