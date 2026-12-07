import { selectStudioAsset, type StudioAsset, type StudioState } from './studio-state.mjs';

export interface StudioAssetSelectorDependencies {
  state: StudioState;
  document: Document;
  element(id: string): HTMLElement | null;
  incrementSelectionGeneration(): void;
  resetCandidatePreview(): void;
  viewer(): { clear(): void } | null | undefined;
  clearDraft(): void;
  resetScaleCalculator(): void;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string): string;
  controls(): void;
  updateWizardRunAvailability(): void;
}

export function createStudioAssetSelector(dependencies: StudioAssetSelectorDependencies): (asset: StudioAsset) => void {
  return (asset: StudioAsset): void => {
    dependencies.incrementSelectionGeneration();
    dependencies.resetCandidatePreview();
    dependencies.viewer()?.clear();
    selectStudioAsset(dependencies.state, asset);
    const editor = dependencies.element('editor-panel');
    if (editor) editor.dataset['pcvrAssetId'] = asset.asset_id;
    dependencies.clearDraft();
    for (const preset of dependencies.document.querySelectorAll('.scale-preset-btn')) {
      preset.classList.remove('is-selected');
      preset.setAttribute('aria-pressed', 'false');
    }
    for (const id of ['wizard-scale-input', 'wizard-scale-reference', 'wizard-custom-scale-input', 'wizard-custom-scale-reference']) {
      const input = dependencies.element(id) as HTMLInputElement | null;
      if (input) input.value = '';
    }
    const customScalePanel = dependencies.element('wizard-custom-scale-panel');
    if (customScalePanel) customScalePanel.hidden = true;
    dependencies.resetScaleCalculator();
    dependencies.bindText(dependencies.element('frame-report'), () => dependencies.translate('app.selectAsset.model.alignment.is.not.confirmed'));
    const frameConfirm = dependencies.element('frame-confirm') as HTMLInputElement | null;
    if (frameConfirm) frameConfirm.checked = false;
    dependencies.bindText(dependencies.element('calibration-report'), () => dependencies.translate(
      asset.source_kind === 'DERIVED_CAD'
        ? 'app.selectAsset.derived.model.units.mm.this.is.not.a'
        : asset.calibrated ? 'app.selectAsset.scale.is.saved.in.the.project' : 'app.selectAsset.scale.is.not.confirmed',
    ));
    dependencies.bindText(dependencies.element('asset'), () => asset.original_name);
    dependencies.controls();
    dependencies.updateWizardRunAvailability();
  };
}
