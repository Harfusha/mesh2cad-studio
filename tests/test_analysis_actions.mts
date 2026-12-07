import assert from 'node:assert/strict';
import test from 'node:test';
import { createAnalysisActions } from '../web/dist/app/analysis-actions.mjs';

function fixture() {
  let projectId: string | null = 'project-1';
  let assetId: string | null = 'scan-1';
  let family = 'PLATE_FOUR_HOLES';
  let generation = 5;
  let frameAvailable = true;
  let revision = 7;
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  const drafts: unknown[] = [];
  const messages: string[] = [];
  const reconstruction: unknown[][] = [];
  const actions = createAnalysisActions({
    projectId: () => projectId,
    assetId: () => assetId,
    projectGeneration: () => generation,
    family: () => family,
    frameAvailable: () => frameAvailable,
    revision: () => revision,
    updateRevision: value => { revision = value; },
    api: async (path, method, body): Promise<unknown> => {
      calls.push([path, method, body]);
      const response = responses.shift();
      if (projectId === 'switch-on-response') {
        projectId = 'project-2';
        assetId = 'scan-2';
        generation++;
      }
      return response;
    },
    startReconstructionJob: async (input, prompt) => { reconstruction.push([input, prompt()]); },
    renderDraft: draft => drafts.push(draft),
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    report: render => messages.push(render()),
    localizedError: render => new Error(render()),
  });
  return {
    actions, calls, responses, drafts, messages, reconstruction,
    state: () => ({ projectId, assetId, generation, revision }),
    setProjectId(value: string) { projectId = value; },
    setFamily(value: string) { family = value; },
    setFrameAvailable(value: boolean) { frameAvailable = value; },
  };
}

test('analysis requests a proposal for the selected scan and applies its revision', async () => {
  const state = fixture();
  const proposal = { revision: 8, family: 'PLATE_FOUR_HOLES', parameters: { width: 80 } };
  state.responses.push(proposal);
  await state.actions.analyze();
  assert.deepEqual(state.calls, [['/projects/project-1/analyze', 'POST', {
    expected_revision: 7, asset_id: 'scan-1', family: 'PLATE_FOUR_HOLES',
  }]]);
  assert.deepEqual(state.drafts, [proposal]);
  assert.equal(state.state().revision, 8);
  assert.match(state.messages[0] ?? '', /proposal.ready.for.review/);
});

test('sleeve analysis requires frame registration and arbitrary analysis starts reconstruction', async () => {
  const state = fixture();
  state.setFamily('COAXIAL_THROUGH_BORE_SLEEVE');
  state.setFrameAvailable(false);
  await assert.rejects(state.actions.analyze(), /load.and.confirm.part.local/);
  state.setFamily('GENERAL_ARBITRARY');
  await state.actions.analyze();
  assert.equal(state.calls.length, 0);
  assert.deepEqual(state.reconstruction, [[{
    expected_revision: 7, asset_id: 'scan-1', user_confirmed: true, enable_design_intent: false,
  }, 'app.module.the.first.proposal.from.the.scan.surface.is:{}']]);
});

test('saved proposal loading reports an empty list and renders a saved proposal', async () => {
  const state = fixture();
  const proposal = { family: 'PLATE_FOUR_HOLES', parameters: { width: 80 } };
  state.responses.push([], [proposal]);
  await assert.rejects(state.actions.loadProposal(), /no.proposal.is.saved/);
  await state.actions.loadProposal();
  assert.deepEqual(state.calls, [
    ['/projects/project-1/proposals?asset_id=scan-1', undefined, undefined],
    ['/projects/project-1/proposals?asset_id=scan-1', undefined, undefined],
  ]);
  assert.deepEqual(state.drafts, [proposal]);
});

test('analysis discards a response after the selected project or scan changes', async () => {
  const state = fixture();
  state.setProjectId('switch-on-response');
  state.responses.push({ revision: 8, family: 'PLATE_FOUR_HOLES', parameters: {} });
  await state.actions.analyze();
  assert.equal(state.state().revision, 7);
  assert.deepEqual(state.drafts, []);
  assert.deepEqual(state.messages, []);
});

test('analysis rejects malformed proposals from the API', async () => {
  const state = fixture();
  state.responses.push({ revision: -1, family: 'PLATE_FOUR_HOLES', parameters: {} });
  await assert.rejects(state.actions.analyze(), /missing its revision/);
  assert.equal(state.state().revision, 7);
  assert.deepEqual(state.drafts, []);

  state.responses.push([{}]);
  await assert.rejects(state.actions.loadProposal(), /missing required fields/);
  assert.deepEqual(state.drafts, []);
});
