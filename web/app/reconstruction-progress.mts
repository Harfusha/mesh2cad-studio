const RECONSTRUCTION_STAGE_LABEL_KEYS = {
  scan_loaded: 'app.module.checking.scan.and.scale',
  cpu_general_reconstruction: 'copy.reconstructing.the.surface.on.cpu',
  point_cloud_analyzed: 'app.module.analyzing.the.surface',
  primitives_segmented: 'app.module.finding.observed.shapes',
  design_intent_inferred: 'app.module.proposing.geometric.relationships',
  mesh_prepared: 'app.module.preparing.the.surface.mesh',
  solid_exported: 'app.module.building.the.cad.source',
  metrology_complete: 'ui.reconstruction-step-metrology_complete.checking.deviations',
} as const;

export const RECONSTRUCTION_STAGE_KEYS: readonly (keyof typeof RECONSTRUCTION_STAGE_LABEL_KEYS)[] = Object.keys(RECONSTRUCTION_STAGE_LABEL_KEYS) as (keyof typeof RECONSTRUCTION_STAGE_LABEL_KEYS)[];
export const RECONSTRUCTION_JOB_TITLES: ReadonlyMap<string, string> = new Map([
  ['QUEUED', 'workflow.queuedTitle'],
  ['FAILED_TERMINAL', 'workflow.failedTitle'],
  ['CANCELLED', 'workflow.cancelledTitle'],
  ['PAUSED', 'workflow.pausedTitle'],
  ['INTERRUPTED', 'workflow.interruptedTitle'],
]);

export interface ReconstructionJobRecord {
  id?: string | null;
  status: string;
  current_step?: string;
  last_saved_stage?: string;
  request_failure?: boolean;
  error?: unknown;
  progress?: {
    stage?: string;
    total_stages?: unknown;
    completed_stages?: unknown;
  } | null;
}

export interface ReconstructionProgressDependencies {
  state: {
    reconstructionJob?: ReconstructionJobRecord | null;
    reconstructionJobId?: string | null;
  };
  activeJobStates: readonly string[];
  reconstructionJobTitles: ReadonlyMap<string, string>;
  element: (id: string) => HTMLElement | null;
  translate: (key: string, values?: Record<string, string | number | null | undefined>) => string;
  bindText: (element: Element | null | undefined, render: () => string) => void;
  projectErrorMessage: (error: unknown) => string;
  commandPending: (jobId: string | null | undefined) => boolean;
  renderWorkflowState: () => void;
}

export function createReconstructionProgressController(deps: ReconstructionProgressDependencies) {
  function render(job: ReconstructionJobRecord): void {
    deps.state.reconstructionJob = job;
    const status = deps.element('wizard-reconstruction-status');
    const progress = deps.element('wizard-reconstruction-progress') as HTMLProgressElement | null;
    const skeleton = deps.element('wizard-reconstruction-skeleton');
    const stage = job.progress?.stage || job.current_step || '';
    const currentLabel = (): string => deps.translate(RECONSTRUCTION_STAGE_LABEL_KEYS[stage as keyof typeof RECONSTRUCTION_STAGE_LABEL_KEYS] ?? 'app.renderReconstructionProgress.preparing.the.job');
    const reportedTotal = Number(job.progress?.total_stages);
    const reportedCompleted = Number(job.progress?.completed_stages);
    const totalStages = Number.isFinite(reportedTotal) && reportedTotal > 0 ? Math.floor(reportedTotal) || 7 : 7;
    const completedStages = Number.isFinite(reportedCompleted) ? Math.max(0, Math.min(totalStages, Math.floor(reportedCompleted))) : 0;
    if (progress) {
      progress.max = totalStages;
      progress.value = completedStages;
    }
    const count = deps.element('wizard-reconstruction-progress-count');
    if (count) count.textContent = String(completedStages) + ' / ' + String(totalStages);

    let index = 0;
    for (const key of RECONSTRUCTION_STAGE_KEYS) {
      const item = deps.element(`reconstruction-step-${key}`);
      if (!item) continue;
      item.className = completedStages > index ? 'done' : key === stage && job.status === 'RUNNING' ? 'active' : key === stage && job.status === 'FAILED_TERMINAL' ? 'failed' : '';
      index += 1;
    }

    const failureStage = deps.element('wizard-reconstruction-failure-stage');
    if (failureStage) {
      const stageKey = RECONSTRUCTION_STAGE_LABEL_KEYS[stage as keyof typeof RECONSTRUCTION_STAGE_LABEL_KEYS];
      const lastKey = RECONSTRUCTION_STAGE_LABEL_KEYS[job.last_saved_stage as keyof typeof RECONSTRUCTION_STAGE_LABEL_KEYS];
      failureStage.hidden = job.status !== 'FAILED_TERMINAL' || (!stageKey && !lastKey);
      if (!failureStage.hidden) deps.bindText(failureStage, () => [
        stageKey ? deps.translate('workflow.failedStage', { stage: deps.translate(stageKey) }) : '',
        lastKey ? deps.translate('workflow.lastSavedStage', { stage: deps.translate(lastKey) }) : '',
      ].filter(Boolean).join(' · '));
    }
    if (status) {
      status.hidden = job.status === 'FAILED_TERMINAL' && job.request_failure === true;
      if (status.dataset) {
        if (job.status === 'FAILED_TERMINAL') status.dataset['kind'] = 'error';
        else delete status.dataset['kind'];
      }
      const last = (): string => deps.translate(RECONSTRUCTION_STAGE_LABEL_KEYS[job.last_saved_stage as keyof typeof RECONSTRUCTION_STAGE_LABEL_KEYS] ?? 'app.renderReconstructionProgress.no.stage');
      if (job.status === 'QUEUED') deps.bindText(status, () => deps.translate('workflow.processingHelp'));
      else if (job.status === 'RUNNING') deps.bindText(status, () => deps.translate('app.renderReconstructionProgress.saved', { p1: currentLabel(), p2: last() }));
      else if (job.status === 'PAUSE_REQUESTED') deps.bindText(status, () => deps.translate('app.renderReconstructionProgress.finishing.then.the.job.will.pause', { p1: currentLabel() }));
      else if (job.status === 'CANCEL_REQUESTED') deps.bindText(status, () => deps.translate('app.renderReconstructionProgress.finishing.then.the.job.will.stop', { p1: currentLabel() }));
      else if (job.status === 'PAUSED' || job.status === 'INTERRUPTED') deps.bindText(status, () => deps.translate('app.renderReconstructionProgress.the.job.is.interrupted.last.saved.stage', { p1: last() }));
      else if (job.status === 'FAILED_TERMINAL') deps.bindText(status, () => deps.projectErrorMessage({ data: { detail: job.error }, message: deps.translate('workflow.failure') }));
      else if (job.status === 'CANCELLED') deps.bindText(status, () => deps.translate('app.renderReconstructionProgress.the.job.was.cancelled'));
      else if (job.status === 'COMPLETED') deps.bindText(status, () => deps.translate('app.renderReconstructionProgress.reconstruction.complete.loading.the.candidate.for.review'));
    }

    const pause = deps.element('wizard-reconstruction-pause') as HTMLButtonElement | null;
    const cancel = deps.element('wizard-reconstruction-cancel') as HTMLButtonElement | null;
    const resume = deps.element('wizard-reconstruction-resume') as HTMLButtonElement | null;
    const commandPending = deps.commandPending(job.id || deps.state.reconstructionJobId);
    if (pause) {
      pause.hidden = job.status !== 'RUNNING';
      pause.disabled = commandPending || job.status !== 'RUNNING';
    }
    if (cancel) {
      cancel.hidden = !['QUEUED', 'RUNNING', 'PAUSE_REQUESTED', 'PAUSED', 'INTERRUPTED'].includes(job.status);
      cancel.disabled = commandPending || ['PAUSE_REQUESTED', 'CANCEL_REQUESTED'].includes(job.status);
    }
    if (resume) {
      resume.hidden = !['PAUSED', 'INTERRUPTED'].includes(job.status);
      resume.disabled = commandPending || !['PAUSED', 'INTERRUPTED'].includes(job.status);
    }
    if (skeleton) skeleton.hidden = !deps.activeJobStates.includes(job.status);
    const pauseHelp = deps.element('wizard-reconstruction-pause-help');
    if (pauseHelp) pauseHelp.hidden = !['RUNNING', 'PAUSE_REQUESTED'].includes(job.status);
    deps.renderWorkflowState();
  }

  function reset(): void {
    for (const key of RECONSTRUCTION_STAGE_KEYS) deps.element(`reconstruction-step-${key}`)?.classList.remove('active', 'done');
    const progress = deps.element('wizard-reconstruction-progress') as HTMLProgressElement | null;
    if (progress) { progress.value = 0; progress.max = 7; }
    const count = deps.element('wizard-reconstruction-progress-count');
    if (count) count.textContent = '0 / 7';
    for (const id of ['wizard-reconstruction-skeleton', 'wizard-reconstruction-pause-help']) {
      const element = deps.element(id);
      if (element) element.hidden = true;
    }
    for (const action of ['pause', 'resume', 'cancel']) {
      const button = deps.element(`wizard-reconstruction-${action}`) as HTMLButtonElement | null;
      if (button) { button.hidden = true; button.disabled = false; }
    }
    const status = deps.element('wizard-reconstruction-status');
    if (status) {
      status.hidden = false;
      delete status.dataset['kind'];
      deps.bindText(status, () => deps.translate('app.resetWizardProgress.preparing.the.server.request'));
    }
    const failureStage = deps.element('wizard-reconstruction-failure-stage');
    if (failureStage) failureStage.hidden = true;
  }

  return { render, reset };
}
