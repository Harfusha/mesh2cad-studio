export interface CalibrationSensitiveProposal {
  asset_id?: string;
  kind: string;
}

export interface CleaningCalibrationInvalidationDependencies {
  state: { cleanWorkflow: CalibrationSensitiveProposal | null };
  invalidateCleaningReview(): void;
  clearCleaningExclusions(): void;
  showScaleChanged(): void;
}

const calibrationSensitiveKinds = new Set([
  'MIRROR_PLANE',
  'MIRROR_CROSS',
  'ROTATIONAL_AXIS',
  'MANUAL_FIXTURE_CUT',
  'MANUAL_FIXTURE_REGION',
]);

export function invalidateSymmetryForCalibration(
  dependencies: CleaningCalibrationInvalidationDependencies,
  assetId: string,
): void {
  const proposal = dependencies.state.cleanWorkflow;
  if (!proposal || proposal.asset_id !== assetId || !calibrationSensitiveKinds.has(proposal.kind)) return;
  dependencies.invalidateCleaningReview();
  dependencies.clearCleaningExclusions();
  dependencies.showScaleChanged();
}
