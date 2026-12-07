interface AnalysisProposal extends Record<string, unknown> {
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
  api<T>(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<T>;
  startReconstructionJob(request: ReconstructionRequest, prompt: () => string): Promise<void>;
  renderDraft(draft: Record<string, unknown>): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
}

export function createAnalysisActions(dependencies: AnalysisActionsDependencies) {
  const { projectId, assetId, api, renderDraft, translate, report, localizedError } = dependencies;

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
    const proposal = await api<AnalysisProposal>(`/projects/${selectedProjectId}/analyze`, 'POST', {
      expected_revision,
      asset_id: selectedAssetId,
      family,
    });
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
    const proposals = await api<readonly AnalysisProposal[]>(
      `/projects/${selectedProjectId}/proposals?asset_id=${selectedAssetId}`,
    );
    if (!isCurrent(selectedProjectId, selectedAssetId, generation)) return;
    if (!proposals.length) throw localizedError(() => translate('app.module.no.proposal.is.saved.for.this.scan'));
    const [proposal] = proposals;
    if (!proposal) return;
    renderDraft(proposal);
    report(() => translate('app.module.saved.proposal.loaded.and.integrity.checked.for.further'));
  }

  return { analyze, loadProposal };
}
