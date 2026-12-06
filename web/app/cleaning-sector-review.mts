export interface FourPartReviewDependencies {
  container: HTMLElement;
  createCard(): HTMLDivElement;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
}

interface AxisValue {
  origin: unknown;
  direction: unknown;
}

export interface AxisProposalResult {
  initial_axis?: AxisValue | null;
  gizmo_center?: AxisValue | null;
  axis?: AxisValue | null;
  coordinate_space?: string | null;
  gizmo?: string | null;
  suggested_adjustment?: {
    translation?: readonly unknown[] | null;
    rotation_degrees?: readonly unknown[] | null;
  } | null;
  sector_point_counts?: readonly unknown[] | null;
  sector_profile_similarity?: readonly unknown[] | null;
}

export interface AxisProposalDependencies extends FourPartReviewDependencies {
  element(id: string): HTMLElement | null;
  input(id: string): HTMLInputElement;
  axisState: { axisOrigin: unknown; axisDirection: unknown; crossNormals: unknown };
  applyCoordinateSpace(space: string): () => string;
  formatVector(vector: unknown): string;
  updateAxisGizmoPreview(): void;
}

const partLabels = [
  'app.renderFourPartReview.part.1',
  'app.renderFourPartReview.part.2',
  'app.renderFourPartReview.part.3',
  'app.renderFourPartReview.part.4',
] as const;

export function renderFourPartReview(
  deps: FourPartReviewDependencies,
  counts: readonly unknown[],
  similarities: readonly unknown[],
): void {
  deps.container.replaceChildren();
  partLabels.forEach((label, index) => {
    const card = deps.createCard();
    card.className = 'wizard-card';
    const similarity = similarities[index];
    const score = similarity == null ? null : Math.round(Number(similarity) * 100);
    const count = counts[index];
    deps.bindText(card, () => `${deps.translate(label)}: ${score == null
      ? deps.translate('copy.no.evidence')
      : `${score}${deps.translate('copy.similarity')}`}${count == null
      ? '' : deps.translate('app.renderFourPartReview.points', { p1: String(count) })}`);
    deps.container.appendChild(card);
  });
}

export function renderAxisProposal(deps: AxisProposalDependencies, result: AxisProposalResult): boolean {
  const initial = result.initial_axis || result.gizmo_center || result.axis;
  if (!initial) return false;

  deps.axisState.axisOrigin = initial.origin;
  deps.axisState.axisDirection = initial.direction;
  deps.axisState.crossNormals = null;
  const coordinateSpace = result.coordinate_space || 'SOURCE_UNITS';
  const unit = deps.applyCoordinateSpace(coordinateSpace);
  deps.bindText(deps.element('clean-axis-center'), () =>
    `${result.gizmo === 'line' ? deps.translate('copy.axis.point') : deps.translate('app.renderAxisProposal.cross.center')}`
    + ` (${unit()}): ${deps.formatVector(initial.origin)}. `
    + deps.translate('app.renderAxisProposal.adjusted.proposal', {
      p1: deps.formatVector(result.axis?.origin || initial.origin),
    }));

  const adjustment = result.suggested_adjustment || {};
  const translation = adjustment.translation || [0, 0, 0];
  const rotation = adjustment.rotation_degrees || [0, 0, 0];
  ['tx', 'ty', 'tz'].forEach((key, index) => {
    deps.input(`clean-axis-${key}`).value = Number(translation[index] || 0).toFixed(4);
  });
  ['rx', 'ry', 'rz'].forEach((key, index) => {
    deps.input(`clean-axis-${key}`).value = Number(rotation[index] || 0).toFixed(3);
  });
  deps.updateAxisGizmoPreview();
  renderFourPartReview(deps, result.sector_point_counts || [], result.sector_profile_similarity || []);
  return true;
}
