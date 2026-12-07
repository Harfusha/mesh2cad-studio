import assert from 'node:assert/strict';
import test from 'node:test';
import { buildCleaningConfirmationRequest, type CleaningConfirmationInput } from '../web/app/cleaning-confirmation-gate.mts';

const error = (key: string) => new Error(key);
const valid: CleaningConfirmationInput = {
  projectId: 'project-a', expectedRevision: 7, confirmed: true, axisDirty: false, facesConfirmed: true,
  workflow: { workflowId: 'workflow-a', kind: 'MANUAL_FIXTURE_CUT', proposalSha256: 'proposal-hash', proposalRevision: 7, meshMaskSha256: 'mask-hash' },
};

test('builds exact confirmation request bound to proposal and mesh mask', () => {
  assert.deepEqual(buildCleaningConfirmationRequest(valid, error), {
    path: '/projects/project-a/scan-cleaning/workflow-a/confirm',
    payload: { expected_revision: 7, confirmed: true, proposal_sha256: 'proposal-hash', mesh_mask_sha256: 'mask-hash' },
  });
});

test('refuses absent project, workflow, confirmation or dirty axis', () => {
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, projectId: undefined }, error), /review-again/);
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, workflow: undefined }, error), /review-again/);
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, confirmed: false }, error), /review-again/);
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, axisDirty: true }, error), /review-again/);
});

test('refuses stale or unbound proposal', () => {
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, expectedRevision: 8 }, error), /proposal-stale/);
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, workflow: { ...valid.workflow!, proposalSha256: '' } }, error), /proposal-stale/);
});

test('requires explicit face confirmation and mask for mesh workflows', () => {
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, facesConfirmed: false }, error), /face-confirmation/);
  const withoutMask = { workflowId: 'workflow-a', kind: 'MANUAL_FIXTURE_CUT', proposalSha256: 'proposal-hash', proposalRevision: 7 };
  assert.throws(() => buildCleaningConfirmationRequest({ ...valid, workflow: withoutMask }, error), /face-confirmation/);
});

test('outlier confirmation does not require mesh acknowledgement', () => {
  const workflow = { workflowId: 'workflow-a', kind: 'STATISTICAL_OUTLIER_REMOVAL', proposalSha256: 'proposal-hash', proposalRevision: 7 };
  assert.deepEqual(buildCleaningConfirmationRequest({ ...valid, workflow, facesConfirmed: false }, error), {
    path: '/projects/project-a/scan-cleaning/workflow-a/confirm',
    payload: { expected_revision: 7, confirmed: true, proposal_sha256: 'proposal-hash' },
  });
});
