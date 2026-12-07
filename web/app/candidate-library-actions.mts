export interface SavedExportsCandidate extends Record<string, unknown> {
  candidate_id: string;
  validation?: unknown;
}

export interface SavedExportsDependencies {
  currentProjectId(): string | null;
  selectedCandidateId(): string | null;
  projectGeneration(): number;
  candidateGeneration(): number;
  readCandidateForReview(projectId: string, candidateId: string): Promise<SavedExportsCandidate>;
  refreshCandidates(): Promise<unknown[]>;
  useCandidateForCleaning(candidateId: string): Promise<void>;
  renderReviewedCandidate(candidate: SavedExportsCandidate, validation: unknown): void;
  loadCandidatePreviews(
    candidate: SavedExportsCandidate,
    projectId: string,
    candidateId: string,
    isCurrent: () => boolean,
  ): void;
  localizedError(render: () => string): Error;
  translate(key: string): string;
  report(message: () => string): void;
}

export function createCandidateLibraryActions(dependencies: SavedExportsDependencies) {
  async function loadExports(): Promise<void> {
    const projectId = dependencies.currentProjectId();
    const candidateId = dependencies.selectedCandidateId();
    if (!projectId || !candidateId) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.choose.a.model.to.edit"));
    }

    const projectGeneration = dependencies.projectGeneration();
    const candidateGeneration = dependencies.candidateGeneration();
    const isCurrent = () => dependencies.currentProjectId() === projectId
      && dependencies.projectGeneration() === projectGeneration
      && dependencies.candidateGeneration() === candidateGeneration
      && dependencies.selectedCandidateId() === candidateId;
    const candidate = await dependencies.readCandidateForReview(projectId, candidateId);
    if (!isCurrent()) return;
    await dependencies.refreshCandidates();
    if (!isCurrent()) return;
    dependencies.renderReviewedCandidate(candidate, candidate.validation);
    void dependencies.loadCandidatePreviews(candidate, projectId, candidateId, isCurrent);
    dependencies.report(() => dependencies.translate("app.module.saved.exports.restored.from.project.files"));
  }

  async function refreshCandidates(): Promise<void> {
    const candidates = await dependencies.refreshCandidates();
    dependencies.report(() => `${dependencies.translate("app.module.loaded")}${candidates.length}${dependencies.translate("app.module.immutable.cad.candidates")}`);
  }

  async function continueCandidateToCleaning(): Promise<void> {
    const candidateId = dependencies.selectedCandidateId();
    if (!candidateId) throw dependencies.localizedError(() => dependencies.translate("app.module.choose.a.model.to.edit"));
    await dependencies.useCandidateForCleaning(candidateId);
  }

  return { loadExports, refreshCandidates, continueCandidateToCleaning };
}
