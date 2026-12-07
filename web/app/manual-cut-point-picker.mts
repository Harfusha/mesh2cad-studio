type Point3 = readonly [number, number, number];

export interface ManualCutPointPickerDependencies {
  projectId(): string | undefined;
  assetId(): string;
  generation(): number;
  loadPreview(assetId: string, options: { cleaning: true; generation: number }): Promise<unknown | null>;
  startPointSelection(callback: (point: unknown) => void): boolean;
  setPoint(point: Point3): void;
  markChanged(): void;
  updateGizmo(): void;
  scrollToViewport(): void;
  missingAssetError(): Error;
  unavailablePreviewError(): Error;
}

function point3(value: unknown): Point3 | null {
  if (!Array.isArray(value) || value.length !== 3 || !value.every(item => typeof item === 'number' && Number.isFinite(item))) return null;
  return [value[0] as number, value[1] as number, value[2] as number];
}

export function createManualCutPointPicker(deps: ManualCutPointPickerDependencies): () => Promise<void> {
  return async () => {
    const projectId = deps.projectId();
    const assetId = deps.assetId();
    if (!assetId) throw deps.missingAssetError();
    const generation = deps.generation();
    const isCurrent = (): boolean => projectId === deps.projectId()
      && assetId === deps.assetId()
      && generation === deps.generation();

    if (!await deps.loadPreview(assetId, { cleaning: true, generation }) || !isCurrent()) return;
    const started = deps.startPointSelection(value => {
      if (!isCurrent()) return;
      const point = point3(value);
      if (!point) return;
      deps.setPoint(point);
      deps.markChanged();
      deps.updateGizmo();
    });
    if (!started) throw deps.unavailablePreviewError();
    deps.scrollToViewport();
  };
}
