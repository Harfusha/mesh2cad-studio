import assert from 'node:assert/strict';
import test from 'node:test';
import { createPhotoPoseConfirmer, type PhotoPoseConfirmationSnapshot } from '../web/dist/app/photo-pose-confirmer.mjs';
import type { ApiClient } from '../web/dist/app/api-client.mjs';

const proposal = { status: 'READY_FOR_REVIEW', project_revision: 12, pose_review_sha256: 'digest-1' };
const initial: PhotoPoseConfirmationSnapshot = {
  projectId: 'project-1',
  photoId: 'photo-1',
  assetId: 'asset-1',
  registrationWorkflowId: null,
  proposal,
  enabled: true,
};

function harness(
  api: (path: string, method?: string, body?: unknown) => Promise<unknown>,
  current: () => PhotoPoseConfirmationSnapshot = () => initial,
) {
  const statuses: string[] = [];
  const confirmations: Array<{ workflowId: string; revision: number }> = [];
  let disabled: boolean | undefined;
  let controlsUpdated = 0;
  const confirm = createPhotoPoseConfirmer({
    api: api as ApiClient,
    current,
    isPhotoCurrent: snapshot => current().projectId === snapshot.projectId && current().photoId === snapshot.photoId,
    isCurrent: snapshot => {
      const now = current();
      return now.projectId === snapshot.projectId && now.photoId === snapshot.photoId
        && now.assetId === snapshot.assetId && now.registrationWorkflowId === snapshot.registrationWorkflowId
        && now.proposal === snapshot.proposal;
    },
    setButtonDisabled: value => { disabled = value; },
    applyConfirmation: (workflowId, revision) => { confirmations.push({ workflowId, revision }); },
    setStatus: message => { statuses.push(message); },
    translate: key => `localized:${key}`,
    updateControls: () => { controlsUpdated += 1; },
  });
  return {
    confirm,
    statuses,
    confirmations,
    disabled: () => disabled,
    controlsUpdated: () => controlsUpdated,
  };
}

test('requires explicit approval and submits current revision plus exact proposal digest', async () => {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 12 } : { workflow_id: 'workflow-1', revision: 13 };
  });

  await subject.confirm();

  assert.deepEqual(calls, [
    { path: '/projects/project-1' },
    {
      path: '/projects/project-1/reference-photos/photo-1/camera-pose/confirm',
      method: 'POST',
      body: { expected_revision: 12, pose_review_sha256: 'digest-1', user_confirmed: true, asset_id: 'asset-1' },
    },
  ]);
  assert.deepEqual(subject.confirmations, [{ workflowId: 'workflow-1', revision: 13 }]);
  assert.equal(subject.controlsUpdated(), 1);
});

test('uses selected registration and refuses confirmation when project revision changed', async () => {
  const snapshot = { ...initial, registrationWorkflowId: 'registration-1' };
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return { revision: 14 };
  }, () => snapshot);

  await subject.confirm();

  assert.equal(calls.length, 1);
  assert.match(subject.statuses.at(-1)!, /project.changed/);
  assert.deepEqual(subject.confirmations, []);
});

test('does not confirm malformed, unapproved or disabled proposal state', async () => {
  let calls = 0;
  const invalidCases: PhotoPoseConfirmationSnapshot[] = [
    { ...initial, enabled: false },
    { ...initial, proposal: { ...proposal, status: 'REVIEW_REQUIRED' } },
    { ...initial, proposal: { ...proposal, pose_review_sha256: '' } },
    { ...initial, proposal: { ...proposal, project_revision: '12' } },
  ];
  for (const snapshot of invalidCases) {
    await harness(async () => { calls += 1; return {}; }, () => snapshot).confirm();
  }
  assert.equal(calls, 0);
});

test('discards server approval after selection changes and does not change local state', async () => {
  let snapshot = initial;
  const subject = harness(async (path) => {
    if (path === '/projects/project-1') return { revision: 12 };
    snapshot = { ...initial, assetId: 'asset-2' };
    return { workflow_id: 'workflow-1', revision: 13 };
  }, () => snapshot);

  await subject.confirm();

  assert.deepEqual(subject.confirmations, []);
  assert.equal(subject.controlsUpdated(), 1);
});

test('rejects malformed confirmation receipts and reports request failures', async () => {
  const invalidReceipt = harness(async path => path === '/projects/project-1'
    ? { revision: 12 }
    : { workflow_id: 'workflow-1', revision: '13' });
  await invalidReceipt.confirm();
  assert.deepEqual(invalidReceipt.confirmations, []);
  assert.match(invalidReceipt.statuses.at(-1)!, /could.not.be.confirmed/);

  const requestFailure = harness(async () => { throw new Error('request detail'); });
  await requestFailure.confirm();
  assert.equal(requestFailure.statuses.at(-1), 'request detail');
  assert.equal(requestFailure.controlsUpdated(), 1);
});
