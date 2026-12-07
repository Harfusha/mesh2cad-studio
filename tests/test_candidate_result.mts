import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createCandidateResultController,
  readCandidateBuildReference,
  renderCandidateView,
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

test('candidate build reference requires a non-empty ID and safe project revision', () => {
  assert.deepEqual(readCandidateBuildReference({ candidate_id: 'candidate-1', revision: 6 }), {
    candidate_id: 'candidate-1', revision: 6,
  });
  for (const invalid of [null, {}, { candidate_id: '', revision: 1 },
    { candidate_id: 'candidate-1', revision: -1 }, { candidate_id: 'candidate-1', revision: 1.5 }]) {
    assert.throws(() => readCandidateBuildReference(invalid), TypeError);
  }
});

class RenderElement {
  parentElement: RenderElement | null = null;
  children: RenderElement[] = [];
  readonly listeners = new Map<string, (() => void)[]>();
  checked = true;
  className = '';
  disabled = false;
  hidden = false;
  id = '';
  max = '';
  min = '';
  step = '';
  textContent = '';
  type = '';
  value = '';
  onclick: (() => void) | null = null;
  append(...children: RenderElement[]): void {
    for (const child of children) child.parentElement = this;
    this.children.push(...children);
  }
  replaceChildren(...children: RenderElement[]): void { this.children = []; this.append(...children); }
  addEventListener(type: string, listener: () => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }
  dispatch(type: string): void { for (const listener of this.listeners.get(type) ?? []) listener(); }
}

function makeCandidateRenderer() {
  const elements = new Map<string, RenderElement>();
  const created: RenderElement[] = [];
  const ghostSpecs: unknown[] = [];
  const text = (id: string): string => element(id).textContent;
  function element(id: string): RenderElement {
    let found = elements.get(id) ?? created.find(candidate => candidate.id === id);
    if (!found) { found = new RenderElement(); elements.set(id, found); }
    return found;
  }
  renderCandidateView({
    document: { createElement: () => {
      const createdElement = new RenderElement();
      created.push(createdElement);
      return createdElement;
    } } as unknown as Document,
    element: (id: string) => element(id) as unknown as HTMLElement,
    input: (id: string) => element(id) as unknown as HTMLInputElement,
    button: (id: string) => element(id) as unknown as HTMLButtonElement,
    bindText: (target: Element | null | undefined, render: () => string) => {
      if (target) (target as unknown as RenderElement).textContent = render();
    },
    translate: (key: string) => key,
    intlLocale: () => 'en-US',
    isCompilerCandidate: () => false,
    isOpenSurfaceCandidate: () => false,
    candidateCannotConfirmReason: () => '',
    hasEditableParameters: () => true,
    parameterKeys: () => ['outer_radius'],
    labels: { outer_radius: 'Outer radius' },
    updateModelIdentity: () => {},
    viewer: () => ({ setGhostWireframe: (spec: unknown) => ghostSpecs.push(spec) }),
    candidateUnknownRegions: () => [],
    candidateObservedOpenBoundaries: () => [],
    updateProExportHub: () => {},
    controls: () => {},
  }, {
    candidate_id: 'candidate-1',
    cad_ir: { family: 'COAXIAL_THROUGH_BORE_SLEEVE', parameters: { outer_radius: { value: 8 } } },
    result_assessment: {
      geometry_status: 'VALID_BREP', validation_status: 'VALID',
      transport_status: 'STEP_ROUNDTRIP_VALID', user_confirmed: false,
    },
    validation: { planar_patch_aggregation: { max_projection_mm: 0.2 } },
  });
  return { elements, ghostSpecs, text };
}

test('candidate renderer exposes editable CAD controls and keeps ghost geometry in sync', () => {
  const renderer = makeCandidateRenderer();
  const rebuild = renderer.elements.get('rebuild-params');
  const label = rebuild?.children[0];
  const input = label?.children[0];
  const slider = label?.children[1];

  assert.equal(renderer.elements.get('candidate-confirm')?.hidden, false);
  assert.equal(renderer.text('lineage').includes('app.renderCandidate.estimated.surface.fitting.deviation.mm.this.is.not'), true);
  assert.equal(input?.id, 'edit-outer_radius');
  assert.equal(input?.value, '8');
  assert.equal(slider?.min, '1.60');
  assert.equal(slider?.max, '20.00');
  if (!input || !slider) assert.fail('editable parameter controls were not rendered');
  slider.value = '9';
  slider.dispatch('input');
  assert.equal(input.value, '9');
  assert.deepEqual(renderer.ghostSpecs, [{ type: 'sleeve', params: { outer_radius: 9 } }]);
});
