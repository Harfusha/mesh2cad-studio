export interface AssetPreviewOptions {
  cleaning?: boolean;
  generation?: number;
}

interface PreviewViewer {
  setPreview(document: unknown): void;
}

export interface AssetPreviewDependencies {
  projectId(): string | undefined;
  projectGeneration(): number;
  candidateGeneration(): number;
  nextPreviewGeneration(): number;
  previewGeneration(): number;
  cleaningGeneration(): number;
  selectedAssetId(): string | undefined;
  invalidateCleaningReview(): void;
  resetCleaningRegions(): void;
  requestPreview(path: string): Promise<unknown>;
  waitForViewer(): Promise<PreviewViewer>;
  renderCleaningRegions(): void;
  missingSelectionError(): Error;
}

export interface ScanViewLoadDependencies {
  hasSelection(): boolean;
  assetId(): string | undefined;
  loadAssetPreview(assetId: string | undefined): Promise<unknown | null>;
  displayedCount(): number;
  missingSelectionError(): Error;
  translate(key: string): string;
  report(render: () => string): void;
}

export function createScanViewLoadAction(deps: ScanViewLoadDependencies): () => Promise<void> {
  return async () => {
    if (!deps.hasSelection()) throw deps.missingSelectionError();
    if (!await deps.loadAssetPreview(deps.assetId())) return;
    deps.report(() => deps.translate('app.module.scan.preview')
      + deps.displayedCount()
      + deps.translate('app.module.points.dimensions.are.approximate'));
  };
}

export function createAssetPreviewLoader(deps: AssetPreviewDependencies) {
  return async function loadAssetPreview(assetId: string | undefined, options: AssetPreviewOptions = {}): Promise<unknown | null> {
    const projectId = deps.projectId();
    if (!projectId || !assetId) throw deps.missingSelectionError();
    const projectGeneration = deps.projectGeneration();
    const candidateGeneration = deps.candidateGeneration();
    const previewGeneration = deps.nextPreviewGeneration();
    if (!options.cleaning) deps.invalidateCleaningReview();
    if (assetId === deps.selectedAssetId()) deps.resetCleaningRegions();

    const document = await deps.requestPreview(
      `/projects/${projectId}/assets/${assetId}/preview?max_points=3000${options.cleaning ? '&scan_frame=true' : ''}`,
    );
    const isCurrent = (): boolean => previewGeneration === deps.previewGeneration()
      && deps.projectId() === projectId
      && deps.projectGeneration() === projectGeneration
      && deps.candidateGeneration() === candidateGeneration
      && (options.generation === undefined || options.generation === deps.cleaningGeneration());
    if (!isCurrent()) return null;

    const viewer = await deps.waitForViewer();
    if (!isCurrent()) return null;
    viewer.setPreview(document);
    if (assetId === deps.selectedAssetId()) deps.renderCleaningRegions();
    return document;
  };
}
