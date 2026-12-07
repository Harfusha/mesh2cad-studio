type Point3 = readonly [number, number, number];
export type CleaningRegionRole = 'remove' | 'keep';

export interface CleaningRegionBrushStroke {
  center: Point3;
  radius: number;
}

interface CleaningAsset {
  asset_id: string;
  calibrated?: boolean;
}

type BrushPickerError = 'project-asset' | 'original' | 'calibration' | 'radius';

export interface CleaningRegionBrushDependencies {
  projectId(): string | undefined;
  assetId(): string;
  asset(): CleaningAsset | null | undefined;
  isOriginalRaw(asset: CleaningAsset | null | undefined): boolean;
  cleaningKind(): string;
  radius(): number;
  generation(): number;
  resetRegions(): void;
  loadPreview(assetId: string, options: { cleaning: true; generation: number }): Promise<unknown | null>;
  startMultiPointSelection(callback: (point: Point3) => boolean): boolean;
  role(): CleaningRegionRole;
  strokes(role: CleaningRegionRole): CleaningRegionBrushStroke[];
  rememberStep(): void;
  invalidateReview(options: { keepPicker: true }): void;
  renderStrokes(): void;
  showLimit(): void;
  scrollToViewport(): void;
  reportStarted(): void;
  invalidInputError(reason: BrushPickerError): Error;
  unavailablePreviewError(): Error;
}

export function createCleaningRegionBrushPicker(deps: CleaningRegionBrushDependencies): () => Promise<void> {
  return async () => {
    const projectId = deps.projectId();
    const assetId = deps.assetId();
    if (!projectId || !assetId) throw deps.invalidInputError('project-asset');
    const asset = deps.asset();
    if (asset?.asset_id !== assetId || !deps.isOriginalRaw(asset)) throw deps.invalidInputError('original');
    const radius = deps.radius();
    if ((!asset.calibrated && deps.cleaningKind() !== 'outlier')) throw deps.invalidInputError('calibration');
    if (!Number.isFinite(radius) || radius <= 0) throw deps.invalidInputError('radius');

    deps.resetRegions();
    let generation = deps.generation();
    if (!await deps.loadPreview(assetId, { cleaning: true, generation })) return;
    const started = deps.startMultiPointSelection(point => {
      if (deps.projectId() !== projectId || deps.assetId() !== assetId || deps.generation() !== generation) return false;
      const strokes = deps.strokes(deps.role());
      if (strokes.length >= 32) {
        deps.showLimit();
        return true;
      }
      deps.rememberStep();
      strokes.push({ center: point, radius });
      deps.invalidateReview({ keepPicker: true });
      generation = deps.generation();
      deps.renderStrokes();
      return true;
    });
    if (!started) throw deps.unavailablePreviewError();
    deps.scrollToViewport();
    deps.reportStarted();
  };
}
