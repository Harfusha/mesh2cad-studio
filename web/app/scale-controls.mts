export interface ScaleControlsDependencies {
  document: Document;
  isCalibrated: () => boolean;
  renderWorkflowState: () => void;
  translate: (key: string) => string;
  bindText: (element: Element | null | undefined, render: () => string) => void;
}

export function calculateScaleFactor(scanLength: number, partLength: number): number | null {
  const scale = partLength / scanLength;
  return scanLength > 0 && partLength > 0 && Number.isFinite(scale) && scale >= 0.000001 && scale <= 1_000_000
    ? scale
    : null;
}

export function createScaleControls(deps: ScaleControlsDependencies) {
  const element = (id: string): HTMLElement | null => deps.document.getElementById(id);
  const input = (id: string): HTMLInputElement | null => element(id) as HTMLInputElement | null;
  const scaleInput = input('wizard-scale-input');
  const scaleReference = input('wizard-scale-reference');
  const customScalePanel = element('wizard-custom-scale-panel');
  const customScaleInput = input('wizard-custom-scale-input');
  const customScaleReference = input('wizard-custom-scale-reference');
  const calculator = element('wizard-scale-calculator') as HTMLFormElement | null;
  const calculatorDetails = element('wizard-scale-calculator-details') as HTMLDetailsElement | null;
  const calculatorStatus = element('wizard-scale-calculator-status');

  function updateAvailability(): void {
    const calibrated = deps.isCalibrated();
    const scaleEntry = element('wizard-scale-entry');
    if (scaleEntry) scaleEntry.hidden = calibrated;
    const toggle = element('wizard-custom-scale-toggle');
    toggle?.setAttribute('aria-expanded', String(customScalePanel?.hidden === false));
    const reference = scaleReference?.value.trim() || '';
    const normalized = reference.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const estimated = /approx|estimate|odhad|pribliz|\bcca\b/.test(normalized);
    const warning = element('wizard-scale-estimate-warning');
    if (warning) warning.hidden = calibrated || !estimated;
    deps.renderWorkflowState();
  }

  function updateCustomScale(): void {
    if (!customScalePanel || customScalePanel.hidden) return;
    if (scaleInput) scaleInput.value = customScaleInput?.value || '';
    if (scaleReference) scaleReference.value = customScaleReference?.value.trim() || '';
    updateAvailability();
  }

  function resetCalculator(): void {
    calculator?.reset();
    if (calculatorDetails) calculatorDetails.open = false;
    if (calculatorStatus) calculatorStatus.hidden = true;
  }

  for (const button of deps.document.querySelectorAll<HTMLButtonElement>('.scale-preset-btn')) {
    button.onclick = () => {
      const { scale, unit } = button.dataset;
      if (scale === undefined || unit === undefined) return;
      for (const preset of deps.document.querySelectorAll<HTMLButtonElement>('.scale-preset-btn')) {
        preset.classList.remove('is-selected');
        preset.setAttribute('aria-pressed', 'false');
      }
      button.classList.add('is-selected');
      button.setAttribute('aria-pressed', 'true');
      if (scaleInput) scaleInput.value = scale;
      if (scaleReference) scaleReference.value = `User confirmed source units: ${unit}`;
      if (customScalePanel) customScalePanel.hidden = true;
      if (customScaleInput) customScaleInput.value = '';
      if (customScaleReference) customScaleReference.value = '';
      resetCalculator();
      updateAvailability();
    };
  }

  const customScaleToggle = element('wizard-custom-scale-toggle');
  if (customScaleToggle) customScaleToggle.onclick = () => {
    if (!customScalePanel) return;
    customScalePanel.hidden = !customScalePanel.hidden;
    for (const button of deps.document.querySelectorAll<HTMLButtonElement>('.scale-preset-btn')) {
      button.classList.remove('is-selected');
      button.setAttribute('aria-pressed', 'false');
    }
    if (customScalePanel.hidden) {
      if (customScaleInput) customScaleInput.value = '';
      if (customScaleReference) customScaleReference.value = '';
      resetCalculator();
    } else {
      if (customScaleInput) customScaleInput.value = '';
      if (customScaleReference) customScaleReference.value = '';
      if (scaleInput) scaleInput.value = '';
      if (scaleReference) scaleReference.value = '';
      calculatorDetails?.querySelector('summary')?.focus();
    }
    updateAvailability();
  };

  customScaleInput?.addEventListener('input', () => {
    if (calculatorStatus) calculatorStatus.hidden = true;
    updateCustomScale();
  });
  customScaleReference?.addEventListener('input', updateCustomScale);
  calculatorDetails?.addEventListener('toggle', () => {
    if (calculatorDetails.open) calculator?.scrollIntoView({ block: 'nearest' });
  });
  calculator?.addEventListener('input', () => {
    if (calculatorStatus && !calculatorStatus.hidden && calculatorStatus.dataset['kind'] === 'success') {
      if (customScaleInput) customScaleInput.value = '';
      updateCustomScale();
    }
    if (calculatorStatus) calculatorStatus.hidden = true;
  });
  calculator?.addEventListener('submit', (event) => {
    event.preventDefault();
    const scanLength = input('wizard-scale-scan-length')?.valueAsNumber ?? Number.NaN;
    const partLength = input('wizard-scale-part-length')?.valueAsNumber ?? Number.NaN;
    const scale = calculateScaleFactor(scanLength, partLength);
    if (calculatorStatus) {
      calculatorStatus.hidden = false;
      calculatorStatus.dataset['kind'] = scale === null ? 'error' : 'success';
      deps.bindText(calculatorStatus, () => deps.translate(scale === null ? 'prepare.invalidLengths' : 'prepare.calculatedScale'));
    }
    if (scale === null) return;
    if (customScaleInput) customScaleInput.value = String(scale);
    updateCustomScale();
  });

  updateAvailability();
  return { updateAvailability, resetCalculator };
}
