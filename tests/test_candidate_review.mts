import assert from 'node:assert/strict';
import test from 'node:test';
import { createCandidateReviewController, type CandidateReviewDependencies } from '../web/app/candidate-review.mts';

class ElementMock {
  text = '';
  hidden = false;
  className = '';
  classes = new Map<string, boolean>();
  classList = { toggle: (name: string, force = false): void => { this.classes.set(name, force); } };
}

function fixture(responses: unknown[]) {
  const elements = new Map<string, ElementMock>();
  const calls: unknown[][] = [];
  for (const id of ['m-stat-grade', 'm-stat-rms', 'm-stat-volume', 'm-stat-prims', 'hub-code-deviation-badge']) elements.set(id, new ElementMock());
  const deps: CandidateReviewDependencies = {
    request: async (path, timeout) => { calls.push(['request', path, timeout]); return responses.shift(); },
    mergeValidation: (stored, verified) => ({ ...stored, ...verified }),
    element: id => elements.get(id) as unknown as HTMLElement | null,
    bindText: (element, render) => { if (element) (element as unknown as ElementMock).text = render(); },
    translate: (key, values) => values ? `${key}:${values['p1'] ?? ''}` : key,
    locale: () => 'en-US',
    metrologyStatusLabel: () => 'Certified',
    selectCandidate: id => calls.push(['selected', id]),
    renderCandidate: document => calls.push(['candidate', document['candidate_id']]),
    setResultCopy: document => calls.push(['copy', document['candidate_id']]),
    renderDownloads: document => calls.push(['downloads', document['candidate_id']]),
    setWizardStep: step => calls.push(['step', step]),
  };
  return { elements, calls, controller: createCandidateReviewController(deps) };
}

test('reads stored candidate and merges server validation assessment', async () => {
  const subject = fixture([
    { candidate_id: 'candidate-a', revision: 3, validation: { status: 'UNKNOWN', volume_mm3: 50 } },
    { status: 'VALID', result_assessment: { validation_status: 'VALID' } },
  ]);
  const result = await subject.controller.read('project-a', 'candidate-a');
  assert.deepEqual(result['validation'], { status: 'VALID', volume_mm3: 50, result_assessment: { validation_status: 'VALID' } });
  assert.deepEqual(result['result_assessment'], { validation_status: 'VALID' });
  assert.deepEqual(subject.calls, [
    ['request', '/projects/project-a/cad/candidates/candidate-a', 15_000],
    ['request', '/projects/project-a/cad/candidates/candidate-a/validate', 30_000],
  ]);

  const missingRevision = fixture([{ candidate_id: 'candidate-a' }]);
  await assert.rejects(missingRevision.controller.read('project-a', 'candidate-a'), /missing its revision/);
});

test('render marks untrusted metrology as estimated and clears open-surface volume', () => {
  const subject = fixture([]);
  subject.controller.render({
    candidate_id: 'candidate-a',
    revision: 3,
    lineage: { metrology: { rms_deviation_mm: 0.125, calibrated: false }, primitives_detected_count: 3 },
    validation: { volume_mm3: 300 },
  }, { status: 'OPEN_SURFACE' });
  assert.equal(subject.elements.get('m-stat-rms')?.text, '0.125 mm');
  assert.equal(subject.elements.get('m-stat-volume')?.text, '—');
  assert.equal(subject.elements.get('m-stat-prims')?.text, 'app.module.features:3');
  assert.equal(subject.elements.get('m-stat-grade')?.classes.get('is-estimated'), true);
  assert.equal(subject.elements.get('hub-code-deviation-badge')?.hidden, true);
  assert.deepEqual(subject.calls.slice(-5), [['selected', 'candidate-a'], ['candidate', 'candidate-a'], ['copy', 'candidate-a'], ['downloads', 'candidate-a'], ['step', 4]]);
});

test('rejects candidate responses without an identity', async () => {
  const subject = fixture([{}]);
  await assert.rejects(subject.controller.read('project-a', 'candidate-a'), /missing its candidate ID/);
});
