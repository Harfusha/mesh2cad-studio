interface AnalysisProposal extends Record<string, unknown> {
  family: string;
  parameters: Record<string, unknown>;
}

interface RevisionedAnalysisProposal extends AnalysisProposal {
  revision: number;
}

interface ReconstructionRequest {
  expected_revision: number;
  asset_id: string;
  user_confirmed: true;
  enable_design_intent: false;
}

interface AnalysisActionsDependencies {
  projectId(): string | null | undefined;
  assetId(): string | null | undefined;
  projectGeneration(): number;
  family(): string;
  frameAvailable(): boolean;
  revision(): number;
  updateRevision(revision: number): void;
  api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown>;
  startReconstructionJob(request: ReconstructionRequest, prompt: () => string): Promise<void>;
  renderDraft(draft: Record<string, unknown>): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
}

export function createAnalysisActions(dependencies: AnalysisActionsDependencies) {
  const { projectId, assetId, api, renderDraft, translate, report, localizedError } = dependencies;

  function parseProposal(value: unknown): AnalysisProposal {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      throw new TypeError('Analysis proposal response must be an object.');
    }
    const proposal = value as Record<string, unknown>;
    const parameters = proposal['parameters'];
    if (typeof proposal['family'] !== 'string' || typeof parameters !== 'object'
      || parameters === null || Array.isArray(parameters)) {
      throw new TypeError('Analysis proposal response is missing required fields.');
    }
    return value as AnalysisProposal;
  }

  function parseAnalysisResponse(value: unknown): RevisionedAnalysisProposal {
    parseProposal(value);
    const revision = (value as Record<string, unknown>)['revision'];
    if (typeof revision !== 'number' || !Number.isSafeInteger(revision) || revision < 0) {
      throw new TypeError('Analysis proposal response is missing its revision.');
    }
    return value as RevisionedAnalysisProposal;
  }

  function parseProposals(value: unknown): AnalysisProposal[] {
    if (!Array.isArray(value)) throw new TypeError('Saved proposals response must be an array.');
    return value.map(parseProposal);
  }

  function isCurrent(selectedProjectId: string, selectedAssetId: string, generation: number): boolean {
    return projectId() === selectedProjectId && assetId() === selectedAssetId
      && dependencies.projectGeneration() === generation;
  }

  async function analyze(): Promise<void> {
    const selectedProjectId = projectId();
    const selectedAssetId = assetId();
    const generation = dependencies.projectGeneration();
    if (!selectedProjectId || !selectedAssetId) throw localizedError(() => translate('copy.choose.a.scan'));
    const family = dependencies.family();
    if (family === 'COAXIAL_THROUGH_BORE_SLEEVE' && !dependencies.frameAvailable()) {
      throw localizedError(() => translate('app.module.for.a.sleeve.load.and.confirm.part.local'));
    }
    const expected_revision = dependencies.revision();
    if (family === 'GENERAL_ARBITRARY') {
      await dependencies.startReconstructionJob({
        expected_revision,
        asset_id: selectedAssetId,
        user_confirmed: true,
        enable_design_intent: false,
      }, () => translate('app.module.the.first.proposal.from.the.scan.surface.is'));
      return;
    }
    const proposal = parseAnalysisResponse(await api(`/projects/${selectedProjectId}/analyze`, 'POST', {
      expected_revision,
      asset_id: selectedAssetId,
      family,
    }));
    if (!isCurrent(selectedProjectId, selectedAssetId, generation)) return;
    dependencies.updateRevision(proposal.revision);
    renderDraft(proposal);
    report(() => translate('app.module.proposal.ready.for.review.no.cad.model.has'));
  }

  async function loadProposal(): Promise<void> {
    const selectedProjectId = projectId();
    const selectedAssetId = assetId();
    const generation = dependencies.projectGeneration();
    if (!selectedProjectId) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    if (!selectedAssetId) throw localizedError(() => translate('copy.choose.a.scan'));
    const proposals = parseProposals(await api(`/projects/${selectedProjectId}/proposals?asset_id=${selectedAssetId}`));
    if (!isCurrent(selectedProjectId, selectedAssetId, generation)) return;
    if (!proposals.length) throw localizedError(() => translate('app.module.no.proposal.is.saved.for.this.scan'));
    const [proposal] = proposals;
    if (!proposal) return;
    renderDraft(proposal);
    report(() => translate('app.module.saved.proposal.loaded.and.integrity.checked.for.further'));
  }

  return { analyze, loadProposal };
}
