export interface PhotoPoseControlState {
  annotations: readonly unknown[];
  cameraPoseProposal?: unknown;
  confirmedPoseWorkflowId?: string | null;
}

export interface PhotoPoseRegistration {
  workflow_id: string;
  source_asset_ids: readonly string[];
}

export interface PhotoPoseControlModel {
  registrationHidden: boolean;
  registrationValue: string;
  estimateHidden: boolean;
  estimateDisabled: boolean;
  confirmationHidden: boolean;
  confirmationDisabled: boolean;
  projectionHidden: boolean;
  projectionDisabled: boolean;
}

export interface PhotoPoseControlElements {
  assetSelect: Pick<HTMLSelectElement, 'value'> | null;
  registration: (Pick<HTMLSelectElement, 'value'> & { _registrations?: readonly PhotoPoseRegistration[] }) | null;
  registrationLabel: Pick<HTMLElement, 'hidden'> | null;
  estimateButton: Pick<HTMLButtonElement, 'hidden' | 'disabled'> | null;
  confirmButton: Pick<HTMLButtonElement, 'hidden' | 'disabled'> | null;
  projectionButton: Pick<HTMLButtonElement, 'hidden' | 'disabled'> | null;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function derivePhotoPoseControlState(
  state: PhotoPoseControlState,
  assetId: string,
  selectedRegistrationId: string,
  registrations: readonly PhotoPoseRegistration[],
): PhotoPoseControlModel {
  const counts = new Map<string, number>();
  for (const value of state.annotations) {
    const annotation = asRecord(value);
    const geometryLink = asRecord(annotation?.['geometry_link']);
    const asset = geometryLink?.['asset_id'];
    const correspondences = annotation?.['scan_correspondences'];
    if (typeof asset === 'string' && asset.length > 0 && Array.isArray(correspondences) && correspondences.length > 0) {
      counts.set(asset, (counts.get(asset) ?? 0) + correspondences.length);
    }
  }

  const totalCount = [...counts.values()].reduce((sum, count) => sum + count, 0);
  const enough = totalCount >= 6;
  const sourceIds = [...counts.keys()];
  const needsRegistration = sourceIds.length > 1;
  const covering = registrations.filter(registration =>
    sourceIds.every(id => registration.source_asset_ids.includes(id)));
  const registrationValue = covering.some(item => item.workflow_id === selectedRegistrationId)
    ? selectedRegistrationId
    : '';
  const hasRegistration = !needsRegistration || covering.some(item => item.workflow_id === registrationValue);
  const proposal = asRecord(state.cameraPoseProposal);
  const ready = proposal?.['status'] === 'READY_FOR_REVIEW';
  const approved = Boolean(state.confirmedPoseWorkflowId);
  const poseReviewSha256 = proposal?.['pose_review_sha256'];

  return {
    registrationHidden: !needsRegistration,
    registrationValue,
    estimateHidden: !enough,
    estimateDisabled: !enough || !assetId || (needsRegistration
      ? !sourceIds.includes(assetId) || totalCount < 6
      : (counts.get(assetId) ?? 0) < 6) || !hasRegistration,
    confirmationHidden: !ready || approved,
    confirmationDisabled: !ready || approved || typeof poseReviewSha256 !== 'string' || poseReviewSha256.length === 0,
    projectionHidden: !ready || !approved,
    projectionDisabled: !ready || !approved || !assetId || sourceIds.length === 0,
  };
}

export function updatePhotoPoseControls(state: PhotoPoseControlState, elements: PhotoPoseControlElements): void {
  const { estimateButton, assetSelect, registration, registrationLabel, confirmButton, projectionButton } = elements;
  if (!estimateButton) return;
  const model = derivePhotoPoseControlState(state, assetSelect?.value || '', registration?.value || '', registration?._registrations || []);
  if (registrationLabel) registrationLabel.hidden = model.registrationHidden;
  if (registration) registration.value = model.registrationValue;
  estimateButton.hidden = model.estimateHidden;
  estimateButton.disabled = model.estimateDisabled;
  if (confirmButton) {
    confirmButton.hidden = model.confirmationHidden;
    confirmButton.disabled = model.confirmationDisabled;
  }
  if (projectionButton) {
    projectionButton.hidden = model.projectionHidden;
    projectionButton.disabled = model.projectionDisabled;
  }
}
