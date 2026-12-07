import assert from 'node:assert/strict';
import test from 'node:test';
import { createProjectMediaLoader, type ProjectMediaDependencies } from '../web/app/project-media-loader.mts';

function fixture(overrides: Partial<ProjectMediaDependencies> = {}) {
  const calls: unknown[][] = [];
  let project: { id: string } | null = { id: 'project-a' };
  let generation = 1;
  const deps: ProjectMediaDependencies = {
    currentProjectId: () => project?.id ?? '',
    currentProject: () => project,
    selectionGeneration: () => generation,
    readAssets: async id => { calls.push(['assets', id]); return [{ asset_id: 'scan-a' }]; },
    renderAssets: assets => calls.push(['render-assets', assets]),
    hasReferencePhotoGallery: () => true,
    readReferencePhotos: async id => { calls.push(['photos', id]); return { photos: ['photo-a'] }; },
    renderReferencePhotos: (result, id) => { calls.push(['render-photos', result, id]); return ['rendered']; },
    ...overrides,
  };
  return {
    calls,
    loader: createProjectMediaLoader(deps),
    selectProject(value: { id: string } | null) { project = value; generation++; },
  };
}

test('refreshes current project assets and preserves the returned list', async () => {
  const subject = fixture();
  const result = await subject.loader.refreshAssets();
  assert.deepEqual(result, [{ asset_id: 'scan-a' }]);
  assert.deepEqual(subject.calls, [['assets', 'project-a'], ['render-assets', [{ asset_id: 'scan-a' }]]]);
});

test('does not render a stale asset response after project selection changes', async () => {
  let finish!: (value: unknown) => void;
  const subject = fixture({ readAssets: () => new Promise(resolve => { finish = resolve; }) });
  const result = subject.loader.refreshAssets();
  subject.selectProject({ id: 'project-b' });
  finish([{ asset_id: 'stale' }]);
  assert.deepEqual(await result, []);
  assert.equal(subject.calls.some(call => call[0] === 'render-assets'), false);
});

test('refreshes and renders reference photos only for the current project', async () => {
  const subject = fixture();
  assert.deepEqual(await subject.loader.refreshReferencePhotos(), ['rendered']);
  assert.deepEqual(subject.calls, [['photos', 'project-a'], ['render-photos', { photos: ['photo-a'] }, 'project-a']]);
});

test('skips reference photo requests when project or gallery is unavailable', async () => {
  const absentGallery = fixture({ hasReferencePhotoGallery: () => false });
  assert.deepEqual(await absentGallery.loader.refreshReferencePhotos(), []);
  const noProject = fixture({ currentProject: () => null });
  assert.deepEqual(await noProject.loader.refreshReferencePhotos(), []);
  assert.deepEqual(absentGallery.calls, []);
  assert.deepEqual(noProject.calls, []);
});
