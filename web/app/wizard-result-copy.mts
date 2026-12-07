interface CandidateCopy {
  state: 'candidate' | 'open_surface';
  readonly title: string;
  readonly description: string;
}

interface Dependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null, render: () => string): unknown;
  translate(key: string, values?: Record<string, string | number>): string;
  locale(): string;
  candidateResultCopy(candidate: unknown): CandidateCopy;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function renderWizardResultCopy(deps: Dependencies, candidate: unknown): void {
  const description = deps.element('wizard-success-desc');
  if (!description) return;

  const copy = () => deps.candidateResultCopy(candidate);
  const title = deps.element('wizard-success-title');
  if (title) deps.bindText(title, () => copy().title);
  const icon = deps.element('wizard-success-icon');
  if (icon) deps.bindText(icon, () => copy().state === 'open_surface' ? '!' : '✓');
  const banner = deps.element('wizard-success-banner');
  if (banner) banner.dataset['state'] = copy().state;
  const openSurfaceHelp = deps.element('wizard-open-surface-help');
  if (openSurfaceHelp) openSurfaceHelp.hidden = copy().state !== 'open_surface';

  const validation = record(record(candidate)?.['validation']);
  const deviation = record(validation?.['simplification_deviation'])?.['max_mm'];
  deps.bindText(description, () => copy().description + (typeof deviation === 'number' && Number.isFinite(deviation)
    ? deps.translate('app.setWizardResultCopy.mesh.simplification.the.maximum.sampled.deviation.is.an', {
      p1: deviation.toLocaleString(deps.locale(), { maximumSignificantDigits: 4 }),
    })
    : ''));
}
