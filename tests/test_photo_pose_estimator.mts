import assert from 'node:assert/strict';
import test from 'node:test';
import { createPhotoPoseEstimator, type PhotoPoseEstimateSnapshot } from '../web/dist/app/photo-pose-estimator.mjs';
import type { ApiClient } from '../web/dist/app/api-client.mjs';

const initial: PhotoPoseEstimateSnapshot = {
  projectId: 'project-1',
  photoId: 'photo-1',
  assetId: 'asset-1',
  registrationWorkflowId: null,
  enabled: true,
};

function harness(
  api: (path: string, method?: string, body?: unknown) => Promise<unknown>,
  current: () => PhotoPoseEstimateSnapshot = () => initial,
) {
  const statuses: string[] = [];
  const rendered: unknown[] = [];
  const applied: unknown[] = [];
  let disabled: boolean | undefined;
  let controlsUpdated = 0;
  const estimate = createPhotoPoseEstimator({
    api: api as ApiClient,
    current,
    isCurrent: snapshot => {
      const now = current();
      return now.projectId === snapshot.projectId && now.photoId === snapshot.photoId
        && now.assetId === snapshot.assetId && now.registrationWorkflowId === snapshot.registrationWorkflowId;
    },
    setButtonDisabled: value => { disabled = value; },
    applyResult: result => { applied.push(result); },
    renderResult: result => { rendered.push(result); },
    setStatus: message => { statuses.push(message); },
    translate: key => `localized:${key}`,
    updateControls: () => { controlsUpdated += 1; },
  });
  return {
    estimate,
    statuses,
    rendered,
    applied,
    disabled: () => disabled,
    controlsUpdated: () => controlsUpdated,
  };
}

test('posts current revision and source identity, applies ready result and restores controls', async () => {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const result = { status: 'READY_FOR_REVIEW', pose_review_sha256: 'digest' };
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 12 } : result;
  });

  await subject.estimate();

  assert.deepEqual(calls, [
    { path: '/projects/project-1' },
    {
      path: '/projects/project-1/reference-photos/photo-1/camera-pose',
      method: 'POST',
      body: { expected_revision: 12, asset_id: 'asset-1' },
    },
  ]);
  assert.deepEqual(subject.applied, [result]);
  assert.deepEqual(subject.rendered, [result]);
  assert.match(subject.statuses.at(-1)!, /ready.for.review/);
  assert.equal(subject.disabled(), true);
  assert.equal(subject.controlsUpdated(), 1);
});

test('uses covering registration instead of individual asset in the request', async () => {
  const snapshot = { ...initial, registrationWorkflowId: 'registration-1' };
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 5 } : { status: 'REVIEW_REQUIRED' };
  }, () => snapshot);

  await subject.estimate();

  assert.deepEqual(calls[1]?.body, { expected_revision: 5, registration_workflow_id: 'registration-1' });
  assert.match(subject.statuses.at(-1)!, /further.review/);
});

test('discards result after the photo or selected source changes', async () => {
  let snapshot = initial;
  let calls = 0;
  const subject = harness(async () => {
    calls += 1;
    if (calls === 1) return { revision: 2 };
    snapshot = { ...initial, assetId: 'asset-2' };
    return { status: 'READY_FOR_REVIEW' };
  }, () => snapshot);

  await subject.estimate();

  assert.equal(calls, 2);
  assert.deepEqual(subject.applied, []);
  assert.deepEqual(subject.rendered, []);
  assert.equal(subject.controlsUpdated(), 0);
});

test('turns request errors into safe failed results and restores current controls', async () => {
  const subject = harness(async () => { throw new Error('request detail'); });

  await subject.estimate();

  assert.deepEqual(subject.applied, []);
  assert.deepEqual(subject.rendered, [{ status: 'FAILED', question: 'request detail' }]);
  assert.equal(subject.statuses.at(-1), 'request detail');
  assert.equal(subject.controlsUpdated(), 1);
});

test('rejects malformed project revisions and does not submit an estimate', async () => {
  let calls = 0;
  const subject = harness(async () => { calls += 1; return { revision: '12' }; });

  await subject.estimate();

  assert.equal(calls, 1);
  assert.deepEqual(subject.rendered, [{ status: 'FAILED', question: 'localized:app.renderPhotoCameraPoseResult.the.camera.position.could.not.be.estimated' }]);
  assert.equal(subject.controlsUpdated(), 1);
});

test('does nothing when selected identity is incomplete or estimate is disabled', async () => {
  let calls = 0;
  const disabled = harness(async () => { calls += 1; return {}; }, () => ({ ...initial, enabled: false }));
  const missingAsset = harness(async () => { calls += 1; return {}; }, () => ({ ...initial, assetId: '' }));

  await disabled.estimate();
  await missingAsset.estimate();

  assert.equal(calls, 0);
  assert.equal(disabled.disabled(), undefined);
  assert.equal(disabled.controlsUpdated(), 0);
});
