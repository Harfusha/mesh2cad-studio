export interface PhotoPoseAnnotation {
  scan_correspondences?: readonly unknown[] | null;
  geometry_link?: { asset_id?: string | null } | null;
}

export interface PhotoPoseControlState {
  annotations: readonly PhotoPoseAnnotation[];
  cameraPoseProposal?: { status?: string | null; pose_review_sha256?: string | null } | null;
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

export function derivePhotoPoseControlState(
  state: PhotoPoseControlState,
  assetId: string,
  selectedRegistrationId: string,
  registrations: readonly PhotoPoseRegistration[],
): PhotoPoseControlModel {
  const counts = new Map<string, number>();
  for (const annotation of state.annotations) {
    const asset = annotation.geometry_link?.asset_id;
    const count = annotation.scan_correspondences?.length ?? 0;
    if (asset && count > 0) counts.set(asset, (counts.get(asset) ?? 0) + count);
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
  const ready = state.cameraPoseProposal?.status === 'READY_FOR_REVIEW';
  const approved = Boolean(state.confirmedPoseWorkflowId);

  return {
    registrationHidden: !needsRegistration,
    registrationValue,
    estimateHidden: !enough,
    estimateDisabled: !enough || !assetId || (needsRegistration
      ? !sourceIds.includes(assetId) || totalCount < 6
      : (counts.get(assetId) ?? 0) < 6) || !hasRegistration,
    confirmationHidden: !ready || approved,
    confirmationDisabled: !ready || approved || !state.cameraPoseProposal?.pose_review_sha256,
    projectionHidden: !ready || !approved,
    projectionDisabled: !ready || !approved || !assetId || state.annotations.length === 0,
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
