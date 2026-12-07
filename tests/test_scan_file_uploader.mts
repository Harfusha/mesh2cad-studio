import assert from 'node:assert/strict';
import test from 'node:test';
import {
  uploadScanFile,
  type ScanFileUploaderInput,
  type ScanProject,
} from '../web/app/scan-file-uploader.mts';

const file = { name: 'part scan.stl', size: 12, slice: () => new Blob(['scan']) };

function harness(responses: unknown[], options: { project?: ScanProject | null } = {}) {
  const paths: string[] = [];
  const events: string[] = [];
  const uploaded: unknown[] = [];
  let project = options.project ?? null;
  let current = true;
  let previewFailure: unknown;
  const input: ScanFileUploaderInput = {
    api: async (path, method, body, binary) => {
      paths.push(path);
      if (path.includes('/upload?')) {
        assert.equal(method, 'POST');
        assert.equal(binary, true);
        assert.ok(body instanceof Blob);
      }
      const response = responses.shift();
      if (response instanceof Error) throw response;
      return response;
    },
    file,
    currentProject: () => project,
    isCurrent: () => current,
    projectName: name => `Project ${name}`,
    applyCreatedProject: created => { project = created; events.push('project'); },
    applyUploadedAsset: async asset => { uploaded.push(asset); events.push('asset'); },
    hasReferencePhotoControl: () => true,
    refreshReferencePhotos: async () => { events.push('photos'); },
    uploadComplete: () => { events.push('complete'); },
    previewStarting: () => { events.push('preview-start'); },
    setPreview: () => { events.push('preview'); },
    previewFailed: error => { previewFailure = error; },
    invalidResponse: () => new Error('invalid response'),
  };
  return {
    run: () => uploadScanFile(input), paths, events, uploaded,
    setCurrent: (value: boolean) => { current = value; },
    project: () => project,
    previewFailure: () => previewFailure,
  };
}

const asset = {
  asset_id: 'asset-1', original_name: 'part scan.stl', revision: 8, calibrated: true,
  unit_metadata: { unit: 'mm' }, intake_metadata: { file_size_bytes: 12 },
};

test('uploads to current project with encoded name and returns preview summary', async () => {
  const subject = harness([asset, { bounds: { extents: [2, 3, 4] }, units: 'mm' }], {
    project: { id: 'project-1', name: 'Workshop', revision: 7 },
  });
  const result = await subject.run();
  assert.deepEqual(subject.paths, [
    '/projects/project-1/upload?expected_revision=7&filename=part%20scan.stl',
    '/projects/project-1/assets/asset-1/preview?max_points=3500',
  ]);
  assert.deepEqual(subject.events, ['asset', 'photos', 'complete', 'preview-start', 'preview']);
  assert.deepEqual(result, {
    asset,
    metadataScaleDetected: true,
    previewBounds: [2, 3, 4],
    previewUnits: 'mm',
  });
});

test('creates a project first and uses its validated revision for upload', async () => {
  const created = { id: 'project-new', name: 'Project part scan', revision: 0 };
  const subject = harness([created, asset, null]);
  const result = await subject.run();
  assert.deepEqual(subject.paths, [
    '/projects',
    '/projects/project-new/upload?expected_revision=0&filename=part%20scan.stl',
    '/projects/project-new/assets/asset-1/preview?max_points=3500',
  ]);
  assert.equal(subject.project()?.id, 'project-new');
  assert.equal(result?.metadataScaleDetected, true);
});

test('stops without applying a created project after selection becomes stale', async () => {
  const subject = harness([{ id: 'project-new', name: 'New', revision: 0 }, asset]);
  const createApi = subject.run();
  subject.setCurrent(false);
  assert.equal(await createApi, null);
  assert.deepEqual(subject.paths, ['/projects']);
  assert.deepEqual(subject.events, []);
});

test('rejects malformed project and upload receipts before applying them', async () => {
  const invalidProject = harness([{ id: 'project-new', name: 'New', revision: -1 }]);
  await assert.rejects(invalidProject.run(), /invalid response/);
  assert.deepEqual(invalidProject.events, []);

  const invalidAsset = harness([{ asset_id: 'asset-1', revision: Number.NaN }], {
    project: { id: 'project-1', name: 'Workshop', revision: 7 },
  });
  await assert.rejects(invalidAsset.run(), /invalid response/);
  assert.deepEqual(invalidAsset.events, []);

  const incompleteAsset = harness([{ asset_id: 'asset-1', original_name: 'part scan.stl', revision: 8 }], {
    project: { id: 'project-1', name: 'Workshop', revision: 7 },
  });
  await assert.rejects(incompleteAsset.run(), /invalid response/);
  assert.deepEqual(incompleteAsset.events, []);
});

test('preview failure remains nonfatal and stale upload never requests preview', async () => {
  const failure = new Error('preview unavailable');
  const failedPreview = harness([asset, failure], {
    project: { id: 'project-1', name: 'Workshop', revision: 7 },
  });
  const result = await failedPreview.run();
  assert.equal(failedPreview.previewFailure(), failure);
  assert.equal(result?.previewBounds, null);

  const stale = harness([asset], { project: { id: 'project-1', name: 'Workshop', revision: 7 } });
  const original = stale.run();
  stale.setCurrent(false);
  assert.equal(await original, null);
  assert.deepEqual(stale.events, []);
  assert.deepEqual(stale.paths, ['/projects/project-1/upload?expected_revision=7&filename=part%20scan.stl']);
});
