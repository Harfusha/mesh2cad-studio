import assert from 'node:assert/strict';
import test from 'node:test';
import { createWizardSavedModelOpenAction, type WizardSavedModelOpenDependencies } from '../web/app/candidate-review.mts';

function fixture(overrides: Partial<WizardSavedModelOpenDependencies> = {}) {
  const calls: unknown[][] = [];
  let projectId: string | undefined = 'project-a';
  let candidateId = 'candidate-a';
  let generation = 0;
  const candidate = { candidate_id: 'candidate-a', revision: 3, validation: { status: 'VALID' } };
  const deps: WizardSavedModelOpenDependencies = {
    projectId: () => projectId,
    candidateId: () => candidateId,
    generation: () => generation,
    nextGeneration: () => ++generation,
    incrementCandidateGeneration: () => calls.push(['candidate-generation']),
    readCandidate: async (currentProjectId, selectedCandidateId) => {
      calls.push(['read', currentProjectId, selectedCandidateId]);
      return candidate;
    },
    savedValidation: value => (value as typeof candidate).validation,
    renderCandidate: (value, validation) => calls.push(['render', value, validation]),
    loadPreviews: (value, currentProjectId, selectedCandidateId, isCurrent) =>
      calls.push(['previews', value, currentProjectId, selectedCandidateId, isCurrent()]),
    setButtonDisabled: disabled => calls.push(['disabled', disabled]),
    setSavedStatus: render => calls.push(['status', render()]),
    missingSelectionError: () => new Error('Choose a saved model.'),
    translate: key => key,
    isTimeoutError: error => error instanceof Error && error.name === 'TimeoutError',
    ...overrides,
  };
  return {
    calls,
    open: createWizardSavedModelOpenAction(deps),
    changeProject(id: string | undefined) { projectId = id; },
    changeCandidate(id: string) { candidateId = id; },
  };
}

test('opens a saved model after its stored review is accepted', async () => {
  const subject = fixture();
  await subject.open();
  assert.deepEqual(subject.calls, [
    ['candidate-generation'], ['disabled', true], ['status', 'app.module.loading.saved.model'],
    ['read', 'project-a', 'candidate-a'],
    ['render', { candidate_id: 'candidate-a', revision: 3, validation: { status: 'VALID' } }, { status: 'VALID' }],
    ['status', 'app.module.candidate.loaded.for.review'],
    ['previews', { candidate_id: 'candidate-a', revision: 3, validation: { status: 'VALID' } }, 'project-a', 'candidate-a', true],
    ['disabled', false],
  ]);
});

test('ignores a saved model response after project selection changes', async () => {
  let subject: ReturnType<typeof fixture>;
  subject = fixture({ readCandidate: async () => { subject.changeProject('project-b'); return { candidate_id: 'candidate-a', revision: 3 }; } });
  await subject.open();
  assert.deepEqual(subject.calls, [['candidate-generation'], ['disabled', true], ['status', 'app.module.loading.saved.model'], ['disabled', false]]);
});

test('does not render a saved model whose stored validation is unsafe', async () => {
  const subject = fixture({ savedValidation: () => ({ status: 'INVALID' }) });
  await subject.open();
  assert.equal(subject.calls.some(call => call[0] === 'render'), false);
  assert.equal(subject.calls.some(call => call[0] === 'previews'), false);
  assert.deepEqual(subject.calls.filter(call => call[0] === 'status').at(-1), ['status', 'app.module.the.model.could.not.be.verified.try.another']);
});

test('shows a localized timeout state and propagates the read error', async () => {
  const timeout = Object.assign(new Error('late'), { name: 'TimeoutError' });
  const subject = fixture({ readCandidate: async () => { throw timeout; } });
  await assert.rejects(subject.open(), /late/);
  assert.deepEqual(subject.calls.filter(call => call[0] === 'status').at(-1), ['status', 'app.module.the.server.did.not.respond.in.time.try']);
});

test('requires a current project and saved model', async () => {
  const subject = fixture({ candidateId: () => '' });
  await assert.rejects(subject.open(), /Choose a saved model/);
  assert.equal(subject.calls.some(call => call[0] === 'read'), false);
});
