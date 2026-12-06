import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createCandidatePreviewLoader,
  createCandidateModelPreviewLoader,
  type CandidatePreviewDependencies,
  type CandidatePreviewViewer,
} from '../web/dist/app/candidate-preview.mjs';

interface Deferred<T> { promise: Promise<T>; resolve(value: T): void; reject(error: Error): void }

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((accept, fail) => { resolve = accept; reject = fail; });
  return { promise, resolve, reject };
}

function harness(
  requestPreview: CandidatePreviewDependencies['requestPreview'],
  waitForViewer: CandidatePreviewDependencies['waitForViewer'],
) {
  let generation = 0;
  const calls: unknown[][] = [];
  const feedback: { key?: string; retry?: () => unknown }[] = [];
  const status = { textContent: '' } as unknown as Element;
  const viewer: CandidatePreviewViewer = {
    setPreview: preview => calls.push(['setPreview', preview]),
    setCadPreview: preview => calls.push(['setCadPreview', preview]),
    clearCadPreview: () => calls.push(['clearCadPreview']),
  };
  const dependencies: CandidatePreviewDependencies = {
    generation: () => generation,
    beginPreview: clearSource => {
      generation++;
      if (clearSource) calls.push(['clearSource']);
      feedback.push({ key: 'viewer.loadingModel' });
      return generation;
    },
    sourceAssetId: () => 'scan-a',
    assets: () => [],
    requestPreview,
    waitForViewer,
    restoreEvidence: candidate => calls.push(['restoreEvidence', candidate.candidate_id]),
    setFeedback: (key, retry) => feedback.push({ ...(key ? { key } : {}), ...(retry ? { retry } : {}) }),
    bindText: (element, render) => { (element as { textContent: string }).textContent = render(); },
    element: id => id === 'wizard-saved-status' ? status : null,
    translate: key => key,
  };
  return {
    calls,
    feedback,
    status,
    viewer,
    load: createCandidatePreviewLoader(dependencies),
    select: (selected: boolean) => { if (!selected) generation++; },
  };
}

const candidate = { candidate_id: 'candidate-a' };

test('candidate preview waits for both requests and viewer readiness before applying results', async () => {
  const source = deferred<unknown>();
  const cad = deferred<unknown>();
  const pendingViewer = deferred<CandidatePreviewViewer>();
  const requested: string[] = [];
  const instance = harness(path => {
    requested.push(path);
    return path.includes('/assets/') ? source.promise : cad.promise;
  }, () => pendingViewer.promise);
  const work = instance.load(candidate, 'project-a', 'candidate-a', () => true);

  assert.deepEqual(requested, [
    '/projects/project-a/assets/scan-a/preview?max_points=3000',
    '/projects/project-a/cad/candidates/candidate-a/preview',
  ]);
  source.resolve({ scan: true });
  cad.resolve({ cad: true });
  await new Promise<void>(resolve => setImmediate(resolve));
  assert.deepEqual(instance.calls, [['clearSource']]);

  pendingViewer.resolve(instance.viewer);
  await work;
  assert.deepEqual(instance.calls, [
    ['clearSource'], ['setPreview', { scan: true }], ['setCadPreview', { cad: true }],
    ['restoreEvidence', 'candidate-a'],
  ]);
});

test('stale candidate previews stop before waiting for the viewer', async () => {
  const source = deferred<unknown>();
  const cad = deferred<unknown>();
  let viewerWaits = 0;
  const instance = harness(
    path => path.includes('/assets/') ? source.promise : cad.promise,
    async () => { viewerWaits++; return instance.viewer; },
  );
  let selected = true;
  const work = instance.load(candidate, 'project-a', 'candidate-a', () => selected);
  selected = false;
  source.resolve({ scan: true });
  cad.resolve({ cad: true });

  await work;
  assert.equal(viewerWaits, 0);
  assert.deepEqual(instance.calls, [['clearSource']]);
});

test('partial preview failure keeps the available model and reports retryable scan status', async () => {
  const instance = harness(
    async path => {
      if (path.includes('/assets/')) throw new Error('scan unavailable');
      return { cad: true };
    },
    async () => instance.viewer,
  );

  await instance.load(candidate, 'project-a', 'candidate-a', () => true);
  assert.equal(instance.calls.some(([name]) => name === 'setPreview'), false);
  assert.equal(instance.calls.some(([name]) => name === 'setCadPreview'), true);
  assert.ok(instance.feedback.some(item => item.key === 'viewer.scanPreviewFailed' && item.retry));
  assert.match(instance.status.textContent, /model\.loaded\.for\.review/);
});

test('candidate CAD preview applies only after viewer readiness and restores current evidence', async () => {
  const pendingViewer = deferred<CandidatePreviewViewer>();
  const calls: string[] = [];
  const preview = { cad: true };
  let renderedCad: unknown;
  let previewGeneration = 0;
  const loader = createCandidateModelPreviewLoader({
    projectId: () => 'project-a',
    projectGeneration: () => 1,
    candidateGeneration: () => 1,
    previewGeneration: () => previewGeneration,
    beginPreview: () => ++previewGeneration,
    requestPreview: async () => preview,
    waitForViewer: () => pendingViewer.promise,
    currentCandidate: () => candidate,
    restoreEvidence: value => calls.push(`restoreEvidence:${value.candidate_id}`),
    clearCadPreview: () => calls.push('clearCadPreview'),
    setFeedback: key => calls.push(`feedback:${key ?? 'null'}`),
  });
  const work = loader('project-a', 'candidate-a');
  await new Promise<void>(resolve => setImmediate(resolve));
  assert.equal(calls.length, 0);

  const viewer: CandidatePreviewViewer = {
    setPreview: () => {},
    setCadPreview: (value: unknown) => { renderedCad = value; calls.push('setCadPreview'); },
  };
  pendingViewer.resolve(viewer);
  assert.equal(await work, preview);
  assert.equal(renderedCad, preview);
  assert.deepEqual(calls, ['setCadPreview', 'restoreEvidence:candidate-a', 'feedback:null']);
});

test('stale candidate CAD preview does not wait for or mutate a newer selection', async () => {
  let candidateGeneration = 1;
  let previewGeneration = 0;
  let viewerWaits = 0;
  const calls: unknown[][] = [];
  const loader = createCandidateModelPreviewLoader({
    projectId: () => 'project-a',
    projectGeneration: () => 1,
    candidateGeneration: () => candidateGeneration,
    previewGeneration: () => previewGeneration,
    beginPreview: () => ++previewGeneration,
    requestPreview: async () => ({ cad: true }),
    waitForViewer: async () => { viewerWaits++; return { setPreview() {}, setCadPreview() {} }; },
    currentCandidate: () => candidate,
    restoreEvidence: value => calls.push(['restoreEvidence', value.candidate_id]),
    clearCadPreview: () => calls.push(['clearCadPreview']),
    setFeedback: key => calls.push(['feedback', key ?? null]),
  });
  const work = loader('project-a', 'candidate-a');
  candidateGeneration++;

  assert.equal(await work, null);
  assert.equal(viewerWaits, 0);
  assert.deepEqual(calls, []);
});
