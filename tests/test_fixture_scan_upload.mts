import assert from 'node:assert/strict';
import test from 'node:test';
import { createFixtureScanUpload, type FixtureScanUploadDependencies } from '../web/app/fixture-scan-upload.mts';

function fixture(overrides: Partial<FixtureScanUploadDependencies> = {}) {
  const calls: unknown[][] = [];
  const deps: FixtureScanUploadDependencies = {
    projectId: () => 'project-a',
    file: () => ({ name: 'stand.ply', arrayBuffer: async () => new ArrayBuffer(4) }),
    revision: () => 7,
    partId: () => 'part-a',
    selectedAssetId: () => 'scan-a',
    upload: async (path, body) => { calls.push(['upload', path, body.byteLength]); return { revision: 8, asset_id: 'fixture-a' }; },
    updateRevision: value => calls.push(['revision', value]),
    refreshAssets: async () => { calls.push(['refresh']); },
    selectFixture: value => calls.push(['fixture', value]),
    selectPart: value => calls.push(['part', value]),
    selectAsset: value => calls.push(['asset', value]),
    reportSaved: () => calls.push(['report']),
    missingInputError: () => new Error('Choose a stand scan and project.'),
    ...overrides,
  };
  return { calls, upload: createFixtureScanUpload(deps) };
}

test('uploads stand scan and restores part and selected scan after asset refresh', async () => {
  const subject = fixture();
  await subject.upload();
  assert.deepEqual(subject.calls, [
    ['upload', '/projects/project-a/upload?expected_revision=7&filename=stand.ply', 4],
    ['revision', 8], ['refresh'], ['fixture', 'fixture-a'], ['part', 'part-a'], ['asset', 'scan-a'], ['report'],
  ]);
});

test('rejects upload when project or stand scan is missing', async () => {
  const noProject = fixture({ projectId: () => undefined });
  await assert.rejects(noProject.upload(), /Choose a stand scan and project/);
  assert.deepEqual(noProject.calls, []);
  const noFile = fixture({ file: () => null });
  await assert.rejects(noFile.upload(), /Choose a stand scan and project/);
  assert.deepEqual(noFile.calls, []);
});

test('rejects malformed upload receipts before changing revision or selection', async () => {
  const calls: unknown[][] = [];
  const subject = fixture({
    upload: async () => ({ revision: -1, asset_id: '' }),
    updateRevision: revision => { calls.push(['revision', revision]); },
    refreshAssets: async () => { calls.push(['refresh']); },
  });

  await assert.rejects(subject.upload(), /invalid receipt/);
  assert.deepEqual(calls, []);
});
