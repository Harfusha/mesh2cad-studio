const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');

const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');

// Run the production functions, following the existing app.js VM test pattern.
// The substitutes below model only their DOM, API and presentation boundaries.
function section(start, end) {
  const first = app.indexOf(start);
  const last = app.indexOf(end, first + start.length);
  assert.ok(first >= 0 && last > first, `Missing production section: ${start}`);
  return app.slice(first, last);
}

const production = [
  section('async function loadCandidatePreviews(', 'function renderCandidate('),
  section('async function showCandidateResult(', 'async function uploadMultipleScans('),
  section("if($('wizard-model-select'))", "if($('wizard-scan-select'))"),
  section("if($('wizard-open-model'))", 'async function loadCandidatePreviews('),
].join('\n');

function deferred() {
  let resolve, reject;
  const promise = new Promise((accept, fail) => { resolve = accept; reject = fail; });
  return { promise, resolve, reject };
}

function fixture(api) {
  const mutations = [];
  const nodes = new Map();
  const record = (kind, ...values) => mutations.push([kind, ...values]);
  const $ = id => {
    if (!nodes.has(id)) {
      nodes.set(id, new Proxy({
        id, value: '', checked: false, dataset: {},
        setAttribute: (...args) => record('attribute', id, ...args),
        classList: { toggle: (...args) => record('class', id, ...args) },
      }, {
        set(node, key, value) { record('node', id, key, value); node[key] = value; return true; },
      }));
    }
    return nodes.get(id);
  };
  const context = {
    $, api,
    state: { project: { id: 'project-a', revision: 3, assets: [] }, candidate: null },
    projectSelectionGeneration: 1, candidateSelectionGeneration: 1, savedProjectGeneration: 1,
    candidatePreviewGeneration: 0,
    console: { warn() {} },
    t: key => key,
    bindText: (node, render) => { node.textContent = render(); },
    run: action => action(),
    updateRevision: value => { context.state.project.revision = value; record('revision', value); },
    renderCandidate: doc => { context.state.candidate = doc; record('candidate', doc.candidate_id); },
    showDownloads: artifacts => record('downloads', artifacts),
    renderWizardDownloads: doc => record('wizardDownloads', doc.candidate_id),
    refreshCandidates: async () => { record('refreshCandidates'); return []; },
    isOpenSurfaceCandidate: doc => doc.validation?.status === 'OPEN_SURFACE',
    setWizardResultCopy: doc => record('resultCopy', doc.candidate_id),
    setWizardStep: step => record('stage', step),
    report: message => record('report', message),
    window: {
      scan2cadViewer: Object.fromEntries([
        'setPreview', 'setCadPreview', 'setUnknownRegions', 'setObservedOpenBoundaries', 'setGeometryEvidence', 'clear', 'clearCadPreview',
      ].map(method => [method, value => record('viewer', method, value)])),
      Scan2CADErrorCopy: {
        candidateSourceAssetId: doc => doc.asset_id,
        mergeCandidateValidation: (stored, verified) => ({ ...stored, ...verified }),
        savedCandidateValidation: doc => doc.validation,
        metrologyStatusLabel: () => 'Unverified',
      },
      Scan2CADUnknownRegionGeometry: {
        candidateUnknownRegions: doc => [{ candidate: doc.candidate_id }],
        candidateObservedOpenBoundaries: () => [],
      },
    },
  };
  vm.runInNewContext(production, context, { filename: 'app-guided-selection.js' });
  $('wizard-model-select').value = 'candidate-a';
  mutations.length = 0;
  return { context, $, mutations };
}

function candidate() {
  return {
    candidate_id: 'candidate-a', asset_id: 'scan-a', revision: 4,
    validation: { status: 'VALID', volume_mm3: 125, geometry_evidence: { observed: true } },
    artifacts: { 'model.step': { id: 'artifact-a' } },
    metrology: { rms_deviation_mm: 0.25 }, primitives_detected_count: 2,
  };
}

function changeSelection(fixture, kind) {
  const { context, $ } = fixture;
  if (kind === 'project') {
    context.projectSelectionGeneration++;
    context.savedProjectGeneration++;
    context.state.project = { id: 'project-b', revision: 20, assets: [] };
  } else {
    $('wizard-model-select').value = 'candidate-b';
    // Use the actual handler: this must invalidate a reconstruction's selection.
    $('wizard-model-select').onchange();
  }
  context.state.candidate = { candidate_id: 'candidate-b' };
  fixture.mutations.length = 0;
}

for (const kind of ['project', 'candidate']) {
  test(`saved source and model previews cannot replace a newer ${kind} selection`, async () => {
    const source = deferred(), cad = deferred();
    const f = fixture(path => path.includes('/assets/') ? source.promise : cad.promise);
    const generation = f.context.savedProjectGeneration;
    const work = f.context.loadCandidatePreviews(candidate(), 'project-a', 'candidate-a', () =>
      f.context.state.project.id === 'project-a' &&
      f.context.savedProjectGeneration === generation &&
      f.$('wizard-model-select').value === 'candidate-a');
    changeSelection(f, kind);
    source.resolve({ scan: 'stale-source' });
    if (kind === 'candidate') cad.reject(new Error('Preview unavailable'));
    else cad.resolve({ cad: 'stale-model' });
    await work;
    assert.deepEqual(f.mutations, [], 'No stale preview, status, metric or download may be applied');
    assert.equal(f.context.state.candidate.candidate_id, 'candidate-b');
  });
}

test('current saved selection applies both previews only after their requests settle', async () => {
  const source = deferred(), cad = deferred();
  const requested = [];
  const f = fixture(path => { requested.push(path); return path.includes('/assets/') ? source.promise : cad.promise; });
  const work = f.context.loadCandidatePreviews(candidate(), 'project-a', 'candidate-a', () => true);
  assert.deepEqual(requested, [
    '/projects/project-a/assets/scan-a/preview?max_points=3000',
    '/projects/project-a/cad/candidates/candidate-a/preview',
  ]);
  assert.equal(f.mutations[0][1], 'clear', 'Previous source and model must be removed before loading another saved version');
  assert.equal(f.$('viewer-preview-feedback').textContent, 'viewer.loadingModel');
  f.mutations.length = 0;
  source.resolve({ scan: 'current-source' });
  await Promise.resolve();
  assert.deepEqual(f.mutations, []);
  cad.resolve({ cad: 'current-model' });
  await work;
  assert.deepEqual(f.mutations.filter(item => item[0] === 'viewer').map(item => item[1]),
    ['setPreview', 'setCadPreview', 'setUnknownRegions', 'setObservedOpenBoundaries', 'setGeometryEvidence']);
  assert.deepEqual(f.mutations[0][2], { scan: 'current-source' });
  assert.deepEqual(f.mutations[1][2], { cad: 'current-model' });
});

test('a failed current saved preview keeps the available preview and reports the missing one', async () => {
  const source = deferred(), cad = deferred();
  const f = fixture(path => path.includes('/assets/') ? source.promise : cad.promise);
  const work = f.context.loadCandidatePreviews(candidate(), 'project-a', 'candidate-a', () => true);
  source.reject(new Error('Source preview unavailable'));
  cad.resolve({ cad: 'current-model' });
  await work;
  assert.equal(f.mutations.some(item => item[0] === 'viewer' && item[1] === 'setPreview'), false);
  assert.equal(f.mutations.some(item => item[0] === 'viewer' && item[1] === 'setCadPreview'), true);
  assert.match(f.$('wizard-saved-status').textContent, /model\.loaded\.for\.review/);
});

for (const kind of ['project', 'candidate']) {
  for (const outcome of ['resolve', 'reject']) {
    test(`a reconstructed preview that ${outcome}s after ${kind} changes cannot update the new workspace`, async () => {
      const preview = deferred(), requested = deferred();
      const f = fixture(path => { requested.resolve(path); return preview.promise; });
      const work = f.context.showCandidateResult(candidate(), 'Ready');
      assert.equal(await requested.promise, '/projects/project-a/cad/candidates/candidate-a/preview');
      changeSelection(f, kind);
      if (outcome === 'resolve') preview.resolve({ cad: 'stale-model' });
      else preview.reject(new Error('Old preview request failed'));
      await work;
      assert.deepEqual(f.mutations, [], 'A stale completion must not update viewer, metrics, exports, menus or stage');
      assert.equal(f.context.state.candidate.candidate_id, 'candidate-b');
      if (kind === 'project') assert.equal(f.context.state.project.revision, 20);
    });
  }
}

test('a current reconstruction still shows metrics and exports when only its preview fails', async () => {
  const preview = deferred(), requested = deferred();
  const f = fixture(() => { requested.resolve(); return preview.promise; });
  const work = f.context.showCandidateResult(candidate(), 'Ready');
  await requested.promise;
  f.mutations.length = 0;
  preview.reject(new Error('Preview unavailable'));
  await work;
  assert.equal(f.$('m-stat-rms').textContent, '0.250 mm');
  assert.equal(f.$('m-stat-volume').textContent, '125 mm³');
  assert.equal(f.mutations.some(item => item[0] === 'wizardDownloads'), true);
  assert.equal(f.mutations.some(item => item[0] === 'viewer' && item[1] === 'setCadPreview'), false);
  assert.deepEqual(f.mutations.filter(item => item[0] === 'stage'), [['stage', 4]]);
  assert.equal(f.context.state.candidate.candidate_id, 'candidate-a');
  assert.equal(f.$('viewer-preview-feedback').textContent, 'viewer.previewFailed');
  assert.equal(f.$('viewer-preview-retry').hidden, false);
});

test('a rejected preview payload clears partially applied mesh data and offers retry', async () => {
  const f = fixture(async () => ({ malformed: true }));
  f.context.window.scan2cadViewer.setCadPreview = () => { throw new Error('Invalid mesh payload'); };
  const result = await f.context.loadModelPreview('project-a', 'candidate-a');
  assert.equal(result, null);
  assert.equal(f.mutations.filter(item => item[0] === 'viewer' && item[1] === 'clearCadPreview').length, 2,
    'Clear both the previous model before loading and any partially applied invalid model');
  assert.equal(f.$('viewer-preview-feedback').textContent, 'viewer.previewFailed');
  assert.equal(f.$('viewer-preview-retry').hidden, false);
});

test('opening a saved model invalidates a previous reconstruction before awaiting its API response', async () => {
  const document = deferred();
  const f = fixture(path => path.endsWith('/validate') ? Promise.resolve({ status: 'VALID' }) : document.promise);
  const before = f.context.candidateSelectionGeneration;
  const work = f.$('wizard-open-model').onclick();
  assert.equal(f.context.candidateSelectionGeneration, before + 1);
  assert.equal(f.$('wizard-open-model').disabled, true);
  changeSelection(f, 'project');
  document.resolve(candidate());
  await work;
  assert.deepEqual(f.mutations, []);
  assert.equal(f.context.state.project.id, 'project-b');
});
