import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createReferencePhotoUploader,
  type ReferencePhotoUploadSnapshot,
} from '../web/app/reference-photo-uploader.mts';

interface UploadFile {
  name: string;
  arrayBuffer: () => Promise<ArrayBuffer>;
}

const initial: ReferencePhotoUploadSnapshot = {
  projectId: 'project-a', projectSelectionGeneration: 1, revision: 7,
};

function file(name: string): UploadFile {
  return { name, arrayBuffer: async () => new ArrayBuffer(1) };
}

function harness(
  api: (path: string, method?: string, body?: unknown, binary?: boolean) => Promise<unknown>,
  current: () => ReferencePhotoUploadSnapshot = () => initial,
) {
  const requests: Array<{ path: string; method?: string; body?: unknown; binary?: boolean }> = [];
  const revisions: number[] = [];
  const reports: string[] = [];
  let refreshCount = 0;
  const upload = createReferencePhotoUploader({
    api: async (path, method, body, binary) => {
      requests.push({ path, ...(method === undefined ? {} : { method }), ...(body === undefined ? {} : { body }), ...(binary === undefined ? {} : { binary }) });
      return api(path, method, body, binary);
    },
    current,
    isCurrent: snapshot => {
      const now = current();
      return now.projectId === snapshot.projectId && now.projectSelectionGeneration === snapshot.projectSelectionGeneration;
    },
    updateRevision: revision => { revisions.push(revision); },
    refreshReferencePhotos: async () => { refreshCount += 1; },
    localizedError: render => new Error(render()),
    translate: (key, params = {}) => `${key}:${params['p1'] ?? ''}`,
    report: render => { reports.push(render()); },
  });
  return { upload, requests, revisions, reports, refreshCount: () => refreshCount };
}

test('a photo batch stays bound to its starting project and revision', async () => {
  let snapshot = initial;
  const subject = harness(async (_path, _method, _body, binary) => {
    assert.equal(binary, true);
    if (subject.requests.length === 1) snapshot = { projectId: 'project-b', projectSelectionGeneration: 2, revision: 2 };
    return { revision: subject.requests.length + 7 };
  }, () => snapshot);

  await subject.upload([file('front.jpg'), file('side.jpg')]);

  assert.match(subject.requests[0]!.path, /^\/projects\/project-a\/reference-photos\?expected_revision=7/);
  assert.match(subject.requests[1]!.path, /^\/projects\/project-a\/reference-photos\?expected_revision=8/);
  assert.deepEqual(subject.revisions, []);
  assert.equal(subject.refreshCount(), 0);
  assert.deepEqual(subject.reports, []);
});

test('updates each revision, refreshes the current project and reports the batch', async () => {
  const subject = harness(async () => ({ revision: 8 }));

  await subject.upload([file('front photo.jpg')]);

  assert.match(subject.requests[0]!.path, /filename=front%20photo\.jpg$/);
  assert.deepEqual(subject.revisions, [8]);
  assert.equal(subject.refreshCount(), 1);
  assert.deepEqual(subject.reports, ['app.uploadReferencePhotos.photos.added.these.are.visual.references.not.scale:1']);
});

test('rejects malformed upload receipts and stops the remaining batch', async () => {
  let calls = 0;
  const subject = harness(async () => { calls += 1; return { revision: '8' }; });

  await assert.rejects(subject.upload([file('front.jpg'), file('side.jpg')]), /server.returned.an.invalid.project.revision/);

  assert.equal(calls, 1);
  assert.deepEqual(subject.revisions, []);
  assert.equal(subject.refreshCount(), 0);
});

test('requires a current project', async () => {
  const subject = harness(async () => ({ revision: 2 }), () => ({ ...initial, projectId: null }));

  await assert.rejects(subject.upload([file('front.jpg')]), /copy.upload.a.scan.first/);

  assert.deepEqual(subject.requests, []);
});
