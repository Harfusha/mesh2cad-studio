export interface CandidateLoadDocument extends Record<string, unknown> {
  candidate_id: string;
}

export interface CandidateLoadDependencies {
  currentProjectId(): string | null;
  selectedCandidateId(): string;
  projectGeneration(): number;
  candidateGeneration(): number;
  advanceCandidateGeneration(): number;
  run(action: () => unknown | Promise<unknown>, shouldReport: () => boolean): Promise<void>;
  readCandidateForReview(projectId: string, candidateId: string): Promise<CandidateLoadDocument>;
  renderCandidate(candidate: CandidateLoadDocument): void;
  setWizardResultCopy(candidate: CandidateLoadDocument): void;
  renderWizardDownloads(candidate: CandidateLoadDocument): void;
  setWizardStep(step: number): void;
  loadCandidatePreviews(
    candidate: CandidateLoadDocument,
    projectId: string,
    candidateId: string,
    isCurrent: () => boolean,
  ): void;
  localizedError(render: () => string): Error;
  translate(key: string): string;
  report(message: () => string): void;
}

export function createCandidateLoadAction(dependencies: CandidateLoadDependencies): () => Promise<void> {
  return () => {
    const projectId = dependencies.currentProjectId();
    const candidateId = dependencies.selectedCandidateId();
    const projectGeneration = dependencies.projectGeneration();
    const candidateGeneration = dependencies.advanceCandidateGeneration();
    const isCurrent = () => dependencies.currentProjectId() === projectId
      && dependencies.projectGeneration() === projectGeneration
      && dependencies.candidateGeneration() === candidateGeneration
      && dependencies.selectedCandidateId() === candidateId;
    return dependencies.run(async () => {
      if (!projectId || !candidateId) {
        throw dependencies.localizedError(() => dependencies.translate("app.module.choose.a.parent.model"));
      }
      const candidate = await dependencies.readCandidateForReview(projectId, candidateId);
      if (!isCurrent()) return;
      dependencies.renderCandidate(candidate);
      dependencies.setWizardResultCopy(candidate);
      dependencies.renderWizardDownloads(candidate);
      dependencies.setWizardStep(4);
      dependencies.report(() => dependencies.translate("app.module.model.loaded.it.remains.unchanged.until.you.confirm"));
      void dependencies.loadCandidatePreviews(candidate, projectId, candidateId, isCurrent);
    }, isCurrent);
  };
}
