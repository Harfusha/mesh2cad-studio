import assert from 'node:assert/strict';
import test from 'node:test';
import { createAiAssistantActions } from '../web/dist/app/ai-assistant-actions.mjs';

function fixture() {
  const values = new Map<string, string>([['ai-intent-text', 'flange'], ['analysis-family', 'CYLINDER'], ['value-radius', '4']]);
  const controls = new Set(values.keys());
  const disabled = new Map<string, boolean>();
  const hidden = new Map<string, boolean>();
  const text = new Map<string, string>();
  const renderers = new Map<string, () => string>();
  const reports: string[] = [];
  const calls: unknown[][] = [];
  const models: unknown[][] = [];
  const drafts: unknown[] = [];
  const responses: unknown[] = [];
  let projectId: string | null = 'project-1';
  let assetId: string | null = 'scan-1';
  let locale = 'en';
  const actions = createAiAssistantActions({
    value: id => values.get(id) ?? '',
    hasControl: id => controls.has(id),
    setValue: (id, value) => { values.set(id, String(value)); controls.add(id); },
    disabled: id => disabled.get(id) ?? false,
    setDisabled: (id, value) => disabled.set(id, value),
    setHidden: (id, value) => hidden.set(id, value),
    bindText: (id, render) => { renderers.set(id, render); text.set(id, render()); },
    renderModels: items => models.push([...items]),
    translate: (key, values) => `${locale}:${key}:${JSON.stringify(values ?? {})}`,
    projectErrorMessage: error => error instanceof Error ? error.message : 'unknown error',
    report: render => reports.push(render()),
    localizedError: render => new Error(render()),
    api: async (path, method, body): Promise<unknown> => {
      calls.push([path, method, body]);
      return responses.shift();
    },
    projectId: () => projectId,
    assetId: () => assetId,
    parameterKeys: family => family === 'CYLINDER' ? ['radius', 'height'] : [],
    renderDraft: draft => drafts.push(draft),
  });
  return {
    actions, values, controls, disabled, hidden, text, renderers, reports, calls, models, drafts, responses,
    setProjectId(value: string | null) { projectId = value; },
    setAssetId(value: string | null) { assetId = value; },
    setLocale(value: string) { locale = value; },
  };
}

test('status check renders model and MCP availability, then always re-enables button', async () => {
  const state = fixture();
  state.responses.push(
    { models: [{ model_id: 'local-1', runtime: 'ollama' }], active_model: 'local-1', ollama_probe: { online: true, version: '1.2' }, vram_budget: { device_name: 'GPU', usable_budget_mb: 4096 } },
    { tools_count: 7 },
  );
  await state.actions.checkStatus();
  assert.deepEqual(state.calls, [['/ai/models', undefined, undefined], ['/mcp/status', undefined, undefined]]);
  assert.deepEqual(state.models, [[{ model_id: 'local-1', runtime: 'ollama' }]]);
  assert.equal(state.hidden.get('ai-model-inventory'), false);
  assert.equal(state.disabled.get('ai-check-status'), false);
  assert.match(state.text.get('ai-status-badge') ?? '', /model.mcp.tools/);
  assert.match(state.text.get('ai-report') ?? '', /offers.mcp.tools.agent.connectivity/);
});

test('status copy stays localized when language changes after the request', async () => {
  const state = fixture();
  state.responses.push(
    { models: [], active_model: 'local-1', ollama_probe: { online: false } },
    { tools_count: 0 },
  );
  await state.actions.checkStatus();
  state.setLocale('cs');
  const renderStatus = state.renderers.get('ai-status-badge');
  assert.ok(renderStatus);
  assert.match(renderStatus(), /^cs:/);
  assert.match(renderStatus(), /copy\.ollama\.unavailable/);
});

test('interpret request requires text and creates editable draft when family is known', async () => {
  const state = fixture();
  state.values.set('ai-intent-text', '');
  await assert.rejects(state.actions.interpret(), /describe.your.design.intent/);
  state.values.set('ai-intent-text', '  bracket  ');
  state.responses.push({ family: 'CYLINDER', parameters: { radius: 4 }, confidence: 0.9, intent: 'support' });
  await state.actions.interpret();
  assert.deepEqual(state.calls[0], ['/ai/interpret', 'POST', { text: 'bracket' }]);
  assert.equal(state.values.get('analysis-family'), 'CYLINDER');
  assert.deepEqual(state.drafts, [{ family: 'CYLINDER', parameters: { radius: 4 }, proposal_id: 'ai-intent-draft', confidence: 0.9, intent: 'support' }]);
  assert.match(state.reports[0] ?? '', /intent.recognized.confidence/);
});

test('hypothesis request binds project and selected scan, including empty evidence state', async () => {
  const state = fixture();
  state.setProjectId(null);
  await assert.rejects(state.actions.hypotheses(), /create.or.open.a.project/);
  state.setProjectId('project-1');
  state.responses.push([]);
  await state.actions.hypotheses();
  assert.deepEqual(state.calls[0], ['/projects/project-1/ai/hypotheses', 'POST', { asset_id: 'scan-1' }]);
  assert.match(state.text.get('ai-report') ?? '', /not.enough.evidence/);
  assert.match(state.reports[0] ?? '', /cannot.be.determined.safely/);
});

test('repair reports missing inputs and applies only explicit repaired parameters', async () => {
  const state = fixture();
  state.controls.delete('value-radius');
  await state.actions.repair();
  assert.equal(state.calls.length, 0);
  assert.match(state.reports[0] ?? '', /actual.dimensions.are.required/);

  state.controls.add('value-radius');
  state.controls.add('value-height');
  state.values.set('value-height', '');
  state.responses.push({ status: 'PROPOSAL', repaired_parameters: { radius: 5, height: 8 } });
  await state.actions.repair();
  assert.deepEqual(state.calls[0], ['/ai/repair', 'POST', { family: 'CYLINDER', parameters: { radius: 4, height: 0 } }]);
  assert.equal(state.values.get('value-radius'), '5');
  assert.equal(state.values.get('value-height'), '8');
  assert.match(state.text.get('ai-report') ?? '', /PROPOSAL/);
  assert.match(state.reports[1] ?? '', /correction.proposed/);
});

test('AI actions reject malformed responses before using their fields', async () => {
  const state = fixture();
  state.responses.push({ models: [{ model_id: 3, runtime: 'ollama' }], active_model: 'local-1' }, { tools_count: 0 });
  await state.actions.checkStatus();
  assert.match(state.text.get('ai-report') ?? '', /invalid/);
  assert.deepEqual(state.models, []);

  state.responses.push({ family: 4, confidence: 0.9 });
  await assert.rejects(state.actions.interpret(), /invalid/);

  state.responses.push({ status: 'PROPOSAL', repaired_parameters: { radius: Infinity } });
  await assert.rejects(state.actions.repair(), /invalid/);
  assert.equal(state.values.get('value-radius'), '4');
});
