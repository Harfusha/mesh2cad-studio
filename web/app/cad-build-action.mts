interface CadProposal {
  family: string;
  proposal_id: string;
}

interface CadBuildResult {
  revision: number;
  validation: unknown;
  artifacts: unknown;
}

interface CadBuildActionDependencies {
  projectId(): string | null | undefined;
  assetId(): string | null | undefined;
  projectGeneration(): number;
  proposal(): CadProposal | null | undefined;
  confirmed(): boolean;
  value(key: string): string;
  parameterKeys(family: string): readonly string[];
  usesStoredProposalIr(family: string): boolean;
  revision(): number;
  updateRevision(revision: number): void;
  clearConfirmation(): void;
  api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown>;
  bindValidation(render: () => string): void;
  showDownloads(artifacts: unknown): void;
  refreshCandidates(): Promise<unknown>;
  translate(key: string): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
}

export function createCadBuildAction(dependencies: CadBuildActionDependencies) {
  const { projectId, assetId, api, translate, report, localizedError } = dependencies;

  function parseBuildResult(value: unknown): CadBuildResult {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      throw new TypeError('CAD build response must be an object.');
    }
    const result = value as Record<string, unknown>;
    if (typeof result['revision'] !== 'number' || !Number.isSafeInteger(result['revision']) || result['revision'] < 0
      || !Object.hasOwn(result, 'validation') || !Object.hasOwn(result, 'artifacts')) {
      throw new TypeError('CAD build response is missing required fields.');
    }
    return value as CadBuildResult;
  }

  async function build(): Promise<void> {
    const selectedProjectId = projectId();
    const selectedAssetId = assetId();
    const proposal = dependencies.proposal();
    if (!proposal || !dependencies.confirmed()) {
      throw localizedError(() => translate('app.module.confirm.the.topology.and.dimensions'));
    }
    if (!selectedProjectId || !selectedAssetId) throw localizedError(() => translate('copy.choose.a.scan'));
    const generation = dependencies.projectGeneration();
    const isCurrent = () => projectId() === selectedProjectId && assetId() === selectedAssetId
      && dependencies.projectGeneration() === generation
      && dependencies.proposal()?.proposal_id === proposal.proposal_id;

    const storedIr = dependencies.usesStoredProposalIr(proposal.family);
    const params: Record<string, number> = {};
    if (!storedIr) {
      for (const key of dependencies.parameterKeys(proposal.family)) {
        const value = Number(dependencies.value(key));
        if (!Number.isFinite(value) || value <= 0) {
          throw localizedError(() => translate('app.module.invalid.value') + key);
        }
        params[key] = value;
      }
    }
    const endpoint = storedIr
      ? 'cad/build/parametric-family'
      : proposal.family === 'COAXIAL_THROUGH_BORE_SLEEVE'
        ? 'cad/build/sleeve'
        : proposal.family === 'ANGLE_BRACKET_L'
          ? 'cad/build/bracket'
          : proposal.family === 'GENERAL_ARBITRARY'
            ? 'cad/build/general'
            : 'cad/build';
    const result = parseBuildResult(await api(`/projects/${selectedProjectId}/${endpoint}`, 'POST', {
      expected_revision: dependencies.revision(),
      asset_id: selectedAssetId,
      proposal_id: proposal.proposal_id,
      user_confirmed: true,
      ...(storedIr ? { family: proposal.family } : params),
    }));
    if (!isCurrent()) return;
    dependencies.updateRevision(result.revision);
    dependencies.clearConfirmation();
    dependencies.bindValidation(() => JSON.stringify(result.validation, null, 2));
    dependencies.showDownloads(result.artifacts);
    await dependencies.refreshCandidates();
    if (!isCurrent()) return;
    report(() => translate('app.module.step.export.and.reimport.completed.surface.observation.evidence'));
  }

  return { build };
}
