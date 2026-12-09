export interface FourPartReviewDependencies {
  container: HTMLElement;
  createCard(): HTMLDivElement;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
}

type Point3 = [number, number, number];

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function parsePoint3(value: unknown): Point3 | null {
  if (!Array.isArray(value) || value.length !== 3 || !value.every(item => typeof item === 'number' && Number.isFinite(item))) {
    return null;
  }
  return [value[0] as number, value[1] as number, value[2] as number];
}

export interface AxisProposalResult {
  initial_axis?: unknown;
  gizmo_center?: unknown;
  axis?: unknown;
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
  axisState: { axisOrigin: Point3 | null; axisDirection: Point3 | null; crossNormals: [Point3, Point3] | null };
  applyCoordinateSpace(space: string): void;
  coordinateUnitLabel(space: string): string;
  formatVector(vector: unknown): string;
  updateAxisGizmoPreview(): void;
}

export interface CrossProposalResult {
  cross?: unknown;
  coordinate_space?: string | null;
  quadrant_counts?: readonly unknown[] | null;
  quadrant_similarity?: readonly unknown[] | null;
  consensus?: {
    group_count?: number | null;
    unknown_source_count?: number | null;
    partial_group_count?: number | null;
    partial_preview_points?: readonly unknown[] | null;
  } | null;
  mesh_review?: {
    status?: string | null;
    added_face_count?: number | null;
    added_preview?: readonly unknown[] | null;
  } | null;
}

export interface CrossProposalDependencies extends AxisProposalDependencies {
  createConsensus(): HTMLParagraphElement;
  appendText(element: Element, render: () => string): void;
  setProposalPreview(points: unknown, describe: () => string): void;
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
  if (!isRecord(initial)) return false;
  const origin = parsePoint3(initial['origin']);
  const direction = parsePoint3(initial['direction']);
  if (!origin || !direction) return false;

  deps.axisState.axisOrigin = origin;
  deps.axisState.axisDirection = direction;
  deps.axisState.crossNormals = null;
  const coordinateSpace = result.coordinate_space || 'SOURCE_UNITS';
  deps.applyCoordinateSpace(coordinateSpace);
  const unit = () => deps.coordinateUnitLabel(coordinateSpace);
  const proposedAxis = isRecord(result.axis) ? result.axis : null;
  deps.bindText(deps.element('clean-axis-center'), () =>
    `${result.gizmo === 'line' ? deps.translate('copy.axis.point') : deps.translate('app.renderAxisProposal.cross.center')}`
    + ` (${unit()}): ${deps.formatVector(initial['origin'])}. `
    + deps.translate('app.renderAxisProposal.adjusted.proposal', {
      p1: deps.formatVector(proposedAxis?.['origin'] || initial['origin']),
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

export function renderCrossProposal(deps: CrossProposalDependencies, result: CrossProposalResult): boolean {
  const cross = result.cross;
  if (!isRecord(cross)) return false;
  if (!Array.isArray(cross['normals']) || cross['normals'].length !== 2) return false;
  const origin = parsePoint3(cross['origin']);
  const axis = parsePoint3(cross['axis']);
  const normalU = parsePoint3(cross['normals'][0]);
  const normalV = parsePoint3(cross['normals'][1]);
  if (!origin || !axis || !normalU || !normalV) return false;

  deps.axisState.axisOrigin = origin;
  deps.axisState.axisDirection = axis;
  deps.axisState.crossNormals = [normalU, normalV];
  const coordinateSpace = result.coordinate_space || 'SOURCE_UNITS';
  deps.applyCoordinateSpace(coordinateSpace);
  const unit = deps.coordinateUnitLabel(coordinateSpace);
  deps.bindText(deps.element('clean-axis-center'), () => deps.translate(
    'app.renderCrossProposal.cross.center.perpendicular.directions.and', {
      p1: unit,
      p2: deps.formatVector(origin),
      p3: deps.formatVector(normalU),
      p4: deps.formatVector(normalV),
    }));
  ['tx', 'ty', 'tz', 'rx', 'ry', 'rz'].forEach((key) => {
    deps.input(`clean-axis-${key}`).value = '0';
  });
  renderFourPartReview(deps, result.quadrant_counts || [], result.quadrant_similarity || []);

  let consensus = deps.element('clean-consensus-review') as HTMLParagraphElement | null;
  if (!consensus) {
    consensus = deps.createConsensus();
    consensus.id = 'clean-consensus-review';
    deps.container.after(consensus);
  }
  const groups = result.consensus?.group_count ?? 0;
  const unknown = result.consensus?.unknown_source_count ?? 0;
  const partial = result.consensus?.partial_group_count ?? 0;
  deps.bindText(consensus, () => deps.translate(
    'app.renderCrossProposal.found.matching.groups.of.four.points.points.do', {
      p1: groups, p2: unknown, p3: partial,
    }));

  const mesh = result.mesh_review;
  const previewable = mesh?.status === 'PREVIEW_ONLY' || mesh?.status === 'REVIEW_REQUIRED';
  if (previewable) {
    deps.appendText(consensus, () => deps.translate(
      'app.renderCrossProposal.triangle.matching.suggests.possible.faces.this.is.an', {
        p1: mesh.added_face_count ?? 0,
      }));
  } else if (mesh?.status === 'UNAVAILABLE') {
    deps.appendText(consensus, () => deps.translate(
      'app.renderCrossProposal.faces.cannot.be.compared.reliably.from.this.scan'));
  }
  consensus.hidden = false;

  const faceEstimates = previewable && (mesh.added_face_count ?? 0) > 0;
  const estimates = faceEstimates ? mesh.added_preview || []
    : result.consensus?.partial_preview_points || [];
  const estimateCount = estimates.length;
  deps.setProposalPreview(estimates, () => faceEstimates
    ? deps.translate('app.renderCrossProposal.orange.estimated.centers.of.possible.faces.from.three', {
      p1: estimateCount,
    })
    : deps.translate('app.renderCrossProposal.orange.estimated.locations.of.points.from.three.parts', {
      p1: estimateCount,
    }));
  const crossView = deps.element('clean-axis-cross-view');
  if (crossView) crossView.hidden = false;
  const lineView = deps.element('clean-axis-line-view');
  if (lineView) lineView.hidden = true;
  deps.bindText(deps.element('clean-axis-heading'), () => deps.translate(
    'app.cleaningSymmetryChanged.adjust.cross.position.and.rotation'));
  deps.updateAxisGizmoPreview();
  return true;
}
