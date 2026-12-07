export interface CleaningRegionHistoryController {
  switchAsset(assetId: string): boolean;
  remember(assetId: string): void;
  undo(assetId: string): boolean;
}

export interface CleaningRegionHistoryDependencies {
  controller: CleaningRegionHistoryController;
  incrementGeneration(): void;
  cancelAreaSelection(): void;
  cancelPointSelection(): void;
  invalidateReview(): void;
  renderStrokes(): void;
}

export function createCleaningRegionHistoryActions(deps: CleaningRegionHistoryDependencies) {
  function reset(assetId: string): void {
    if (!deps.controller.switchAsset(assetId)) return;
    deps.incrementGeneration();
    deps.cancelAreaSelection();
    deps.cancelPointSelection();
    deps.renderStrokes();
  }

  return {
    reset,
    remember(assetId: string): void {
      deps.controller.remember(assetId);
    },
    undo(assetId: string): void {
      reset(assetId);
      if (!deps.controller.undo(assetId)) {
        deps.renderStrokes();
        return;
      }
      deps.invalidateReview();
      deps.renderStrokes();
    },
  };
}
