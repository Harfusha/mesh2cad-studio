export interface CandidateRebuildModel {
  candidate_id: string;
  validation?: unknown;
  cad_ir: {
    family: string;
    parameters: Record<string, { value: unknown }>;
  };
}

interface CandidateRebuildResult {
  revision: number;
  candidate_id: string;
  validation: unknown;
  artifacts: unknown;
}

export interface CandidateRebuildDependencies {
  currentProjectId(): string | null;
  currentCandidate(): CandidateRebuildModel | null;
  projectGeneration(): number;
  candidateGeneration(): number;
  confirmed(): boolean;
  unlocked(): boolean;
  parameterKeys(family: string): readonly string[];
  value(key: string): string;
  revision(): number;
  updateRevision(revision: number): void;
  api(path: string, method: "POST", body: unknown): Promise<CandidateRebuildResult>;
  clearConfirmation(): void;
  bindValidation(render: () => string): void;
  showDownloads(artifacts: unknown): void;
  refreshCandidates(): Promise<unknown>;
  readCandidateForReview(projectId: string, candidateId: string): Promise<CandidateRebuildModel>;
  renderReviewedCandidate(candidate: CandidateRebuildModel, validation: unknown): void;
  loadCandidatePreviews(
    candidate: CandidateRebuildModel,
    projectId: string,
    candidateId: string,
    isCurrent: () => boolean,
  ): void;
  translate(key: string): string;
  localizedError(render: () => string): Error;
  report(message: () => string): void;
}

export function createCandidateRebuildAction(dependencies: CandidateRebuildDependencies): () => Promise<void> {
  return async () => {
    const candidate = dependencies.currentCandidate();
    if (!candidate || !dependencies.confirmed() || !dependencies.unlocked()) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.explicitly.unlock.the.edited.parameters.and.confirm.the"));
    }

    const changes: Record<string, number> = {};
    for (const key of dependencies.parameterKeys(candidate.cad_ir.family)) {
      const value = Number(dependencies.value(key));
      const previous = Number(candidate.cad_ir.parameters[key]?.value);
      if (!Number.isFinite(value) || value <= 0) {
        throw dependencies.localizedError(() => dependencies.translate("app.module.invalid.dimension") + key);
      }
      if (Math.abs(value - previous) > 1e-8) changes[key] = value;
    }
    if (Object.keys(changes).length === 0) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.no.parameters.have.changed"));
    }

    const projectId = dependencies.currentProjectId();
    if (!projectId) throw dependencies.localizedError(() => dependencies.translate("app.module.choose.a.model.to.edit"));
    const candidateId = candidate.candidate_id;
    const projectGeneration = dependencies.projectGeneration();
    const candidateGeneration = dependencies.candidateGeneration();
    const sameProject = () => dependencies.currentProjectId() === projectId
      && dependencies.projectGeneration() === projectGeneration;
    const sameSelection = () => sameProject() && dependencies.candidateGeneration() === candidateGeneration;
    const result = await dependencies.api(
      `/projects/${projectId}/cad/candidates/${candidateId}/rebuild`,
      "POST",
      {
        expected_revision: dependencies.revision(),
        changes,
        unlock_parameters: Object.keys(changes),
        user_confirmed: true,
      },
    );
    if (!sameProject()) return;
    if (result.revision > dependencies.revision()) dependencies.updateRevision(result.revision);
    if (!sameSelection() || dependencies.currentCandidate()?.candidate_id !== candidateId) {
      await dependencies.refreshCandidates();
      return;
    }

    dependencies.clearConfirmation();
    dependencies.bindValidation(() => JSON.stringify(result.validation, null, 2));
    dependencies.showDownloads(result.artifacts);
    await dependencies.refreshCandidates();
    if (!sameSelection() || dependencies.currentCandidate()?.candidate_id !== candidateId) return;
    const updated = await dependencies.readCandidateForReview(projectId, result.candidate_id);
    if (!sameSelection() || dependencies.currentCandidate()?.candidate_id !== candidateId) return;
    dependencies.renderReviewedCandidate(updated, updated.validation);
    void dependencies.loadCandidatePreviews(updated, projectId, result.candidate_id,
      () => sameSelection() && dependencies.currentCandidate()?.candidate_id === result.candidate_id);
    dependencies.report(() => dependencies.translate("app.module.new.cad.model") + result.candidate_id
      + dependencies.translate("app.module.created.original") + candidateId + dependencies.translate("app.module.preserved"));
  };
}
