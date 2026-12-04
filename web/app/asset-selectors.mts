interface ScanAsset {
  asset_id: string;
  original_name: string;
}

interface AssetSelectorInputs {
  assetList: HTMLSelectElement;
  part: HTMLSelectElement;
  fixture: HTMLSelectElement;
  fixtureUpload: HTMLButtonElement;
  propose: HTMLButtonElement;
  assets: unknown;
  hasProject: boolean;
  translatedOption: (label: () => string, value: string) => HTMLOptionElement;
  translate: (key: string) => string;
}

function readAssets(value: unknown): ScanAsset[] {
  if (!Array.isArray(value)) throw new TypeError('Asset list must be an array');
  return value.filter((asset: unknown): asset is ScanAsset => {
    if (typeof asset !== 'object' || asset === null) return false;
    const record = asset as Record<string, unknown>;
    return typeof record['asset_id'] === 'string' && record['asset_id'].length > 0
      && typeof record['original_name'] === 'string';
  });
}

export function renderAssetSelectors(inputs: AssetSelectorInputs): void {
  const assets = readAssets(inputs.assets);
  const selectors: Array<[HTMLSelectElement, () => string]> = [
    [inputs.assetList, () => inputs.translate('app.clearAsset.choose.a.saved.scan')],
    [inputs.part, () => inputs.translate('app.fillCleaningAssetSelectors.choose.the.part.scan')],
    [inputs.fixture, () => inputs.translate('app.fillCleaningAssetSelectors.choose.a.separate.stand.scan')],
  ];
  for (const [select, placeholder] of selectors) {
    const selected = select.value;
    select.replaceChildren(inputs.translatedOption(placeholder, ''));
    for (const asset of assets) select.add(inputs.translatedOption(() => asset.original_name, asset.asset_id));
    if (assets.some(asset => asset.asset_id === selected)) select.value = selected;
  }
  inputs.fixtureUpload.disabled = !inputs.hasProject;
  inputs.propose.disabled = !inputs.hasProject;
}
