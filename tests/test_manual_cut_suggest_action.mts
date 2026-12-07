import assert from 'node:assert/strict';
import test from 'node:test';
import { createManualCutSuggestAction, type ManualCutSuggestDependencies } from '../web/app/manual-cut-suggest-action.mts';

function fixture(overrides: Partial<ManualCutSuggestDependencies> = {}) {
  const calls: unknown[][] = [];
  let projectId: string | undefined = 'project-a';
  let assetId: string | undefined = 'asset-a';
  let generation = 0;
  const deps: ManualCutSuggestDependencies = {
    projectId: () => projectId,
    assetId: () => assetId,
    revision: () => 4,
    generation: () => generation,
    invalidateReview: () => { generation++; calls.push(['invalidate']); },
    request: async (id, asset, revision) => {
      calls.push(['request', id, asset, revision]);
      return { status: 'REVIEW_REQUIRED', point: [1, 2, 3], normal: [0, 0, 1], removed_side: -1, margin: 0.25 };
    },
    applySuggestion: (point, normal, side, margin) => calls.push(['apply', point, normal, side, margin]),
    showGuidance: result => calls.push(['guidance', result]),
    showComparing: () => calls.push(['comparing']),
    startProposal: () => calls.push(['start-proposal']),
    missingSelectionError: () => new Error('Choose a project and source scan.'),
    invalidSuggestionError: () => new Error('The server returned an invalid suggestion.'),
    ...overrides,
  };
  return {
    calls,
    suggest: createManualCutSuggestAction(deps),
    changeProject(id: string | undefined) { projectId = id; },
    changeAsset(id: string | undefined) { assetId = id; },
  };
}

test('applies a valid suggestion only after its project and asset remain current', async () => {
  const subject = fixture();
  await subject.suggest();
  assert.deepEqual(subject.calls, [
    ['invalidate'], ['request', 'project-a', 'asset-a', 4],
    ['apply', [1, 2, 3], [0, 0, 1], -1, 0.25], ['comparing'], ['start-proposal'],
  ]);
});

test('drops a suggestion after the project changes while the request is pending', async () => {
  let subject: ReturnType<typeof fixture>;
  subject = fixture({ request: async () => { subject.changeProject('project-b'); return {}; } });
  await subject.suggest();
  assert.deepEqual(subject.calls, [['invalidate']]);
});

test('shows localized guidance when the suggestion is not reviewable', async () => {
  const result = { status: 'NEEDS_CLARIFICATION', reason: 'AMBIGUOUS' };
  const subject = fixture({ request: async () => result });
  await subject.suggest();
  assert.deepEqual(subject.calls, [['invalidate'], ['guidance', result]]);
});

test('rejects malformed reviewable suggestions instead of filling invalid geometry', async () => {
  const subject = fixture({ request: async () => ({ status: 'REVIEW_REQUIRED', point: [1, Number.NaN, 3] }) });
  await assert.rejects(subject.suggest(), /invalid suggestion/);
  assert.equal(subject.calls.some(call => call[0] === 'apply'), false);
});

test('requires a current project and source scan', async () => {
  const subject = fixture({ assetId: () => undefined });
  await assert.rejects(subject.suggest(), /Choose a project/);
  assert.deepEqual(subject.calls, []);
});
