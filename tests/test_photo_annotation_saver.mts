import assert from 'node:assert/strict';
import test from 'node:test';
import { createPhotoAnnotationSaver, type PhotoAnnotationSaveSnapshot } from '../web/app/photo-annotation-saver.mts';
import type { ApiClient } from '../web/app/api-client.mts';

const polygon: readonly (readonly [number, number])[] = [[0.1, 0.2], [0.8, 0.2], [0.4, 0.9]];
const initial: PhotoAnnotationSaveSnapshot = {
  projectId: 'project-1', photoId: 'photo-1', polygon, correspondences: [],
  regionType: 'target_part', note: 'keep', assetId: 'asset-1', enabled: true,
};

function harness(
  api: (path: string, method?: string, body?: unknown) => Promise<unknown>,
  current: () => PhotoAnnotationSaveSnapshot = () => initial,
) {
  const statuses: string[] = [];
  const revisions: Array<{ projectId: string; revision: number }> = [];
  let clearCount = 0;
  let reloadCount = 0;
  let buttonDisabled: boolean | undefined;
  let updateCount = 0;
  const save = createPhotoAnnotationSaver({
    api: api as ApiClient,
    current,
    isProjectCurrent: snapshot => current().projectId === snapshot.projectId,
    isPhotoCurrent: snapshot => current().projectId === snapshot.projectId && current().photoId === snapshot.photoId,
    isCurrent: snapshot => JSON.stringify(current()) === JSON.stringify(snapshot),
    hasAsset: assetId => assetId === 'asset-1',
    setButtonDisabled: value => { buttonDisabled = value; },
    applyRevision: (projectId, revision) => { revisions.push({ projectId, revision }); },
    clearDraft: () => { clearCount += 1; },
    reloadEditor: async () => { reloadCount += 1; },
    setStatus: message => { statuses.push(message); },
    translate: key => `localized:${key}`,
    updateControls: () => { updateCount += 1; },
  });
  return {
    save, statuses, revisions, clearCount: () => clearCount, reloadCount: () => reloadCount,
    buttonDisabled: () => buttonDisabled, updateCount: () => updateCount,
  };
}

test('posts validated annotation at current revision and clears only after receipt', async () => {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const subject = harness(async (path, method, body) => {
    calls.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 7 } : { revision: 8 };
  });

  await subject.save();

  assert.deepEqual(calls, [
    { path: '/projects/project-1' },
    {
      path: '/projects/project-1/reference-photos/photo-1/annotations', method: 'POST',
      body: { expected_revision: 7, region_type: 'target_part', polygon, note: 'keep' },
    },
  ]);
  assert.deepEqual(subject.revisions, [{ projectId: 'project-1', revision: 8 }]);
  assert.equal(subject.clearCount(), 1);
  assert.equal(subject.reloadCount(), 1);
  assert.match(subject.statuses.at(-1)!, /annotation.saved.in.the.photo.only/);
  assert.equal(subject.updateCount(), 1);
});

test('binds correspondences to a selected project asset', async () => {
  const correspondences = Array.from({ length: 6 }, (_, index) => ({
    image_point: [index / 10, index / 10] as [number, number],
    scan_point_mm: [index, index + 1, index + 2] as [number, number, number],
  }));
  const calls: Array<{ path: string; body?: unknown }> = [];
  const subject = harness(async (path, _method, body) => {
    calls.push({ path, ...(body === undefined ? {} : { body }) });
    return calls.length === 1 ? { revision: 4 } : { revision: 5 };
  }, () => ({ ...initial, correspondences }));

  await subject.save();

  assert.deepEqual(calls[1]?.body, {
    expected_revision: 4, region_type: 'target_part', polygon, note: 'keep',
    asset_id: 'asset-1', scan_correspondences: correspondences,
  });
});

test('rejects invalid revision and unavailable source without losing draft', async () => {
  let calls = 0;
  const invalidRevision = harness(async () => { calls += 1; return { revision: '7' }; });
  await invalidRevision.save();
  assert.equal(calls, 1);
  assert.equal(invalidRevision.clearCount(), 0);
  assert.match(invalidRevision.statuses.at(-1)!, /could.not.be.saved/);

  const correspondences = Array.from({ length: 6 }, () => ({ image_point: [0.2, 0.3] as [number, number], scan_point_mm: [1, 2, 3] as [number, number, number] }));
  const missingSource = harness(async () => { calls += 1; return { revision: 2 }; }, () => ({ ...initial, correspondences, assetId: 'missing' }));
  await missingSource.save();
  assert.equal(calls, 1);
  assert.equal(missingSource.clearCount(), 0);
  assert.match(missingSource.statuses.at(-1)!, /choose.a.calibrated.scan/);
});

test('retains edits made while save is in flight and skips incomplete drafts', async () => {
  let snapshot = initial;
  const subject = harness(async path => {
    if (path === '/projects/project-1') return { revision: 1 };
    snapshot = { ...initial, note: 'newer edit' };
    return { revision: 2 };
  }, () => snapshot);
  await subject.save();
  assert.deepEqual(subject.revisions, [{ projectId: 'project-1', revision: 2 }]);
  assert.equal(subject.clearCount(), 0);
  assert.equal(subject.reloadCount(), 0);

  const incomplete = harness(async () => { throw new Error('must not run'); }, () => ({ ...initial, polygon: polygon.slice(0, 2) }));
  await incomplete.save();
  assert.equal(incomplete.buttonDisabled(), undefined);
});
