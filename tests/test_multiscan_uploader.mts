import assert from 'node:assert/strict';
import test from 'node:test';
import type {
  createMultiscanUploader as CreateMultiscanUploader,
  MultiscanUploaderDependencies,
} from '../web/app/multiscan-uploader.mts';

const { createMultiscanUploader } = await import(
  new URL('../web/dist/app/multiscan-uploader.mjs', import.meta.url).href
) as { createMultiscanUploader: typeof CreateMultiscanUploader };

test('multiscan upload refuses servers without the registration capability before creating a project', async () => {
  const calls: string[] = [];
  const reports: string[] = [];
  let action: Promise<void> = Promise.resolve();
  let generation = 0;
  const dependencies: MultiscanUploaderDependencies = {
    api: async path => {
      calls.push(path);
      return { capabilities: { multiscan_registration: false } };
    },
    element: () => null,
    bindText: element => element,
    translateOption: () => { throw new Error('No options should be created.'); },
    getProject: () => null,
    setProject: () => { throw new Error('No project should be created.'); },
    projectSelectionGeneration: () => 0,
    nextUploadGeneration: () => { generation += 1; return generation; },
    currentUploadGeneration: () => generation,
    revision: () => 0,
    updateRevision: () => { throw new Error('Revision should not change.'); },
    showProgress: () => { throw new Error('Upload should not start.'); },
    clearProgress: () => undefined,
    setPendingAssetIds: () => undefined,
    setPendingCalibratedIds: () => undefined,
    selectAsset: () => undefined,
    setWizardStep: () => undefined,
    updateWizardRunAvailability: () => undefined,
    setPreview: () => { throw new Error('Preview should not load.'); },
    originalScanAssetIds: () => [],
    confirmedCommonScanScale: () => null,
    onProjectCreated: () => undefined,
    report: render => reports.push(render()),
    run: async run => { action = Promise.resolve(run()).then(() => undefined); await action; },
  };

  createMultiscanUploader(dependencies)([
    { name: 'part.ply', slice: () => new Blob(['scan']) } as File,
  ]);
  await action;

  assert.deepEqual(calls, ['/version']);
  assert.equal(reports.length, 1);
});
