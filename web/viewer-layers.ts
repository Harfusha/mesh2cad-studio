(() => {
  type LayerName = 'scan' | 'cad' | 'proposal' | 'uncertainty' | 'unknown' | 'protected' | 'axis';
  type LayerRecord = Record<LayerName, boolean>;

  interface ViewerLayerOptions {
    availability: LayerRecord;
    visibility: LayerRecord;
    layerControls: readonly HTMLInputElement[];
    previewModeControls: readonly HTMLButtonElement[];
    fitViewButton: HTMLButtonElement | null;
    caliperButton: HTMLButtonElement | null;
    caliperMode: boolean;
    disableCaliperMode(): void;
    translate(key: string): string;
  }

  function isLayerName(value: string | undefined): value is LayerName {
    return value === 'scan' || value === 'cad' || value === 'proposal' || value === 'uncertainty' ||
      value === 'unknown' || value === 'protected' || value === 'axis';
  }

  function choosePreviewMode(mode: unknown, scanAvailable: boolean, modelAvailable: boolean): { scan: boolean; cad: boolean } | null {
    if (mode !== 'scan' && mode !== 'model' && mode !== 'compare') return null;
    if ((mode !== 'model' && !scanAvailable) || (mode !== 'scan' && !modelAvailable)) return null;
    return { scan: mode !== 'model', cad: mode !== 'scan' };
  }

  function syncLayerControls({
    availability,
    visibility,
    layerControls,
    previewModeControls,
    fitViewButton,
    caliperButton,
    caliperMode,
    disableCaliperMode,
    translate,
  }: ViewerLayerOptions): void {
    for (const control of layerControls) {
      const layer = control.dataset['viewLayer'];
      if (!isLayerName(layer)) continue;
      control.checked = visibility[layer];
      control.disabled = !availability[layer];
    }

    const scanVisible = availability.scan && visibility.scan;
    const modelVisible = availability.cad && visibility.cad;
    const canFit = availability.scan || availability.cad;
    const canMeasure = scanVisible || modelVisible;
    if (fitViewButton && fitViewButton.disabled === canFit) fitViewButton.disabled = !canFit;
    if (caliperButton && caliperButton.disabled === canMeasure) caliperButton.disabled = !canMeasure;
    if (!canMeasure && caliperMode) disableCaliperMode();

    for (const control of previewModeControls) {
      const mode = control.dataset['viewMode'];
      const availableForMode = mode === 'scan' ? availability.scan
        : mode === 'model' ? availability.cad
        : availability.scan && availability.cad;
      const selected = mode === 'scan' ? scanVisible && !modelVisible
        : mode === 'model' ? modelVisible && !scanVisible
        : scanVisible && modelVisible;
      control.disabled = !availableForMode;
      control.setAttribute('aria-pressed', String(Boolean(selected)));
      if (availableForMode) control.removeAttribute('title');
      else control.setAttribute('title', translate(mode === 'scan' ? 'viewer.needScanPreview' : mode === 'model' ? 'viewer.needModelPreview' : 'viewer.needBothPreviews'));
    }
  }

  const root = globalThis as typeof globalThis & {
    Scan2CADViewerLayers?: {
      choosePreviewMode: typeof choosePreviewMode;
      syncLayerControls: typeof syncLayerControls;
    };
  };
  root.Scan2CADViewerLayers = { choosePreviewMode, syncLayerControls };
})();
