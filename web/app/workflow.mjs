// Readiness is derived from saved data, never from the last page the user visited.
export const STAGES = Object.freeze(['scan', 'clean', 'cad', 'inspect_export']);
export const ACTIVE_JOB_STATES = Object.freeze(['QUEUED', 'RUNNING', 'PAUSE_REQUESTED', 'CANCEL_REQUESTED']);

export function deriveWorkflow(state, { scaleSelected = false, estimatedScale = false } = {}) {
  const hasProject = Boolean(state.project?.id);
  const hasScan = hasProject && Boolean(state.asset?.asset_id);
  const derived = state.asset?.source_kind === 'DERIVED_CAD';
  const calibrated = hasScan && state.asset.calibrated === true;
  const hasCandidate = hasProject && Boolean(state.candidate?.candidate_id);
  const jobStatus = state.reconstructionJob?.status || '';
  const processing = ACTIVE_JOB_STATES.includes(jobStatus) || state.workflowBusy === true;
  const paused = ['PAUSED', 'INTERRUPTED'].includes(jobStatus);
  const failed = ['FAILED_TERMINAL', 'CANCELLED'].includes(jobStatus);
  const multiple = Array.isArray(state.pendingMultiscanAssetIds) && state.pendingMultiscanAssetIds.length > 1;
  const capability = state.cadReconstructionAvailable === true;
  const readinessReason = !hasProject ? 'workflow.needProject'
    : !hasScan ? 'workflow.needScan'
    : derived ? 'workflow.needOriginalScan'
    : estimatedScale ? 'workflow.needMeasuredScale'
    : !calibrated ? 'workflow.needScale'
    : !capability ? (state.cadReconstructionAvailable === null ? 'workflow.checkingCapability' : 'workflow.noCapability')
    : multiple ? 'workflow.needAlignment'
    : processing ? 'workflow.busy'
    : paused ? 'workflow.resumeFirst'
    : '';
  const stageReasons = [
    '',
    hasScan ? '' : 'workflow.needScan',
    calibrated || state.reconstructionJob ? '' : 'workflow.needScale',
    hasCandidate ? '' : 'workflow.needCandidate',
  ];
  const assessment = state.candidate?.result_assessment || state.candidate?.lineage?.result_assessment;
  return {
    hasProject, hasScan, hasCandidate, calibrated, processing, paused, failed,
    multiple, capability, jobStatus, readinessReason,
    canPrepare: hasScan && !derived && !processing && !paused && !estimatedScale && (calibrated || scaleSelected),
    canBuild: readinessReason === '',
    stageReasons,
    completed: [hasScan, calibrated && !multiple, hasCandidate && !processing, assessment?.user_confirmed === true],
    recommendedStage: hasCandidate && !processing && !paused ? 4 : processing || paused || calibrated ? 3 : hasScan ? 2 : 1,
  };
}

export function canVisitStage(workflow, stage) {
  return Number.isInteger(stage) && stage >= 1 && stage <= STAGES.length && !workflow.stageReasons[stage - 1];
}

export function nextAction(workflow, stage) {
  if (!workflow.hasProject) return { action: 'project', key: 'workflow.createProject', reason: 'workflow.needProject' };
  if (stage === 1) return workflow.hasScan
    ? { action: 'prepare', key: 'workflow.prepare', reason: 'workflow.prepareHelp' }
    : { action: 'import', key: 'workflow.addScans', reason: 'workflow.importHelp' };
  if (stage === 2) return {
    action: 'confirmScale', key: workflow.multiple ? 'workflow.prepareMultiple' : workflow.calibrated ? 'workflow.continueBuild' : 'workflow.confirmScale',
    reason: workflow.canPrepare ? 'workflow.prepareHelp' : workflow.readinessReason,
    disabled: !workflow.canPrepare,
  };
  if (stage === 3) {
    if (workflow.processing) return { action: 'wait', key: 'workflow.processing', reason: 'workflow.processingHelp', disabled: true };
    if (workflow.paused) return { action: 'resume', key: 'workflow.resume', reason: 'workflow.resumeHelp' };
    if (!workflow.capability) return { action: 'capability', key: 'workflow.checkAgain', reason: workflow.readinessReason };
    return { action: 'build', key: workflow.failed ? 'workflow.retry' : 'workflow.build', reason: workflow.readinessReason || 'workflow.buildHelp', disabled: !workflow.canBuild };
  }
  return { action: 'exports', key: 'workflow.reviewExports', reason: 'workflow.reviewHelp', disabled: !workflow.hasCandidate };
}
