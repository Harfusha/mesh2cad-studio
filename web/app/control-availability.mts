export interface ControlAvailabilityInput {
  hasProject: boolean;
  hasAsset: boolean;
  derivedAsset: boolean;
  calibratedAsset: boolean;
  hasFrame: boolean;
  hasProposal: boolean;
  hasCandidate: boolean;
  candidateSelected: boolean;
  editableCandidate: boolean;
  openSurfaceCandidate: boolean;
  hasDesignProposal: boolean;
  designCollision: boolean;
  compilerBuildPending: boolean;
  scriptBuildPending: boolean;
  candidateHasScript: boolean;
  candidateHasMeshScript: boolean;
}

export interface ControlAvailability {
  disabled: Readonly<Record<string, boolean>>;
  scriptEditorReadOnly: boolean;
}

export function getControlAvailability(input: ControlAvailabilityInput): ControlAvailability {
  const {
    hasProject, hasAsset, derivedAsset, calibratedAsset, hasFrame, hasProposal,
    hasCandidate, candidateSelected, editableCandidate, openSurfaceCandidate,
    hasDesignProposal, designCollision, compilerBuildPending, scriptBuildPending,
    candidateHasScript, candidateHasMeshScript,
  } = input;
  return {
    disabled: {
      upload: !hasProject,
      'scan-view-load': !hasProject || !hasAsset,
      calibrate: !hasAsset || calibratedAsset,
      'calibrate-multi': !hasAsset || calibratedAsset,
      'load-calibration': !hasAsset || derivedAsset,
      'frame-register': !hasAsset || derivedAsset || !calibratedAsset || hasFrame,
      'frame-load': !hasAsset || derivedAsset || !calibratedAsset,
      analyze: !hasAsset || derivedAsset,
      'load-proposal': !hasAsset || derivedAsset,
      build: !hasProposal,
      'load-exports': !hasProject || !candidateSelected,
      'refresh-candidates': !hasProject,
      'load-candidate': !hasProject || !candidateSelected,
      'continue-candidate': !hasProject || !candidateSelected,
      rebuild: !editableCandidate,
      'da-propose': !hasAsset || derivedAsset || !calibratedAsset,
      'da-load-proposal': !hasAsset || derivedAsset,
      'da-build': !hasDesignProposal || designCollision,
      'da-load-exports': !hasProject,
      'cad-view-load': !hasProject || (!hasCandidate && !candidateSelected),
      'cad-dxf-export': !hasProject || (!hasCandidate && !candidateSelected) || openSurfaceCandidate,
      'metrology-cert-view': !hasProject || (!hasCandidate && !candidateSelected) || openSurfaceCandidate,
      'const-add': !hasProject,
      'const-list': !hasProject,
      'const-solve': !hasProject,
      'compiler-build': !hasProject || compilerBuildPending,
      'hub-compile-script': scriptBuildPending || !hasProject || !candidateHasScript || candidateHasMeshScript,
    },
    scriptEditorReadOnly: scriptBuildPending,
  };
}
