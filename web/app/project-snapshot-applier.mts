import type { ProjectSnapshot } from "./project-library.mjs";
import type { StudioAsset, StudioProject } from "./studio-state.mjs";

export interface ProjectSnapshotApplierDependencies {
  uploadGeneration(): string | undefined;
  clearUploadProgress(generation: string): void;
  resetCleaning(): void;
  advanceGenerations(): void;
  clearSavedState(): void;
  setProject(project: StudioProject): void;
  clearMultiscan(): void;
  clearCompilerState(): void;
  clearPendingMultiscan(): void;
  syncWorkspaceVisibility(project: StudioProject): void;
  clearAsset(): void;
  updateRevision(revision: unknown): void;
  setProjectSelectors(projectId: string): void;
  renderAssets(assets: readonly StudioAsset[]): void;
  renderCandidates(candidates: readonly unknown[]): void;
  renderReferencePhotos(photos: unknown, projectId: string): void;
  setWizardStep(step: number): void;
  clearWorkflowFeedback(): void;
  selectAsset(asset: StudioAsset): void;
  setSelectedAssetId(assetId: string): void;
  setReconstructionJob(id: string, prompt: () => string): void;
  renderReconstructionProgress(job: unknown): void;
  renderSavedItems(snapshot: ProjectSnapshot): void;
  renderProjectsOverview(): void;
  currentProjectId(): string | undefined;
  projectSelectionGeneration(): number;
  candidateSelectionGeneration(): number;
  activeJobStates: readonly string[];
  pollReconstructionJob(id: string, projectId: string, isCurrent: () => boolean): Promise<unknown>;
  reconstructionPrompt(): (() => string) | null;
  makeReconstructionPrompt(): () => string;
  showCandidateResult(result: unknown, prompt: () => string): Promise<unknown>;
  reportError(error: unknown): void;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function createProjectSnapshotApplier(deps: ProjectSnapshotApplierDependencies) {
  return function applyProjectSnapshot(snapshot: ProjectSnapshot): void {
    const { project, assets, candidates, photos, reconstruction, job } = snapshot;
    const projectId = project["id"];
    if (typeof projectId !== "string" || projectId.length === 0) {
      throw new TypeError("Project snapshot is missing its project ID.");
    }

    const uploadGeneration = deps.uploadGeneration();
    if (uploadGeneration !== undefined) deps.clearUploadProgress(uploadGeneration);
    deps.resetCleaning();
    deps.advanceGenerations();
    deps.clearSavedState();
    deps.setProject(project);
    deps.clearMultiscan();
    deps.clearCompilerState();
    deps.clearPendingMultiscan();
    deps.syncWorkspaceVisibility(project);
    deps.clearAsset();
    deps.updateRevision(project["revision"]);
    deps.setProjectSelectors(projectId);
    deps.renderAssets(assets);
    deps.renderCandidates(candidates);
    deps.renderReferencePhotos(photos, projectId);
    deps.setWizardStep(1);
    deps.clearWorkflowFeedback();

    if (reconstruction && job) {
      const payload = reconstruction["payload"];
      const payloadAssetId = isRecord(payload) ? payload["asset_id"] : undefined;
      const jobAssetId = payloadAssetId || reconstruction["asset_id"];
      const jobAsset = assets.find(asset => isRecord(asset) && asset["asset_id"] === jobAssetId);
      if (isRecord(jobAsset)) {
        deps.selectAsset(jobAsset);
        const selectedAssetId = jobAsset["asset_id"];
        if (typeof selectedAssetId === "string") deps.setSelectedAssetId(selectedAssetId);
        deps.renderCandidates(candidates);
      }
      deps.setReconstructionJob(reconstruction.id, deps.makeReconstructionPrompt());
      deps.renderReconstructionProgress(job);
      deps.setWizardStep(3);
    }

    deps.renderSavedItems(snapshot);
    deps.renderProjectsOverview();

    const jobStatus = isRecord(job) ? job["status"] : undefined;
    if (!reconstruction || !job || typeof jobStatus !== "string" || !deps.activeJobStates.includes(jobStatus)) return;
    const projectGeneration = deps.projectSelectionGeneration();
    const candidateGeneration = deps.candidateSelectionGeneration();
    const isCurrent = (): boolean => deps.currentProjectId() === projectId
      && deps.projectSelectionGeneration() === projectGeneration;
    void deps.pollReconstructionJob(reconstruction.id, projectId, isCurrent).then(result => {
      if (result && isCurrent() && deps.candidateSelectionGeneration() === candidateGeneration) {
        void deps.showCandidateResult(result, deps.reconstructionPrompt() ?? deps.makeReconstructionPrompt());
      }
    }).catch(error => {
      if (isCurrent()) deps.reportError(error);
    });
  };
}
