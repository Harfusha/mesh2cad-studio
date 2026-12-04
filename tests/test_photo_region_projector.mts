import assert from 'node:assert/strict';
import test from 'node:test';
import { createPhotoRegionProjector, type PhotoRegionProjectionSnapshot } from '../web/app/photo-region-projector.mts';
import type { ApiClient } from '../web/app/api-client.mts';

const initial: PhotoRegionProjectionSnapshot = {
  projectId: 'project-1', photoId: 'photo-1', assetId: 'asset-1', registrationWorkflowId: null,
  confirmedPoseWorkflowId: 'pose-workflow-1', proposal: { status: 'READY_FOR_REVIEW' }, enabled: true,
};

function harness(
  api: (path: string, method?: string, body?: unknown) => Promise<unknown>,
  current: () => PhotoRegionProjectionSnapshot = () => initial,
) {
  const statuses: string[] = [];
  const rendered: unknown[] = [];
  let disabled: boolean | undefined;
  let controlsUpdated = 0;
  const project = createPhotoRegionProjector({
    api: api as ApiClient,
    current,
    isPhotoCurrent: snapshot => current().projectId === snapshot.projectId && current().photoId === snapshot.photoId,
    isCurrent: snapshot => {
      const now = current();
      return now.projectId === snapshot.projectId && now.photoId === snapshot.photoId
        && now.assetId === snapshot.assetId && now.registrationWorkflowId === snapshot.registrationWorkflowId
        && now.confirmedPoseWorkflowId === snapshot.confirmedPoseWorkflowId && now.proposal === snapshot.proposal;
    },
    setButtonDisabled: value => { disabled = value; },
    renderResult: result => { rendered.push(result); },
    setStatus: message => { statuses.push(message); },
    translate: key => `localized:${key}`,
    updateControls: () => { controlsUpdated += 1; },
  });
  return { project, statuses, rendered, disabled: () => disabled, controlsUpdated: () => controlsUpdated };
}

test('posts current revision, source and confirmed pose, then renders result', async () => {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const result = { status: 'READY_FOR_REVIEW', region_count: 2 };
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 12 } : result;
  });

  await subject.project();

  assert.deepEqual(calls, [
    { path: '/projects/project-1' },
    {
      path: '/projects/project-1/reference-photos/photo-1/region-projection', method: 'POST',
      body: { expected_revision: 12, asset_id: 'asset-1', confirmed_pose_workflow_id: 'pose-workflow-1' },
    },
  ]);
  assert.deepEqual(subject.rendered, [result]);
  assert.match(subject.statuses.at(-1)!, /projection.is.ready.for.review.geometry.is.unchanged/);
  assert.equal(subject.disabled(), true);
  assert.equal(subject.controlsUpdated(), 1);
});

test('uses registration source when selected and reports further review', async () => {
  const snapshot = { ...initial, registrationWorkflowId: 'registration-1' };
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 5 } : { status: 'REVIEW_REQUIRED' };
  }, () => snapshot);

  await subject.project();

  assert.deepEqual(calls[1]?.body, {
    expected_revision: 5, registration_workflow_id: 'registration-1', confirmed_pose_workflow_id: 'pose-workflow-1',
  });
  assert.match(subject.statuses.at(-1)!, /projection.needs.further.review/);
});

test('rejects malformed revision and displays request failures', async () => {
  const malformed = harness(async () => ({ revision: '12' }));
  await malformed.project();
  assert.deepEqual(malformed.rendered, [{ status: 'FAILED', question: 'localized:app.projectPhotoRegions.the.marked.regions.could.not.be.projected' }]);

  const failed = harness(async () => { throw new Error('request detail'); });
  await failed.project();
  assert.deepEqual(failed.rendered, [{ status: 'FAILED', question: 'request detail' }]);
  assert.equal(failed.statuses.at(-1), 'localized:app.projectPhotoRegions.the.marked.regions.could.not.be.projected');
  assert.equal(failed.controlsUpdated(), 1);
});

test('discards stale project results and never starts without confirmed pose', async () => {
  let snapshot = initial;
  let calls = 0;
  const stale = harness(async path => {
    calls += 1;
    if (path === '/projects/project-1') return { revision: 3 };
    snapshot = { ...initial, assetId: 'asset-2' };
    return { status: 'READY_FOR_REVIEW' };
  }, () => snapshot);
  await stale.project();
  assert.deepEqual(stale.rendered, []);
  assert.equal(stale.controlsUpdated(), 1);

  const noApproval = harness(async () => { calls += 1; return {}; }, () => ({ ...initial, confirmedPoseWorkflowId: null }));
  await noApproval.project();
  const disabled = harness(async () => { calls += 1; return {}; }, () => ({ ...initial, enabled: false }));
  await disabled.project();
  assert.equal(calls, 2);
  assert.equal(noApproval.disabled(), undefined);
  assert.equal(disabled.disabled(), undefined);
});
