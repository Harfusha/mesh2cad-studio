interface AiModelStatus {
  models: readonly { model_id: string; runtime: string }[];
  active_model: string;
  ollama_probe?: { online: boolean; version?: string };
  vram_budget?: { device_name: string; usable_budget_mb: number };
}
interface McpStatus { tools_count: number }
interface InterpretResult {
  family?: string;
  parameters?: Record<string, number>;
  confidence: number;
  intent?: unknown;
}
interface RepairResult {
  status: string;
  missing_parameters?: readonly string[];
  invalid_parameters?: readonly string[];
  repaired_parameters?: Readonly<Record<string, number>>;
}

export interface AiAssistantActionsDependencies {
  value(id: string): string;
  hasControl(id: string): boolean;
  setValue(id: string, value: string | number): void;
  disabled(id: string): boolean;
  setDisabled(id: string, disabled: boolean): void;
  setHidden(id: string, hidden: boolean): void;
  bindText(id: string, render: () => string): void;
  renderModels(models: readonly AiModelStatus['models'][number][]): void;
  translate(key: string, values?: Record<string, string | number>): string;
  projectErrorMessage(error: unknown): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
  api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown>;
  projectId(): string | null | undefined;
  assetId(): string | null | undefined;
  parameterKeys(family: string): readonly string[];
  renderDraft(draft: Record<string, unknown>): void;
}

export function createAiAssistantActions(dependencies: AiAssistantActionsDependencies) {
  const { translate, bindText, report, api, localizedError } = dependencies;

  function record(value: unknown): Record<string, unknown> | null {
    return typeof value === 'object' && value !== null && !Array.isArray(value)
      ? value as Record<string, unknown> : null;
  }

  function modelStatus(value: unknown): AiModelStatus {
    const status = record(value);
    const models = status?.['models'];
    const probe = record(status?.['ollama_probe']);
    const budget = record(status?.['vram_budget']);
    if (typeof status?.['active_model'] !== 'string' || !Array.isArray(models)
      || !models.every(item => typeof record(item)?.['model_id'] === 'string'
        && typeof record(item)?.['runtime'] === 'string')
      || (status && 'ollama_probe' in status && (!probe || typeof probe['online'] !== 'boolean'
        || (probe['version'] !== undefined && typeof probe['version'] !== 'string')))
      || (status && 'vram_budget' in status && (!budget || typeof budget['device_name'] !== 'string'
        || typeof budget['usable_budget_mb'] !== 'number' || !Number.isFinite(budget['usable_budget_mb'])
        || budget['usable_budget_mb'] < 0))) {
      throw new TypeError('AI model status response is invalid.');
    }
    return value as AiModelStatus;
  }

  function mcpStatus(value: unknown): McpStatus {
    const status = record(value);
    if (typeof status?.['tools_count'] !== 'number' || !Number.isSafeInteger(status['tools_count'])
      || status['tools_count'] < 0) throw new TypeError('MCP status response is invalid.');
    return value as McpStatus;
  }

  function interpretResult(value: unknown): InterpretResult {
    const result = record(value);
    if (!result || typeof result['confidence'] !== 'number' || !Number.isFinite(result['confidence'])
      || (result['family'] !== undefined && typeof result['family'] !== 'string')
      || (result['parameters'] !== undefined && (record(result['parameters']) === null
        || !Object.values(record(result['parameters']) ?? {}).every(item => typeof item === 'number' && Number.isFinite(item))))) {
      throw new TypeError('AI interpretation response is invalid.');
    }
    return value as InterpretResult;
  }

  function repairResult(value: unknown): RepairResult {
    const result = record(value);
    if (!result || typeof result['status'] !== 'string'
      || (result['missing_parameters'] !== undefined
        && (!Array.isArray(result['missing_parameters']) || !result['missing_parameters'].every(item => typeof item === 'string')))
      || (result['invalid_parameters'] !== undefined
        && (!Array.isArray(result['invalid_parameters']) || !result['invalid_parameters'].every(item => typeof item === 'string')))
      || (result['repaired_parameters'] !== undefined && (record(result['repaired_parameters']) === null
        || !Object.values(record(result['repaired_parameters']) ?? {}).every(item => typeof item === 'number' && Number.isFinite(item))))) {
      throw new TypeError('AI repair response is invalid.');
    }
    return value as RepairResult;
  }

  async function checkStatus(): Promise<void> {
    if (dependencies.disabled('ai-check-status')) return;
    dependencies.setDisabled('ai-check-status', true);
    dependencies.setHidden('ai-model-inventory', true);
    bindText('ai-status-badge', () => translate('settings.aiChecking'));
    try {
      const [aiData, mcpData] = await Promise.all([
        api('/ai/models').then(modelStatus),
        api('/mcp/status').then(mcpStatus),
      ]);
      dependencies.renderModels(aiData.models);
      dependencies.setHidden('ai-model-inventory', aiData.models.length === 0);
      const ollamaText = () => aiData.ollama_probe?.online
        ? translate('app.module.ollama.v.active', { p1: aiData.ollama_probe.version ?? '' })
        : translate('copy.ollama.unavailable');
      const vramText = aiData.vram_budget
        ? ` · GPU: ${aiData.vram_budget.device_name} (${aiData.vram_budget.usable_budget_mb} MiB VRAM)`
        : '';
      bindText('ai-status-badge', () => translate('app.module.model.mcp.tools', {
        p1: aiData.active_model,
        p2: ollamaText(),
        p3: vramText,
        p4: translate('app.module.agent.connection.unverified'),
        p5: mcpData.tools_count,
      }));
      bindText('ai-report', () => translate('app.module.the.application.offers.mcp.tools.agent.connectivity.cannot', {
        p1: mcpData.tools_count,
      }));
    } catch (error) {
      bindText('ai-status-badge', () => translate('settings.aiCheckFailed'));
      bindText('ai-report', () => dependencies.projectErrorMessage(error));
    } finally {
      dependencies.setDisabled('ai-check-status', false);
    }
  }

  async function interpret(): Promise<void> {
    const text = dependencies.value('ai-intent-text').trim();
    if (!text) throw localizedError(() => translate('app.module.describe.your.design.intent'));
    const result = interpretResult(await api('/ai/interpret', 'POST', { text }));
    bindText('ai-report', () => JSON.stringify(result, null, 2));
    if (result.family) {
      dependencies.setValue('analysis-family', result.family);
      if (result.parameters) {
        dependencies.renderDraft({
          family: result.family,
          parameters: result.parameters,
          proposal_id: 'ai-intent-draft',
          confidence: result.confidence,
          intent: result.intent,
        });
      }
    }
    report(() => translate('app.module.intent.recognized.confidence', {
      p1: result.family ?? '', p2: (result.confidence * 100).toFixed(0),
    }));
  }

  async function hypotheses(): Promise<void> {
    const projectId = dependencies.projectId();
    if (!projectId) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    const hypotheses = await api(`/projects/${projectId}/ai/hypotheses`, 'POST', {
      asset_id: dependencies.assetId() || null,
    });
    if (!Array.isArray(hypotheses)) throw new TypeError('AI hypotheses response must be an array.');
    if (hypotheses.length > 0) {
      bindText('ai-report', () => JSON.stringify(hypotheses, null, 2));
      report(() => translate('app.module.generated.construction.hypotheses', { p1: hypotheses.length }));
    } else {
      bindText('ai-report', () => translate('app.module.there.is.not.enough.evidence.to.propose.a'));
      report(() => translate('app.module.a.construction.hypothesis.cannot.be.determined.safely.from'));
    }
  }

  async function repair(): Promise<void> {
    const family = dependencies.value('analysis-family');
    const parameters: Record<string, number> = {};
    for (const key of dependencies.parameterKeys(family)) {
      if (dependencies.hasControl(`value-${key}`)) parameters[key] = Number(dependencies.value(`value-${key}`));
    }
    if (Object.keys(parameters).length === 0) {
      bindText('ai-report', () => translate('app.module.enter.dimensions.or.create.a.proposal.from.a'));
      report(() => translate('app.module.actual.dimensions.are.required.to.check.parameters'));
      return;
    }
    const result = repairResult(await api('/ai/repair', 'POST', { family, parameters }));
    bindText('ai-report', () => JSON.stringify(result, null, 2));
    if (result.status === 'NEEDS_USER_INPUT') {
      const needed = [...(result.missing_parameters ?? []), ...(result.invalid_parameters ?? [])];
      report(() => needed.length > 0
        ? translate('app.module.add.or.correct.these.dimensions', { p1: needed.join(', ') })
        : translate('app.module.a.safe.correction.cannot.be.determined.from.the'));
      return;
    }
    if (result.status === 'UNSUPPORTED_FAMILY') {
      report(() => translate('app.module.parameter.checking.does.not.support.this.solid.type'));
      return;
    }
    for (const [key, value] of Object.entries(result.repaired_parameters ?? {})) {
      if (dependencies.hasControl(`value-${key}`)) dependencies.setValue(`value-${key}`, value);
    }
    report(() => result.status === 'PROPOSAL'
      ? translate('app.module.correction.proposed.check.the.dimensions.before.building')
      : translate('app.module.no.parameter.correction.is.needed'));
  }

  return { checkStatus, interpret, hypotheses, repair };
}
