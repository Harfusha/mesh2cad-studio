export interface ClearAssetState {
  frame: unknown | null;
  asset: unknown | null;
  reconstructionJob: unknown | null;
  reconstructionJobId: string | null;
  reconstructionPrompt: unknown | null;
  workflowBusy: boolean;
}

export interface ClearAssetDependencies {
  state: ClearAssetState;
  resetCandidatePreview(): void;
  clearViewer(): void;
  clearEditorAssetId(): void;
  updateAssetLabel(message: () => string): void;
  clearAssetList(): void;
  clearDraft(): void;
  unknownAssetMessage(): string;
}

export function createClearAsset(dependencies: ClearAssetDependencies): () => void {
  return () => {
    dependencies.resetCandidatePreview();
    dependencies.clearViewer();
    dependencies.state.frame = null;
    dependencies.state.asset = null;
    dependencies.clearEditorAssetId();
    dependencies.state.reconstructionJob = null;
    dependencies.state.reconstructionJobId = null;
    dependencies.state.reconstructionPrompt = null;
    dependencies.state.workflowBusy = false;
    dependencies.updateAssetLabel(dependencies.unknownAssetMessage);
    dependencies.clearAssetList();
    dependencies.clearDraft();
  };
}
