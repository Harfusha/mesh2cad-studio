import assert from 'node:assert/strict';
import test from 'node:test';
import { createReconstructionJobStarter, type ReconstructionStartDependencies } from '../web/dist/app/reconstruction-start.mjs';

function makeStarter(overrides: Partial<ReconstructionStartDependencies> = {}) {
  const state: ReconstructionStartDependencies['state'] = {
    project: { id: 'project-1' }, workflowBusy: false, reconstructionJob: null,
    reconstructionJobId: null, reconstructionPrompt: null,
    smartReconstructionAvailable: true, cadReconstructionAvailable: false,
  };
  const actualState = overrides.state ?? state;
  let projectGeneration = 1;
  let candidateGeneration = 1;
  const calls: string[] = [];
  let resultShown = 0;
  const starter = createReconstructionJobStarter({
    state: actualState,
    projectGeneration: () => projectGeneration,
    candidateGeneration: () => candidateGeneration,
    activeJobStates: ['QUEUED', 'RUNNING'],
    getServer: async () => ({ capabilities: { smart_reconstruction: true, cad_reconstruction: false } }),
    createJob: async () => ({ id: 'job-1', status: 'QUEUED', progress: { stage: 'scan_loaded' } }),
    setWizardStep: (step) => calls.push(`step:${step}`),
    renderProgress: (job) => calls.push(`render:${job.status}`),
    poll: async () => ({ candidate_id: 'candidate-1' }),
    showCandidateResult: async () => { resultShown += 1; },
    renderWorkflowState: () => calls.push('workflow'),
    localizedError: (message) => new Error(message()),
    translate: (key) => key,
    ...overrides,
  });
  return {
    state: actualState, starter, calls, resultShown: () => resultShown,
    setProjectGeneration(value: number) { projectGeneration = value; },
    setCandidateGeneration(value: number) { candidateGeneration = value; },
  };
}

test('starter records and renders a validated job, then displays its current result', async () => {
  const harness = makeStarter();
  const message = () => 'Review proposal';
  assert.deepEqual(await harness.starter({ user_confirmed: true }, message), { candidate_id: 'candidate-1' });
  assert.equal(harness.state.reconstructionJobId, 'job-1');
  assert.equal(harness.state.reconstructionPrompt, message);
  assert.equal(harness.resultShown(), 1);
  assert.deepEqual(harness.calls, ['step:3', 'render:QUEUED', 'workflow']);
  assert.equal(harness.state.workflowBusy, false);
});

test('starter rejects busy and unavailable workflows without creating a job', async () => {
  const busy = makeStarter();
  busy.state.reconstructionJob = { status: 'PAUSED' };
  await assert.rejects(busy.starter({}, () => ''), /workflow\.busy/);
  assert.deepEqual(busy.calls, []);

  const unavailable = makeStarter({
    state: {
      project: { id: 'project-1' }, workflowBusy: false, reconstructionJob: null,
      reconstructionJobId: null, reconstructionPrompt: null,
      smartReconstructionAvailable: null, cadReconstructionAvailable: null,
    },
    getServer: async () => ({ capabilities: {} }),
  });
  await assert.rejects(unavailable.starter({}, () => ''), /workflow\.noCapability/);
  assert.equal(unavailable.state.workflowBusy, false);
  assert.equal(unavailable.calls.at(-1), 'workflow');
});

test('starter ignores capability response after project switch', async () => {
  const harness = makeStarter({
    state: {
      project: { id: 'project-1' }, workflowBusy: false, reconstructionJob: null,
      reconstructionJobId: null, reconstructionPrompt: null,
      smartReconstructionAvailable: null, cadReconstructionAvailable: null,
    },
    getServer: async () => {
      harness.setProjectGeneration(2);
      return { capabilities: { smart_reconstruction: true } };
    },
  });
  assert.equal(await harness.starter({}, () => ''), null);
  assert.deepEqual(harness.calls, ['step:3']);
  assert.equal(harness.state.workflowBusy, true);
});

test('starter suppresses stale candidate display and validates job response', async () => {
  const stale = makeStarter({ poll: async () => {
    stale.setCandidateGeneration(2);
    return { candidate_id: 'candidate-1' };
  } });
  await stale.starter({}, () => '');
  assert.equal(stale.resultShown(), 0);

  const invalid = makeStarter({ createJob: async () => ({ status: 'QUEUED' }) });
  await assert.rejects(invalid.starter({}, () => ''), TypeError);
  assert.equal(invalid.state.workflowBusy, false);
  assert.equal(invalid.calls.at(-1), 'workflow');
});
