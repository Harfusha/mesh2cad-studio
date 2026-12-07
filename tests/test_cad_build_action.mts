import assert from 'node:assert/strict';
import test from 'node:test';
import { createCadBuildAction } from '../web/dist/app/cad-build-action.mjs';

function fixture() {
  let projectId = 'project-1';
  let assetId = 'scan-1';
  let generation = 2;
  let proposal: { family: string; proposal_id: string } | null = { family: 'PLATE_FOUR_HOLES', proposal_id: 'proposal-1' };
  let confirmed = true;
  let revision = 6;
  const values = new Map([['hole_diameter', '5'], ['width', '80']]);
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  const validations: string[] = [];
  const downloads: unknown[] = [];
  const messages: string[] = [];
  let refreshCount = 0;
  const action = createCadBuildAction({
    projectId: () => projectId,
    assetId: () => assetId,
    projectGeneration: () => generation,
    proposal: () => proposal,
    confirmed: () => confirmed,
    value: key => values.get(key) ?? '',
    parameterKeys: family => family === 'PLATE_FOUR_HOLES' ? ['hole_diameter', 'width'] : [],
    usesStoredProposalIr: family => family === 'GENERAL_ARBITRARY_BREP',
    revision: () => revision,
    updateRevision: value => { revision = value; },
    clearConfirmation: () => { confirmed = false; },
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
    bindValidation: render => validations.push(render()),
    showDownloads: value => downloads.push(value),
    refreshCandidates: async () => { refreshCount++; },
    translate: key => key,
    report: render => messages.push(render()),
    localizedError: render => new Error(render()),
  });
  return {
    action, values, calls, responses, validations, downloads, messages,
    state: () => ({ projectId, assetId, generation, proposal, confirmed, revision, refreshCount }),
    setProjectId(value: string) { projectId = value; },
    setProposal(value: { family: string; proposal_id: string } | null) { proposal = value; },
    setConfirmed(value: boolean) { confirmed = value; },
  };
}

test('CAD build validates dimensions and publishes the selected proposal', async () => {
  const state = fixture();
  const result = { revision: 7, validation: { status: 'VALID' }, artifacts: { 'model.step': '/step' } };
  state.responses.push(result);
  await state.action.build();
  assert.deepEqual(state.calls, [['/projects/project-1/cad/build', 'POST', {
    expected_revision: 6, asset_id: 'scan-1', proposal_id: 'proposal-1', user_confirmed: true,
    hole_diameter: 5, width: 80,
  }]]);
  assert.deepEqual(state.validations, [JSON.stringify(result.validation, null, 2)]);
  assert.deepEqual(state.downloads, [result.artifacts]);
  assert.equal(state.state().revision, 7);
  assert.equal(state.state().confirmed, false);
  assert.equal(state.state().refreshCount, 1);
  assert.match(state.messages[0] ?? '', /export.and.reimport.completed/);
});

test('CAD build requires confirmation and finite positive dimensions', async () => {
  const state = fixture();
  state.setConfirmed(false);
  await assert.rejects(state.action.build(), /confirm.the.topology/);
  state.setConfirmed(true);
  state.values.set('hole_diameter', '0');
  await assert.rejects(state.action.build(), /invalid.value.*hole_diameter/);
  state.values.set('hole_diameter', 'Infinity');
  await assert.rejects(state.action.build(), /invalid.value.*hole_diameter/);
  assert.equal(state.calls.length, 0);
});

test('stored proposal IR uses the family endpoint without editable dimensions', async () => {
  const state = fixture();
  state.setProposal({ family: 'GENERAL_ARBITRARY_BREP', proposal_id: 'proposal-brep' });
  state.responses.push({ revision: 7, validation: {}, artifacts: {} });
  await state.action.build();
  assert.deepEqual(state.calls[0], ['/projects/project-1/cad/build/parametric-family', 'POST', {
    expected_revision: 6, asset_id: 'scan-1', proposal_id: 'proposal-brep', user_confirmed: true,
    family: 'GENERAL_ARBITRARY_BREP',
  }]);
});

test('CAD build ignores a result after project selection changes', async () => {
  const state = fixture();
  state.setProjectId('switch-on-response');
  state.responses.push({ revision: 7, validation: {}, artifacts: {} });
  await state.action.build();
  assert.equal(state.state().revision, 6);
  assert.equal(state.state().confirmed, true);
  assert.equal(state.state().refreshCount, 0);
  assert.deepEqual(state.validations, []);
});

test('CAD build rejects incomplete API response before updating project state', async () => {
  const state = fixture();
  state.responses.push({ revision: -1, validation: {}, artifacts: {} });
  await assert.rejects(state.action.build(), /missing required fields/);
  assert.equal(state.state().revision, 6);
  assert.equal(state.state().confirmed, true);
  assert.equal(state.state().refreshCount, 0);
});
