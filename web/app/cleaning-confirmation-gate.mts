export interface CleaningReviewGate {
  kind: string;
  status: string;
  meshMaskSha256?: string | null;
}

export interface CleaningConfirmationWorkflow {
  workflowId: string | null | undefined;
  kind: string;
  proposalSha256: string | null | undefined;
  proposalRevision: number | undefined;
  meshMaskSha256?: string | null;
}

export interface CleaningConfirmationInput {
  projectId: string | undefined;
  expectedRevision: number;
  confirmed: boolean;
  axisDirty: boolean;
  facesConfirmed: boolean;
  workflow: CleaningConfirmationWorkflow | null | undefined;
}

type CleaningConfirmationError = 'review-again' | 'proposal-stale' | 'face-confirmation';

export interface CleaningConfirmationRequest {
  path: string;
  payload: Record<string, unknown>;
}

const meshKinds = new Set([
  'FIXTURE_REMOVAL', 'MIRROR_PLANE', 'MIRROR_CROSS', 'ROTATIONAL_AXIS', 'MANUAL_FIXTURE_CUT', 'MANUAL_FIXTURE_REGION',
]);

export function requiresCleaningMeshReview(kind: string): boolean {
  return meshKinds.has(kind);
}

export function canConfirmCleaning(
  workflow: CleaningReviewGate | null | undefined,
  confirmed: boolean,
  axisDirty: boolean,
  facesConfirmed: boolean,
): boolean {
  if (!workflow || !confirmed || workflow.status !== 'REVIEW_REQUIRED' || axisDirty) return false;
  const requiresMesh = requiresCleaningMeshReview(workflow.kind);
  const isOutlier = workflow.kind === 'STATISTICAL_OUTLIER_REMOVAL';
  return (requiresMesh || isOutlier) && (!requiresMesh || (facesConfirmed && Boolean(workflow.meshMaskSha256)));
}

export function buildCleaningConfirmationRequest(
  input: CleaningConfirmationInput,
  createError: (key: CleaningConfirmationError) => Error,
): CleaningConfirmationRequest {
  const workflow = input.workflow;
  if (!input.projectId || !workflow?.workflowId || !input.confirmed || input.axisDirty) throw createError('review-again');
  if (!workflow.proposalSha256 || workflow.proposalRevision !== input.expectedRevision) throw createError('proposal-stale');
  const payload: Record<string, unknown> = {
    expected_revision: input.expectedRevision,
    confirmed: true,
    proposal_sha256: workflow.proposalSha256,
  };
  if (requiresCleaningMeshReview(workflow.kind)) {
    if (!input.facesConfirmed || !workflow.meshMaskSha256) throw createError('face-confirmation');
    payload['mesh_mask_sha256'] = workflow.meshMaskSha256;
  }
  return {
    path: `/projects/${input.projectId}/scan-cleaning/${workflow.workflowId}/confirm`,
    payload,
  };
}
