import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createCandidateResultController,
  type CandidateResultDependencies,
} from '../web/dist/app/candidate-result.mjs';

function makeController(overrides: Partial<CandidateResultDependencies> = {}) {
  const state: CandidateResultDependencies['state'] = { candidate: null };
  const elements = new Map<string, {
    className: string; disabled: boolean; classes: Map<string, boolean>;
    classList: { toggle(name: string, enabled: boolean): void };
  }>();
  const calls: string[] = [];
  let projectGeneration = 3;
  let candidateGeneration = 5;
  const controller = createCandidateResultController({
    state,
    currentProject: () => ({ id: 'project-1' }),
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    updateRevision: (revision) => calls.push(`revision:${revision}`),
    clearCadPreview: () => calls.push('clear-preview'),
    renderCandidate: () => calls.push('render-candidate'),
    renderWizardDownloads: () => calls.push('render-downloads'),
    refreshCandidates: async () => { calls.push('refresh-candidates'); },
    element: (id) => {
      let found = elements.get(id);
      if (!found) {
        const classes = new Map<string, boolean>();
        found = { className: '', disabled: false, classes, classList: { toggle: (name, enabled) => classes.set(name, enabled) } };
        elements.set(id, found);
      }
      return found as unknown as HTMLElement;
    },
    designIntentEnabled: () => true,
    loadModelPreview: async (_projectId, candidateId, isCurrent) => {
      assert.equal(candidateId, 'candidate-1');
      assert.equal(isCurrent(), true);
      calls.push('preview');
    },
    showDownloads: () => calls.push('downloads'),
    candidateUnknownRegions: () => [{ id: 'unknown-1' }],
    candidateObservedOpenBoundaries: () => [{ id: 'boundary-1' }],
    setUnknownRegions: () => calls.push('unknown-regions'),
    setObservedOpenBoundaries: () => calls.push('boundaries'),
    setGeometryEvidence: () => calls.push('geometry-evidence'),
    bindText: (element, render) => {
      render();
      if (element) calls.push(`text:${(element as unknown as { id?: string }).id || 'stat'}`);
    },
    translate: (key) => key,
    intlLocale: () => 'en-US',
    metrologyStatusLabel: () => undefined,
    isOpenSurfaceCandidate: () => false,
    setWizardResultCopy: () => calls.push('result-copy'),
    setWizardStep: (step) => calls.push(`step:${step}`),
    selectCandidate: (id) => calls.push(`select:${id}`),
    report: (message) => { calls.push(`report:${message()}`); },
    ...overrides,
  });
  return {
    state, elements, calls, controller,
    setProjectGeneration(value: number) { projectGeneration = value; },
    setCandidateGeneration(value: number) { candidateGeneration = value; },
  };
}

const candidate = {
  candidate_id: 'candidate-1', revision: 6, primitives_detected_count: 2,
  validation: { volume_mm3: 3000, geometry_evidence: { source: 'scan' } },
  metrology: { rms_deviation_mm: 0.125, calibrated: true, certified: true },
  artifacts: { 'model.step': { id: 'artifact-1' } },
};

test('candidate result applies current revision, evidence, metrics and review state', async () => {
  const harness = makeController();
  await harness.controller(candidate, () => 'Review model');
  assert.equal(harness.state.candidate?.candidate_id, 'candidate-1');
  assert.equal(harness.elements.get('chk-ransac')?.className, 'done');
  assert.equal(harness.elements.get('chk-sdf')?.className, 'done');
  assert.equal(harness.elements.get('chk-vision')?.className, 'done');
  assert.equal(harness.elements.get('chk-brep')?.className, 'done');
  assert.equal(harness.elements.get('chk-metrology')?.className, 'done');
  assert.deepEqual(harness.calls.slice(0, 6), [
    'revision:6', 'clear-preview', 'render-candidate', 'render-downloads', 'refresh-candidates', 'preview',
  ]);
  assert.equal(harness.calls.at(-3), 'select:candidate-1');
  assert.equal(harness.calls.at(-2), 'step:4');
  assert.equal(harness.calls.at(-1), 'report:Review model');
});

test('candidate result stops after a project or candidate changes during refresh', async () => {
  const harness = makeController({
    refreshCandidates: async () => {
      harness.setCandidateGeneration(6);
      harness.calls.push('refresh-candidates');
    },
  });
  await harness.controller(candidate, () => 'Review model');
  assert.deepEqual(harness.calls, [
    'revision:6', 'clear-preview', 'render-candidate', 'render-downloads', 'refresh-candidates',
  ]);
});

test('candidate result rejects malformed identity, revision and metrology geometry inputs', async () => {
  const harness = makeController();
  for (const invalid of [
    null,
    { ...candidate, candidate_id: '' },
    { ...candidate, revision: -1 },
    { ...candidate, revision: 1.5 },
    { ...candidate, validation: { volume_mm3: Number.POSITIVE_INFINITY } },
  ]) {
    await assert.rejects(harness.controller(invalid, () => ''), TypeError);
  }
  assert.equal(harness.calls.length, 0);
});
