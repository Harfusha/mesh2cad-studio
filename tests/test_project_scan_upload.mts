import assert from 'node:assert/strict';
import test from 'node:test';
import { createProjectScanUpload } from '../web/dist/app/project-scan-upload.mjs';

function fixture() {
  let projectId: string | null = 'project-1';
  let generation = 9;
  let revision = 12;
  let selectedAssetId: string | null = null;
  let switchProjectOnResponse = false;
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  const selectedAssets: unknown[] = [];
  const reports: string[] = [];
  let refreshCount = 0;
  let file: { name: string; slice(): Blob } | null = {
    name: 'scan one.ply',
    slice: () => new Blob(['ply-data']),
  };
  const action = createProjectScanUpload({
    projectId: () => projectId,
    projectGeneration: () => generation,
    file: () => file,
    revision: () => revision,
    updateRevision: value => { revision = value; },
    api: async (path, method, body, binary) => {
      calls.push([path, method, body, binary]);
      const response = responses.shift();
      if (switchProjectOnResponse) {
        projectId = 'project-2';
        generation++;
      }
      return response;
    },
    refreshAssets: async () => { refreshCount++; },
    setSelectedAssetId: value => { selectedAssetId = value; },
    selectAsset: value => selectedAssets.push(value),
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    report: render => reports.push(render()),
    localizedError: render => new Error(render()),
    invalidResponse: () => new Error('INVALID_UPLOAD_RESPONSE'),
  });
  return {
    action, calls, responses, selectedAssets, reports,
    state: () => ({ projectId, generation, revision, selectedAssetId, refreshCount }),
    setFile(value: typeof file) { file = value; },
    setProjectId(value: string | null) { projectId = value; },
    switchProjectOnResponse() { switchProjectOnResponse = true; },
  };
}

test('upload posts a Blob, refreshes the project, and selects the validated original asset', async () => {
  const state = fixture();
  state.responses.push({ asset_id: 'asset-1', revision: 13, sha256: 'a'.repeat(64), point_count: 150 });
  await state.action.upload();
  const [path, method, body, binary] = state.calls[0] ?? [];
  assert.equal(path, '/projects/project-1/upload?expected_revision=12&filename=scan%20one.ply');
  assert.equal(method, 'POST');
  assert.ok(body instanceof Blob);
  assert.equal(binary, true);
  assert.deepEqual(state.selectedAssets, [{
    asset_id: 'asset-1', sha256: 'a'.repeat(64), original_name: 'scan one.ply', calibrated: false,
  }]);
  assert.deepEqual(state.state(), {
    projectId: 'project-1', generation: 9, revision: 13, selectedAssetId: 'asset-1', refreshCount: 1,
  });
  assert.match(state.reports[0] ?? '', /original.scan.saved.*150/);
});

test('upload requires a selected project and a file', async () => {
  const state = fixture();
  state.setFile(null);
  await assert.rejects(state.action.upload(), /choose.a.scan/);
  state.setFile({ name: 'scan.ply', slice: () => new Blob() });
  state.setProjectId(null);
  await assert.rejects(state.action.upload(), /create.or.open.a.project/);
  assert.equal(state.calls.length, 0);
});

test('invalid upload response never changes project or scan selection', async () => {
  const state = fixture();
  state.responses.push({ asset_id: '', revision: 13, sha256: 'bad', point_count: -1 });
  await assert.rejects(state.action.upload(), /INVALID_UPLOAD_RESPONSE/);
  assert.equal(state.state().revision, 12);
  assert.equal(state.state().selectedAssetId, null);
  assert.equal(state.state().refreshCount, 0);
});

test('upload response is discarded if project selection changes during the request', async () => {
  const state = fixture();
  state.switchProjectOnResponse();
  state.responses.push({ asset_id: 'asset-1', revision: 13, sha256: 'b'.repeat(64), point_count: 150 });
  await state.action.upload();
  assert.equal(state.state().projectId, 'project-2');
  assert.equal(state.state().revision, 12);
  assert.equal(state.state().selectedAssetId, null);
  assert.equal(state.state().refreshCount, 0);
});
