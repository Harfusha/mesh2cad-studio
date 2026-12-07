import assert from 'node:assert/strict';
import test from 'node:test';
import { createCandidatePreviewUi, type CandidatePreviewUiDependencies } from '../web/app/candidate-preview-ui.mts';
import type { CandidatePreviewDocument } from '../web/app/candidate-preview.mts';

class ElementMock {
  hidden = false;
  dataset: Record<string, string> = {};
  onclick: (() => void) | null = null;
  role = '';
  text = '';
  setAttribute(name: string, value: string): void { if (name === 'role') this.role = value; }
}

function fixture() {
  const elements = new Map<string, ElementMock>();
  for (const id of ['viewer-preview-feedback', 'viewer-preview-retry', 'hub-review-script-result', 'hub-code-status']) {
    elements.set(id, new ElementMock());
  }
  const effects: string[] = [];
  const assigned: unknown[] = [];
  let generation = 0;
  const dependencies: CandidatePreviewUiDependencies = {
    element: id => elements.get(id) as unknown as HTMLElement | null,
    button: id => elements.get(id) as unknown as HTMLButtonElement,
    bindText: (element, render) => { if (element) (element as unknown as ElementMock).text = render(); },
    translate: key => key,
    incrementGeneration: () => ++generation,
    viewer: () => ({
      clear: () => effects.push('clear'),
      clearCadPreview: () => effects.push('clear-preview'),
      setUnknownRegions: value => assigned.push(value),
      setObservedOpenBoundaries: value => assigned.push(value),
      setGeometryEvidence: value => assigned.push(value),
    }),
    candidateUnknownRegions: () => ['unknown'],
    candidateObservedOpenBoundaries: () => ['boundary'],
  };
  return { elements, effects, assigned, ui: createCandidatePreviewUi(dependencies) };
}

test('reset invalidates the preview and clears candidate script feedback', () => {
  const subject = fixture();
  subject.elements.get('hub-review-script-result')!.hidden = false;
  subject.elements.get('hub-review-script-result')!.onclick = () => {};
  subject.elements.get('hub-code-status')!.text = 'stale';
  subject.ui.reset();
  assert.equal(subject.elements.get('hub-review-script-result')!.hidden, true);
  assert.equal(subject.elements.get('hub-review-script-result')!.onclick, null);
  assert.equal(subject.elements.get('hub-code-status')!.text, '');
});

test('begin clears only the requested viewer state and marks loading', () => {
  const subject = fixture();
  assert.equal(subject.ui.begin(), 1);
  assert.deepEqual(subject.effects, ['clear-preview']);
  assert.equal(subject.elements.get('viewer-preview-feedback')!.text, 'viewer.loadingModel');
  assert.equal(subject.ui.begin(true), 2);
  assert.deepEqual(subject.effects, ['clear-preview', 'clear']);
});

test('restore applies candidate unknown, boundary, and geometry evidence', () => {
  const subject = fixture();
  subject.ui.restoreEvidence({ validation: { geometry_evidence: { observed: true } } });
  assert.deepEqual(subject.assigned, [['unknown'], ['boundary'], { observed: true }]);
});

test('restore accepts candidate documents without optional evidence', () => {
  const subject = fixture();
  const candidate: CandidatePreviewDocument = { candidate_id: 'candidate-a' };
  subject.ui.restoreEvidence(candidate);
  assert.deepEqual(subject.assigned, [['unknown'], ['boundary'], null]);
});

test('restore ignores malformed evidence records from an API response', () => {
  const subject = fixture();
  subject.ui.restoreEvidence({ validation: 'invalid', lineage: [] });
  assert.deepEqual(subject.assigned, [['unknown'], ['boundary'], null]);
});
