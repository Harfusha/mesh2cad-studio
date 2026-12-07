import assert from 'node:assert/strict';
import test from 'node:test';
import { createWizardCleaningOpenAction, type WizardCleaningOpenDependencies } from '../web/app/wizard-cleaning-open-action.mts';

function fixture(overrides: Partial<WizardCleaningOpenDependencies> = {}) {
  const calls: string[] = [];
  let projectId: string | undefined = 'project-a';
  let generation = 0;
  const deps: WizardCleaningOpenDependencies = {
    workflowId: () => 'workflow-a',
    projectId: () => projectId,
    generation: () => generation,
    nextGeneration: () => ++generation,
    openAdvancedTools: () => calls.push('open-tools'),
    openCleaningPanel: () => calls.push('open-panel'),
    restore: async id => { calls.push(`restore:${id}`); },
    scrollCleaningPanel: () => calls.push('scroll'),
    missingSelectionError: () => new Error('Choose a project and saved edit.'),
    ...overrides,
  };
  return {
    calls,
    open: createWizardCleaningOpenAction(deps),
    changeProject(id: string | undefined) { projectId = id; },
  };
}

test('opens and restores the selected saved cleaning workflow', async () => {
  const subject = fixture();
  await subject.open();
  assert.deepEqual(subject.calls, ['open-tools', 'open-panel', 'restore:workflow-a', 'scroll']);
});

test('does not scroll a panel after project selection changes during restore', async () => {
  const subject = fixture({ restore: async () => { subject.changeProject('project-b'); } });
  await subject.open();
  assert.deepEqual(subject.calls, ['open-tools', 'open-panel']);
});

test('requires a project and selected saved workflow', async () => {
  const subject = fixture({ workflowId: () => '' });
  await assert.rejects(subject.open(), /Choose a project and saved edit/);
  assert.deepEqual(subject.calls, []);
});
