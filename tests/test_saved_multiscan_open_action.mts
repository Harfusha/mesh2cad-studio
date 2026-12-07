import assert from 'node:assert/strict';
import test from 'node:test';
import { createSavedMultiscanOpenAction, type SavedMultiscanOpenDependencies } from '../web/app/saved-multiscan-open-action.mts';

function fixture(overrides: Partial<SavedMultiscanOpenDependencies> = {}) {
  const calls: unknown[][] = [];
  let projectId: string | undefined = 'project-a';
  let generation = 0;
  const deps: SavedMultiscanOpenDependencies = {
    workflowId: () => 'workflow-a',
    projectId: () => projectId,
    generation: () => generation,
    nextGeneration: () => ++generation,
    request: async path => {
      calls.push(['request', path]);
      return path.endsWith('/preview')
        ? { status: 'REVIEW_REQUIRED', revision: 4, preview: { status: 'PREVIEW_ONLY' } }
        : { status: 'REVIEW_REQUIRED', revision: 4, workflow_id: 'workflow-a' };
    },
    setButtonDisabled: disabled => calls.push(['disabled', disabled]),
    updateRevision: revision => calls.push(['revision', revision]),
    renderReview: review => calls.push(['review', review]),
    setWizardStep: step => calls.push(['step', step]),
    setSavedStatus: render => calls.push(['status', render()]),
    missingSelectionError: () => new Error('Choose a project and saved alignment.'),
    notAwaitingReviewError: () => new Error('Proposal is no longer awaiting review.'),
    changedDuringRestoreError: () => new Error('Project changed while restoring proposal.'),
    ...overrides,
  };
  return {
    calls,
    open: createSavedMultiscanOpenAction(deps),
    changeProject(id: string | undefined) { projectId = id; },
  };
}

test('restores a saved alignment only when status and preview revisions match', async () => {
  const subject = fixture();
  await subject.open();
  assert.deepEqual(subject.calls, [
    ['disabled', true],
    ['request', '/projects/project-a/multiscan/workflow-a'],
    ['request', '/projects/project-a/multiscan/workflow-a/preview'],
    ['revision', 4], ['review', { status: 'REVIEW_REQUIRED', revision: 4, workflow_id: 'workflow-a', preview: { status: 'PREVIEW_ONLY' } }],
    ['step', 1], ['status', 'app.module.the.restored.alignment.proposal.is.waiting.for.your'],
  ]);
});

test('stops restoring when project changes after status request', async () => {
  let subject: ReturnType<typeof fixture>;
  subject = fixture({ request: async () => { subject.changeProject('project-b'); return { status: 'REVIEW_REQUIRED', revision: 4 }; } });
  await subject.open();
  assert.deepEqual(subject.calls, [['disabled', true]]);
});

test('re-enables the action when the saved proposal is no longer reviewable', async () => {
  const subject = fixture({ request: async () => ({ status: 'CANCELLED', revision: 4 }) });
  await assert.rejects(subject.open(), /no longer awaiting review/);
  assert.deepEqual(subject.calls, [['disabled', true], ['disabled', false]]);
});

test('rejects a preview from a different saved revision', async () => {
  const subject = fixture({ request: async path => path.endsWith('/preview')
    ? { status: 'REVIEW_REQUIRED', revision: 5 }
    : { status: 'REVIEW_REQUIRED', revision: 4 } });
  await assert.rejects(subject.open(), /changed while restoring/);
  assert.equal(subject.calls.at(-1)?.[0], 'disabled');
  assert.equal(subject.calls.at(-1)?.[1], false);
});

test('requires a selected project and saved workflow', async () => {
  const subject = fixture({ workflowId: () => '' });
  await assert.rejects(subject.open(), /Choose a project/);
  assert.deepEqual(subject.calls, []);
});
