export interface SavedScanAsset extends Record<string, unknown> {
  asset_id: string;
  original_name?: string;
  source_kind?: string;
  calibrated?: boolean;
}

export interface SavedScanOpenerDependencies {
  currentProjectId(): string | undefined;
  projectSelectionGeneration(): number;
  savedScanGeneration(): number;
  beginSavedScanGeneration(): number;
  incrementCandidateSelectionGeneration(): void;
  resetCandidatePreview(): void;
  run(action: () => Promise<void>, isCurrent: () => boolean): Promise<unknown>;
  loadAssets(projectId: string, timeoutMs: number): Promise<readonly SavedScanAsset[]>;
  chooseSavedScanError(): Error;
  scanNotFoundError(): Error;
  invalidateCleaningReview(): void;
  clearCleaningExclusions(): void;
  renderAssets(assets: readonly SavedScanAsset[]): void;
  setSelectedAssetId(assetId: string): void;
  selectAsset(asset: SavedScanAsset): void;
  element(id: string): Element | null;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string): string;
  setWizardStep(step: number): void;
  refreshReferencePhotos(): Promise<readonly unknown[]>;
  loadAssetPreview(assetId: string): Promise<unknown>;
  report(render: () => string): void;
}

export function createSavedScanOpener(deps: SavedScanOpenerDependencies) {
  return async function openSavedScan(id: string, { preserveStage = false } = {}): Promise<unknown> {
    const projectId = deps.currentProjectId();
    const projectGeneration = deps.projectSelectionGeneration();
    const generation = deps.beginSavedScanGeneration();
    deps.incrementCandidateSelectionGeneration();
    deps.resetCandidatePreview();
    const isCurrent = (): boolean => deps.currentProjectId() === projectId
      && deps.projectSelectionGeneration() === projectGeneration
      && generation === deps.savedScanGeneration();

    return deps.run(async () => {
      if (!projectId || !id) throw deps.chooseSavedScanError();
      const assets = await deps.loadAssets(projectId, 20_000);
      if (!isCurrent()) return;
      const asset = assets.find(item => item.asset_id === id);
      if (!asset) throw deps.scanNotFoundError();

      deps.invalidateCleaningReview();
      deps.clearCleaningExclusions();
      deps.renderAssets(assets);
      deps.setSelectedAssetId(id);
      deps.selectAsset(asset);
      deps.bindText(deps.element('wizard-stat-name'), () => deps.translate('copy.scan') + asset.original_name);
      deps.bindText(deps.element('wizard-stat-details'), () => asset.source_kind === 'DERIVED_CAD'
        ? deps.translate('app.module.derived.model.in.mm.this.is.not.a')
        : asset.calibrated
          ? deps.translate('app.selectAsset.scale.is.saved.in.the.project')
          : deps.translate('app.module.scale.is.not.confirmed.yet'));
      if (!preserveStage) deps.setWizardStep(2);

      const [photos, preview] = await Promise.all([
        deps.refreshReferencePhotos(),
        deps.loadAssetPreview(id),
      ]);
      if (preview && isCurrent()) {
        deps.report(() => deps.translate('app.module.scan.and.reference.data.loaded.reference.photos') + photos.length + '.');
      }
    }, isCurrent);
  };
}
