export type CleaningAreaSelectionMode = "rectangle" | "lasso";
export type CleaningRegionRole = "remove" | "keep";
export type CleaningAreaPoint = [number, number, number];

export interface CleaningRegionStroke {
  center: CleaningAreaPoint;
  radius: number;
  [key: string]: unknown;
}

export interface CleaningAreaSelectionDependencies {
  projectId(): string | null;
  assetId(): string;
  asset(): { asset_id: string; calibrated: boolean } | null;
  isOriginalRawAsset(asset: unknown): boolean;
  cleaningKind(): string;
  radius(): number;
  generation(): number;
  resetRegions(): void;
  loadPreview(assetId: string, options: { cleaning: true; generation: number }): Promise<unknown>;
  role(): CleaningRegionRole;
  strokes(role: CleaningRegionRole): CleaningRegionStroke[];
  startAreaSelection(
    mode: CleaningAreaSelectionMode,
    callback: (points: CleaningAreaPoint[]) => void,
    limit: number,
  ): boolean;
  rememberStep(): void;
  invalidateReview(): void;
  renderStrokes(): void;
  setStatus(render: () => string): void;
  localizedError(render: () => string): Error;
  translate(key: string, values?: Record<string, string | number>): string;
  scrollToViewport(): void;
  report(render: () => string): void;
}

export function createCleaningAreaSelection(dependencies: CleaningAreaSelectionDependencies) {
  return async (mode: CleaningAreaSelectionMode): Promise<void> => {
    const assetId = dependencies.assetId();
    const projectId = dependencies.projectId();
    const radius = dependencies.radius();
    if (!projectId || !assetId) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.choose.a.project.and.part.scan"));
    }

    const asset = dependencies.asset();
    if (asset?.asset_id !== assetId || !dependencies.isOriginalRawAsset(asset)) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.regions.can.only.be.marked.on.an.original"));
    }
    if (asset.asset_id !== assetId || (!asset.calibrated && dependencies.cleaningKind() !== "outlier")) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.confirm.the.selected.scan.s.scale.first"));
    }
    if (!Number.isFinite(radius) || radius <= 0) {
      throw dependencies.localizedError(() => dependencies.translate("app.module.enter.a.positive.brush.radius"));
    }

    dependencies.resetRegions();
    const generation = dependencies.generation();
    if (!await dependencies.loadPreview(assetId, { cleaning: true, generation })) return;

    const role = dependencies.role();
    const strokes = dependencies.strokes(role);
    const remaining = 32 - strokes.length;
    if (remaining <= 0) {
      dependencies.setStatus(() => dependencies.translate("app.module.you.can.mark.up.to.32.locations.of"));
      return;
    }

    const started = dependencies.startAreaSelection(mode, points => {
      if (dependencies.projectId() !== projectId || dependencies.assetId() !== assetId) return;
      if (!points.length) {
        dependencies.setStatus(() => dependencies.translate("app.startCleaningAreaSelection.no.visible.scan.points.were.inside.the.selection"));
        return;
      }

      const currentRole = dependencies.role();
      const current = dependencies.strokes(currentRole);
      const available = 32 - current.length;
      if (available <= 0) {
        dependencies.setStatus(() => dependencies.translate("app.module.you.can.mark.up.to.32.locations.of"));
        return;
      }
      dependencies.rememberStep();
      current.push(...points.slice(0, available).map(center => ({ center, radius })));
      dependencies.invalidateReview();
      dependencies.renderStrokes();
      dependencies.report(() => dependencies.translate(
        "app.startCleaningAreaSelection.selected.visible.locations.review.the.orange.preview.and",
        { p1: Math.min(points.length, available) },
      ));
    }, remaining);
    if (!started) {
      throw dependencies.localizedError(() => dependencies.translate("app.startCleaningAreaSelection.the.scan.preview.is.unavailable.or.its.layer"));
    }

    dependencies.scrollToViewport();
    dependencies.report(() => dependencies.translate(
      mode === "rectangle"
        ? "app.startCleaningAreaSelection.drag.a.rectangle.around.visible.scan.points"
        : "app.startCleaningAreaSelection.drag.an.outline.around.visible.scan.points",
    ));
  };
}
