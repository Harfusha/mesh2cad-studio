// Readiness is derived from saved data, never from the last page the user visited.
export const STAGES = Object.freeze(['scan', 'clean', 'cad', 'inspect_export'] as const);
export const ACTIVE_JOB_STATES = Object.freeze(['QUEUED', 'RUNNING', 'PAUSE_REQUESTED', 'CANCEL_REQUESTED'] as const);

export interface WorkflowState {
  project?: { id?: unknown } | null;
  asset?: { asset_id?: unknown; source_kind?: unknown; calibrated?: unknown } | null;
  candidate?: {
    candidate_id?: unknown;
    result_assessment?: { user_confirmed?: unknown } | null;
    lineage?: Record<string, unknown> | null;
  } | null;
  reconstructionJob?: { status?: string } | null;
  workflowBusy?: unknown;
  pendingMultiscanAssetIds?: unknown;
  cadReconstructionAvailable?: boolean | null;
}

interface WorkflowOptions {
  scaleSelected?: boolean;
  estimatedScale?: boolean;
}

export interface WorkflowScaleForm {
  value: string | undefined;
  reference: string | undefined;
  unitPresetSelected: boolean;
  customScaleVisible: boolean;
}

export function isEstimatedScaleReference(reference: string): boolean {
  const normalized = reference.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  return /approx|estimate|odhad|pribliz|\bcca\b/.test(normalized);
}

export interface WorkflowReadiness {
  hasProject: boolean;
  hasScan: boolean;
  hasCandidate: boolean;
  calibrated: boolean;
  processing: boolean;
  paused: boolean;
  failed: boolean;
  multiple: boolean;
  capability: boolean;
  jobStatus: string;
  readinessReason: string;
  canPrepare: boolean;
  canBuild: boolean;
  stageReasons: string[];
  completed: boolean[];
  recommendedStage: number;
}

export type WorkflowAction = {
  action: 'project' | 'prepare' | 'import' | 'confirmScale' | 'wait' | 'resume' | 'capability' | 'build' | 'exports';
  key: string;
  reason: string;
  disabled?: boolean;
};

export function deriveWorkflow(state: WorkflowState, { scaleSelected = false, estimatedScale = false }: WorkflowOptions = {}): WorkflowReadiness {
  const hasProject = Boolean(state.project?.id);
  const hasScan = hasProject && Boolean(state.asset?.asset_id);
  const derived = state.asset?.source_kind === 'DERIVED_CAD';
  const calibrated = hasScan && state.asset?.calibrated === true;
  const hasCandidate = hasProject && Boolean(state.candidate?.candidate_id);
  const jobStatus = state.reconstructionJob?.status || '';
  const processing = ACTIVE_JOB_STATES.includes(jobStatus as typeof ACTIVE_JOB_STATES[number]) || state.workflowBusy === true;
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
  const assessment = state.candidate?.result_assessment || state.candidate?.lineage?.['result_assessment'];
  const userConfirmed = typeof assessment === 'object' && assessment !== null && !Array.isArray(assessment)
    && 'user_confirmed' in assessment && assessment['user_confirmed'] === true;
  return {
    hasProject, hasScan, hasCandidate, calibrated, processing, paused, failed,
    multiple, capability, jobStatus, readinessReason,
    canPrepare: hasScan && !derived && !processing && !paused && !estimatedScale && (calibrated || scaleSelected),
    canBuild: readinessReason === '',
    stageReasons,
    completed: [hasScan, calibrated && !multiple, hasCandidate && !processing, userConfirmed],
    recommendedStage: hasCandidate && !processing && !paused ? 4 : processing || paused || calibrated ? 3 : hasScan ? 2 : 1,
  };
}

export function deriveWorkflowForScale(
  state: WorkflowState,
  form: WorkflowScaleForm,
  isEstimated: (reference: string) => boolean,
): WorkflowReadiness {
  const scale = Number(form.value);
  const reference = form.reference?.trim() || '';
  const hasReference = Boolean(reference);
  return deriveWorkflow(state, {
    scaleSelected: Number.isFinite(scale) && scale > 0 && hasReference &&
      (form.unitPresetSelected || (form.customScaleVisible && hasReference)),
    estimatedScale: !state.asset?.calibrated && isEstimated(reference),
  });
}

export function canVisitStage(workflow: WorkflowReadiness, stage: number): boolean {
  return Number.isInteger(stage) && stage >= 1 && stage <= STAGES.length && !workflow.stageReasons[stage - 1];
}

export function nextAction(workflow: WorkflowReadiness, stage: number): WorkflowAction {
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
