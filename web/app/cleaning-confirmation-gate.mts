export interface CleaningReviewGate {
  kind: string;
  status: string;
  meshMaskSha256?: string | null;
}

const meshKinds = new Set([
  'FIXTURE_REMOVAL', 'MIRROR_PLANE', 'MIRROR_CROSS', 'ROTATIONAL_AXIS', 'MANUAL_FIXTURE_CUT', 'MANUAL_FIXTURE_REGION',
]);

export function canConfirmCleaning(
  workflow: CleaningReviewGate | null | undefined,
  confirmed: boolean,
  axisDirty: boolean,
  facesConfirmed: boolean,
): boolean {
  if (!workflow || !confirmed || workflow.status !== 'REVIEW_REQUIRED' || axisDirty) return false;
  const requiresMesh = meshKinds.has(workflow.kind);
  const isOutlier = workflow.kind === 'STATISTICAL_OUTLIER_REMOVAL';
  return (requiresMesh || isOutlier) && (!requiresMesh || (facesConfirmed && Boolean(workflow.meshMaskSha256)));
}
