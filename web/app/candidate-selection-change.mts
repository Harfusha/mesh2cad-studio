export interface PendingCandidateRebase {
  stale?: boolean;
  rebaseReady?: boolean;
  rebaseCandidateId?: string | null;
}

export interface CandidateSelectionChangeDependencies {
  incrementGeneration(): void;
  clearViewerNbvOverlay(): void;
  hideAutotune(): void;
  clearCandidate(): void;
  updateModelIdentity(): void;
  clearRebuildParameters(): void;
  pendingChange(): PendingCandidateRebase | null;
  selectedCandidateId(): string;
  setRebaseDisabled(disabled: boolean): void;
  cancelFeatureSelection(): void;
  disableFeatureSelection(): void;
  clearFeatureTree(): void;
  setFeatureStatus(render: () => string): void;
  controls(): void;
  translate(key: string): string;
}

export function createCandidateSelectionChangeHandler(dependencies: CandidateSelectionChangeDependencies): () => void {
  return () => {
    dependencies.incrementGeneration();
    dependencies.clearViewerNbvOverlay();
    dependencies.hideAutotune();
    dependencies.clearCandidate();
    dependencies.updateModelIdentity();
    dependencies.clearRebuildParameters();
    const pending = dependencies.pendingChange();
    if (pending?.stale && pending.rebaseReady) {
      pending.rebaseCandidateId = dependencies.selectedCandidateId();
      dependencies.setRebaseDisabled(!pending.rebaseCandidateId);
    }
    dependencies.cancelFeatureSelection();
    dependencies.disableFeatureSelection();
    dependencies.clearFeatureTree();
    dependencies.setFeatureStatus(() => dependencies.translate("app.module.load.the.model.and.its.cad.surface.preview"));
    dependencies.controls();
  };
}
