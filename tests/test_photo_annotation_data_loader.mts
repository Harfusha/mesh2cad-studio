import assert from 'node:assert/strict';
import test from 'node:test';
import {
  loadPhotoAnnotationData,
  type PhotoAnnotationDataLoaderInput,
} from '../web/app/photo-annotation-data-loader.mts';

const projectId = 'project-1';
const photoId = 'photo-1';

function harness(responses: unknown[], options: {
  current?: () => boolean;
  afterResponse?: (requestNumber: number) => void;
} = {}) {
  const paths: string[] = [];
  const events: unknown[] = [];
  let current = true;
  const input: PhotoAnnotationDataLoaderInput = {
    api: async path => {
      paths.push(path);
      const response = responses.shift();
      options.afterResponse?.(paths.length);
      if (response instanceof Error) throw response;
      return response;
    },
    projectId,
    photoId,
    isCurrent: options.current ?? (() => current),
    onAnnotations: annotations => { events.push(['annotations', annotations]); },
    onAssets: assets => { events.push(['assets', assets]); },
    onRegistrations: async registrations => { events.push(['registrations', registrations]); },
  };
  return {
    run: () => loadPhotoAnnotationData(input),
    paths,
    events,
    setCurrent: (value: boolean) => { current = value; },
  };
}

test('loads three project-scoped endpoints in order and narrows response records', async () => {
  const annotations = [{ id: 'annotation-1' }];
  const subject = harness([
    { annotations },
    [
      { asset_id: 'scan-1', original_name: 'scan.stl', calibrated: true },
      { asset_id: 'scan-2', original_name: 'raw.stl', calibrated: false },
      { asset_id: 4, original_name: 'invalid.stl', calibrated: true },
    ],
    { registrations: [
      { workflow_id: 'registration-1', source_asset_ids: ['scan-1', 'scan-2'] },
      { workflow_id: '', source_asset_ids: ['scan-1'] },
      { workflow_id: 'malformed', source_asset_ids: 'scan-1' },
    ] },
  ]);

  await subject.run();
  assert.deepEqual(subject.paths, [
    `/projects/${projectId}/reference-photos/${photoId}/annotations`,
    `/projects/${projectId}/assets`,
    `/projects/${projectId}/multiscan`,
  ]);
  assert.deepEqual(subject.events, [
    ['annotations', annotations],
    ['assets', {
      all: [
        { asset_id: 'scan-1', original_name: 'scan.stl', calibrated: true },
        { asset_id: 'scan-2', original_name: 'raw.stl', calibrated: false },
      ],
      calibrated: [{ asset_id: 'scan-1', original_name: 'scan.stl', calibrated: true }],
    }],
    ['registrations', [{ workflow_id: 'registration-1', source_asset_ids: ['scan-1', 'scan-2'] }]],
  ]);
});

test('stops after the photo becomes stale at each request boundary', async () => {
  const annotations = harness([{ annotations: [] }, [], { registrations: [] }]);
  const annotationsApi = annotations.run();
  annotations.setCurrent(false);
  await annotationsApi;
  assert.equal(annotations.paths.length, 1);
  assert.deepEqual(annotations.events, []);

  let current = true;
  const assets = harness([{ annotations: [] }, [], { registrations: [] }], {
    current: () => current,
    afterResponse: requestNumber => { if (requestNumber === 2) current = false; },
  });
  await assets.run();
  assert.equal(assets.paths.length, 2);
  assert.deepEqual(assets.events.map(event => (event as unknown[])[0]), ['annotations']);
});

test('handles malformed response envelopes as empty collections and stops stale registrations', async () => {
  const subject = harness([null, {}, { registrations: null }]);
  await subject.run();
  assert.deepEqual(subject.events, [
    ['annotations', []], ['assets', { all: [], calibrated: [] }], ['registrations', []],
  ]);

  let current = true;
  const stale = harness([{ annotations: [] }, [], { registrations: [{ workflow_id: 'registration-1', source_asset_ids: [] }] }], {
    current: () => current,
    afterResponse: requestNumber => { if (requestNumber === 3) current = false; },
  });
  await stale.run();
  assert.deepEqual(stale.events.map(event => (event as unknown[])[0]), ['annotations', 'assets']);
});

test('propagates API errors without emitting later stages', async () => {
  const failure = new Error('offline');
  const subject = harness([failure]);
  await assert.rejects(subject.run(), failure);
  assert.equal(subject.paths.length, 1);
  assert.deepEqual(subject.events, []);
});
