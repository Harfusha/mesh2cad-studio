export interface StatisticalOutlierReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  viewer(): {
    setProposalPreview?(points: unknown[], caption?: () => string): void;
    setFixtureComparison?(value: { display_points: readonly unknown[]; new_boundary_preview: readonly unknown[] }): void;
    showFixtureComparison?(mode: 'after'): void;
  } | null | undefined;
}

export interface LimitedCutPreviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  locale(): string;
  cleaningGuidance(): string;
  viewer(): {
    setUnknownRegions?(regions: unknown[]): void;
    setProposalPreview?(points: unknown[], caption?: () => string): void;
    setUncertaintyPreview?(points: unknown[]): void;
    setFixtureComparison?(preview: Record<string, unknown>): void;
  } | null | undefined;
}

export function renderLimitedCutPreview(result: unknown, dependencies: LimitedCutPreviewDependencies): boolean {
  const data = record(result);
  const mesh = record(data?.['mesh_review']);
  const afterPreview = record(mesh?.['after_preview']);
  if (data?.['kind'] !== 'MANUAL_FIXTURE_CUT' || !mesh || !afterPreview) return false;
  const deviation = record(afterPreview['deviation']);
  const formatMm = (value: unknown): string | null => typeof value === 'number' && Number.isFinite(value)
    ? `${value.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 })} mm`
    : null;
  const deviationText = (): string => {
    const maximum = deviation?.['max_mm'];
    if (typeof maximum !== 'number' || !Number.isFinite(maximum)) return '';
    return dependencies.translate('app.renderCleaningReview.sample.deviation.estimated.limit.this.is.not.calibrated', {
      p1: formatMm(maximum),
      p2: formatMm(deviation?.['allowed_deviation_mm']),
    });
  };
  const array = (value: unknown): unknown[] => Array.isArray(value) ? value : [];
  const rawRemoved = mesh['removed_preview'] || data['removed_preview'];
  const rawUncertain = mesh['uncertain_preview'] || data['uncertain_preview'];
  const viewer = dependencies.viewer();
  viewer?.setUnknownRegions?.(array(data['unknown_regions']));
  viewer?.setProposalPreview?.(array(rawRemoved), () => dependencies.translate(
    'app.renderCleaningReview.orange.faces.proposed.for.removal.the.preview.exceeds',
  ));
  viewer?.setUncertaintyPreview?.(array(rawUncertain));
  viewer?.setFixtureComparison?.(afterPreview);
  (dependencies.element('clean-comparison') as HTMLElement).hidden = false;
  dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
    'app.renderCleaningReview.the.cut.preview.exceeds.the.deviation.limit.cad',
  ));
  dependencies.bindText(dependencies.element('clean-review'), () => [dependencies.cleaningGuidance(), deviationText()].filter(Boolean).join(' '));
  (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = true;
  (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  (dependencies.element('clean-adjust') as HTMLElement).hidden = !data['workflow_id'];
  (dependencies.element('clean-axis-controls') as HTMLElement).hidden = true;
  return true;
}

type Point3 = [number, number, number];

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function point3(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
}

function finiteCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

export function renderStatisticalOutlierReview(result: unknown, dependencies: StatisticalOutlierReviewDependencies): boolean {
  const data = record(result);
  if (data?.['kind'] !== 'STATISTICAL_OUTLIER_REMOVAL') return false;
  const removedPreview = Array.isArray(data['removed_preview']) ? data['removed_preview'] : [];
  const removed = removedPreview.flatMap((item): Point3[] => {
    const point = record(item)?.['point'];
    return point3(point) ? [point] : [];
  });
  const viewer = dependencies.viewer();
  viewer?.setProposalPreview?.(removed, () => dependencies.translate(
    'app.renderCleaningReview.orange.statistical.outliers.marked.for.review.only',
  ));

  const displayPoints = Array.isArray(data['display_points']) ? data['display_points'] : null;
  const reviewable = data['status'] === 'REVIEW_REQUIRED' && displayPoints !== null && displayPoints.length > 0;
  if (reviewable) {
    viewer?.setFixtureComparison?.({ display_points: displayPoints, new_boundary_preview: [] });
    viewer?.showFixtureComparison?.('after');
    (dependencies.element('clean-comparison') as HTMLElement).hidden = false;
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.after.sampled.preview.without.the.orange.points.the',
    ));
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
      'app.renderCleaningReview.before.original.scan.after.preview.without.statistical.outliers',
      {
        p1: finiteCount(data['removed_count']),
        p2: removed.length,
        p3: finiteCount(data['protected_point_count']),
      },
    ));
    const hasWorkflow = typeof data['workflow_id'] === 'string' && data['workflow_id'].length > 0
      && typeof data['proposal_sha256'] === 'string' && data['proposal_sha256'].length > 0;
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.i.confirm.the.orange.points.are.noise.not',
    ));
    dependencies.bindText(dependencies.element('clean-accept'), () => dependencies.translate(
      'app.renderCleaningReview.save.a.new.cleaned.scan',
    ));
    (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = !hasWorkflow;
    (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  } else {
    (dependencies.element('clean-comparison') as HTMLElement).hidden = true;
    const key = data['reason'] === 'NO_OUTLIERS_DETECTED'
      ? 'app.renderCleaningReview.no.outliers.found.the.original.scan.is.preserved'
      : 'app.renderCleaningReview.the.proposal.marked.too.many.points.tighten.the';
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(key));
    (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = true;
    (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  }
  (dependencies.element('clean-adjust') as HTMLElement).hidden = true;
  return true;
}
