export interface CleaningModeDependencies {
  mode: string;
  calibrated: boolean;
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string): string;
  applyCoordinateSpace(space: 'MM' | 'SOURCE_UNITS'): void;
  renderRegionStrokes(): void;
  cleaningSymmetryChanged(): void;
  clearAxisGizmo(): void;
}

export interface CleaningSymmetryControlDependencies {
  mode: string;
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string): string;
  updateAxisGizmoPreview(): void;
  clearAxisGizmo(): void;
}

export function updateCleaningSymmetryControls(dependencies: CleaningSymmetryControlDependencies): void {
  const mirror = dependencies.mode === 'MIRROR_PLANE';
  const mirrorCross = dependencies.mode === 'MIRROR_CROSS';
  dependencies.element('clean-axis-controls')!.hidden = mirror;
  dependencies.element('clean-plane-controls')!.hidden = !mirror;
  const axisGizmo = dependencies.element('clean-axis-gizmo') as HTMLInputElement;
  axisGizmo.disabled = mirror || mirrorCross;
  dependencies.element('clean-axis-gizmo-label')!.hidden = mirror || mirrorCross;
  dependencies.bindText(dependencies.element('clean-axis-heading'), () => dependencies.translate(
    mirrorCross
      ? 'app.cleaningSymmetryChanged.adjust.cross.position.and.rotation'
      : 'app.cleaningSymmetryChanged.adjust.axis.position.and.rotation',
  ));
  const cross = mirrorCross || axisGizmo.value === 'cross';
  dependencies.element('clean-axis-cross-view')!.hidden = mirror || !cross;
  dependencies.element('clean-axis-line-view')!.hidden = mirror || cross;
  if (mirror) dependencies.clearAxisGizmo();
  else dependencies.updateAxisGizmoPreview();
}

export function updateCleaningMode(dependencies: CleaningModeDependencies): void {
  const { mode, calibrated } = dependencies;
  const outlierMode = mode === 'outlier';
  dependencies.element('cleaning-fixture-fields')!.hidden = mode !== 'fixture';
  dependencies.element('cleaning-manual-fields')!.hidden = mode !== 'manual';
  dependencies.element('cleaning-region-fields')!.hidden = mode !== 'region' && !outlierMode;
  dependencies.element('cleaning-outlier-fields')!.hidden = !outlierMode;
  const regionRole = dependencies.element('clean-region-role') as HTMLSelectElement | null;
  const removeRole = regionRole?.querySelector<HTMLOptionElement>('option[value="remove"]');
  if (removeRole) removeRole.hidden = outlierMode;
  if (outlierMode && regionRole) regionRole.value = 'keep';
  if (mode === 'region' || outlierMode) dependencies.applyCoordinateSpace(calibrated ? 'MM' : 'SOURCE_UNITS');
  const regionHelp = dependencies.element('clean-region-mode-help');
  if (regionHelp) dependencies.bindText(regionHelp, () => dependencies.translate(
    outlierMode
      ? 'app.cleaningModeChanged.use.the.keep.brush.to.mark.thin.features'
      : 'app.cleaningModeChanged.click.the.preview.to.mark.faces.for.removal',
  ));
  if (mode === 'region' || outlierMode) dependencies.renderRegionStrokes();
  dependencies.element('cleaning-symmetry-fields')!.hidden = mode !== 'symmetry';
  if (mode === 'symmetry') dependencies.cleaningSymmetryChanged();
  else dependencies.clearAxisGizmo();
}
