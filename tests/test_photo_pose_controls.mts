import assert from 'node:assert/strict';
import test from 'node:test';
import { derivePhotoPoseControlState, updatePhotoPoseControls, type PhotoPoseControlElements, type PhotoPoseControlState } from '../web/dist/app/photo-pose-controls.mjs';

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

test('malformed annotations cannot unlock camera pose estimation', () => {
  const state = {
    annotations: [null, 'invalid', { geometry_link: { asset_id: 'asset-a' }, scan_correspondences: 'six' }],
    cameraPoseProposal: null,
  } as unknown as PhotoPoseControlState;
  const result = derivePhotoPoseControlState(state, 'asset-a', '', []);
  assert.equal(result.estimateHidden, true);
  assert.equal(result.estimateDisabled, true);
  assert.equal(result.projectionDisabled, true);
});

test('malformed pose proposal metadata cannot enable confirmation', () => {
  const state = {
    annotations: [annotation('asset-a', 6)],
    cameraPoseProposal: { status: 'READY_FOR_REVIEW', pose_review_sha256: 12 },
    confirmedPoseWorkflowId: null,
  } as unknown as PhotoPoseControlState;
  const result = derivePhotoPoseControlState(state, 'asset-a', '', []);
  assert.equal(result.confirmationHidden, false);
  assert.equal(result.confirmationDisabled, true);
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

test('applies registration and approval state to the photo pose controls', () => {
  const estimate = { hidden: true, disabled: true } as HTMLButtonElement;
  const confirm = { hidden: true, disabled: true } as HTMLButtonElement;
  const projection = { hidden: true, disabled: true } as HTMLButtonElement;
  const registration = Object.assign({ value: 'covering' }, {
    _registrations: [{ workflow_id: 'covering', source_asset_ids: ['asset-a', 'asset-b'] }],
  }) as HTMLSelectElement & { _registrations: { workflow_id: string; source_asset_ids: string[] }[] };
  const label = { hidden: true } as HTMLLabelElement;
  const elements: PhotoPoseControlElements = {
    assetSelect: { value: 'asset-a' } as HTMLSelectElement,
    registration, registrationLabel: label, estimateButton: estimate,
    confirmButton: confirm, projectionButton: projection,
  };
  const state: PhotoPoseControlState = {
    annotations: [annotation('asset-a', 3), annotation('asset-b', 3)],
    cameraPoseProposal: { status: 'READY_FOR_REVIEW', pose_review_sha256: 'digest' },
  };

  updatePhotoPoseControls(state, elements);
  assert.equal(label.hidden, false);
  assert.equal(registration.value, 'covering');
  assert.equal(estimate.hidden, false);
  assert.equal(estimate.disabled, false);
  assert.equal(confirm.hidden, false);
  assert.equal(confirm.disabled, false);
  assert.equal(projection.hidden, true);

  updatePhotoPoseControls({ ...state, confirmedPoseWorkflowId: 'approved' }, elements);
  assert.equal(confirm.hidden, true);
  assert.equal(confirm.disabled, true);
  assert.equal(projection.hidden, false);
  assert.equal(projection.disabled, false);
});

test('does not mutate pose controls when the estimate button is missing', () => {
  const confirm = { hidden: false, disabled: false } as HTMLButtonElement;
  const elements: PhotoPoseControlElements = {
    assetSelect: null, registration: null, registrationLabel: null, estimateButton: null,
    confirmButton: confirm, projectionButton: null,
  };
  updatePhotoPoseControls({ annotations: [] }, elements);
  assert.deepEqual(confirm, { hidden: false, disabled: false });
});
