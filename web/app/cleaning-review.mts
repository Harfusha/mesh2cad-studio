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
