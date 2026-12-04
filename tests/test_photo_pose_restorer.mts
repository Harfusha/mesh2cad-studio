import assert from 'node:assert/strict';
import test from 'node:test';
import { createPhotoPoseRestorer, type PhotoPoseRestoreSnapshot } from '../web/app/photo-pose-restorer.mts';
import type { ApiClient } from '../web/app/api-client.mts';

const pose = { status: 'READY_FOR_REVIEW', asset_id: 'asset-1' };
const approval = {
  status: 'PHOTO_POSE_CONFIRMED',
  workflow_id: 'workflow-1',
  project_revision: 12,
  asset_id: 'asset-1',
  registration_workflow_id: null,
  pose,
};
const initial: PhotoPoseRestoreSnapshot = {
  projectId: 'project-1', photoId: 'photo-1', assetId: '', registrationWorkflowId: null,
};

function harness(
  api: (path: string) => Promise<unknown>,
  current: () => PhotoPoseRestoreSnapshot = () => initial,
  options: { assets?: string[]; registrations?: string[] } = {},
) {
  const statuses: string[] = [];
  const restored: Array<{ pose: unknown; workflowId: string; assetId: string; registrationWorkflowId: string | null }> = [];
  const rendered: unknown[] = [];
  let controlsUpdated = 0;
  const restore = createPhotoPoseRestorer({
    api: api as ApiClient,
    current,
    isPhotoCurrent: snapshot => current().projectId === snapshot.projectId && current().photoId === snapshot.photoId,
    isCurrent: snapshot => {
      const now = current();
      return now.projectId === snapshot.projectId && now.photoId === snapshot.photoId
        && now.assetId === snapshot.assetId && now.registrationWorkflowId === snapshot.registrationWorkflowId;
    },
    hasAsset: assetId => (options.assets ?? ['asset-1', 'asset-2']).includes(assetId),
    hasRegistration: workflowId => (options.registrations ?? ['registration-1']).includes(workflowId),
    applyApproval: (restoredPose, workflowId, assetId, registrationWorkflowId) => {
      restored.push({ pose: restoredPose, workflowId, assetId, registrationWorkflowId });
    },
    renderResult: result => { rendered.push(result); },
    setStatus: message => { statuses.push(message); },
    translate: key => `localized:${key}`,
    updateControls: () => { controlsUpdated += 1; },
  });
  return { restore, statuses, restored, rendered, controlsUpdated: () => controlsUpdated };
}

test('discovers and restores a confirmed pose with its saved source and registration', async () => {
  const calls: string[] = [];
  const subject = harness(async path => {
    calls.push(path);
    return calls.length === 1 ? { revision: 12 } : { ...approval, registration_workflow_id: 'registration-1' };
  });

  await subject.restore();

  assert.deepEqual(calls, [
    '/projects/project-1',
    '/projects/project-1/reference-photos/photo-1/camera-pose/confirmed?expected_revision=12',
  ]);
  assert.deepEqual(subject.restored, [{ pose, workflowId: 'workflow-1', assetId: 'asset-1', registrationWorkflowId: 'registration-1' }]);
  assert.deepEqual(subject.rendered, [pose]);
  assert.match(subject.statuses.at(-1)!, /confirmed.camera.estimate.is.saved/);
  assert.equal(subject.controlsUpdated(), 1);
});

test('keeps explicit conflicting source and registration selections', async () => {
  const sourceSelected = { ...initial, assetId: 'asset-2' };
  const registrationSelected = { ...initial, registrationWorkflowId: 'registration-2' };
  for (const snapshot of [sourceSelected, registrationSelected]) {
    const subject = harness(async path => path === '/projects/project-1'
      ? { revision: 12 }
      : { ...approval, asset_id: 'asset-1', registration_workflow_id: 'registration-1' }, () => snapshot);
    await subject.restore();
    assert.deepEqual(subject.restored, []);
    assert.deepEqual(subject.rendered, []);
  }
});

test('ignores stale response after either current photo or selection changes', async () => {
  let snapshot = initial;
  const sourceChange = harness(async path => {
    if (path === '/projects/project-1') return { revision: 3 };
    snapshot = { ...initial, assetId: 'asset-2' };
    return approval;
  }, () => snapshot);
  await sourceChange.restore();
  assert.deepEqual(sourceChange.restored, []);
  assert.equal(sourceChange.controlsUpdated(), 1);

  snapshot = initial;
  const photoChange = harness(async path => {
    if (path === '/projects/project-1') return { revision: 3 };
    snapshot = { ...initial, photoId: 'photo-2' };
    return approval;
  }, () => snapshot);
  await photoChange.restore();
  assert.deepEqual(photoChange.restored, []);
  assert.equal(photoChange.controlsUpdated(), 0);
});

test('rejects malformed revision, approval identity and unavailable selector options', async () => {
  const invalidCases: Array<{ project: unknown; response: unknown; assets?: string[]; registrations?: string[] }> = [
    { project: { revision: '12' }, response: approval },
    { project: { revision: 12 }, response: { ...approval, workflow_id: '' } },
    { project: { revision: 12 }, response: { ...approval, project_revision: 11 } },
    { project: { revision: 12 }, response: { ...approval, pose: { status: 'REVIEW_REQUIRED' } } },
    { project: { revision: 12 }, response: { ...approval, asset_id: 'asset-2', pose: { ...pose, asset_id: 'asset-1' } } },
    { project: { revision: 12 }, response: { ...approval, registration_workflow_id: 'missing' }, registrations: [] },
    { project: { revision: 12 }, response: approval, assets: [] },
  ];
  for (const item of invalidCases) {
    const subject = harness(async path => path === '/projects/project-1' ? item.project : item.response, () => initial, item);
    await subject.restore();
    assert.deepEqual(subject.restored, []);
    assert.equal(subject.controlsUpdated(), 1);
  }
});

test('does not report missing approval as an error and reports request failures', async () => {
  const missing = harness(async path => path === '/projects/project-1'
    ? { revision: 4 } : { status: 'NOT_CONFIRMED', project_revision: 4 });
  await missing.restore();
  assert.deepEqual(missing.statuses, []);

  const failed = harness(async () => { throw new Error('request detail'); });
  await failed.restore();
  assert.equal(failed.statuses.at(-1), 'request detail');
  assert.equal(failed.controlsUpdated(), 1);
});
