import type { ReconstructionJobRecord } from './reconstruction-progress.mjs';

export interface ReconstructionStartState {
  project: { id: string } | null;
  workflowBusy: boolean;
  reconstructionJob: { status: string } | null;
  reconstructionJobId: string | null;
  reconstructionPrompt: (() => string) | null;
  smartReconstructionAvailable: boolean | null;
  cadReconstructionAvailable: boolean | null;
}

export interface ReconstructionStartDependencies {
  state: ReconstructionStartState;
  projectGeneration: () => number;
  candidateGeneration: () => number;
  activeJobStates: readonly string[];
  getServer: () => Promise<unknown>;
  createJob: (projectId: string, body: unknown) => Promise<unknown>;
  setWizardStep: (step: number) => void;
  renderProgress: (job: ReconstructionJobRecord) => void;
  poll: (jobId: string, projectId: string, isCurrent: () => boolean) => Promise<unknown | null>;
  showCandidateResult: (result: unknown, message: () => string) => Promise<void>;
  renderWorkflowState: () => void;
  localizedError: (message: () => string) => Error;
  translate: (key: string) => string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function readCapabilities(value: unknown): { smart: boolean; cad: boolean } {
  if (!isRecord(value) || !isRecord(value['capabilities'])) return { smart: false, cad: false };
  return {
    smart: value['capabilities']['smart_reconstruction'] === true,
    cad: value['capabilities']['cad_reconstruction'] === true,
  };
}

function readStartedJob(value: unknown): ReconstructionJobRecord & { id: string } {
  if (!isRecord(value) || typeof value['id'] !== 'string' || typeof value['status'] !== 'string') {
    throw new TypeError('Invalid reconstruction job response');
  }
  const job: ReconstructionJobRecord & { id: string } = { id: value['id'], status: value['status'] };
  if (typeof value['current_step'] === 'string') job.current_step = value['current_step'];
  if (typeof value['last_saved_stage'] === 'string') job.last_saved_stage = value['last_saved_stage'];
  if ('error' in value) job.error = value['error'];
  if ('progress' in value && value['progress'] === null) job.progress = null;
  else if (isRecord(value['progress'])) {
    job.progress = {
      ...(typeof value['progress']['stage'] === 'string' ? { stage: value['progress']['stage'] } : {}),
      ...('total_stages' in value['progress'] ? { total_stages: value['progress']['total_stages'] } : {}),
      ...('completed_stages' in value['progress'] ? { completed_stages: value['progress']['completed_stages'] } : {}),
    };
  } else if ('progress' in value && value['progress'] !== undefined) {
    throw new TypeError('Invalid reconstruction job progress');
  }
  return job;
}

export function createReconstructionJobStarter(deps: ReconstructionStartDependencies) {
  return async function start(body: unknown, message: () => string): Promise<unknown | null> {
    const projectId = deps.state.project?.id;
    if (!projectId) throw new TypeError('A project is required to start reconstruction');
    const projectGeneration = deps.projectGeneration();
    const candidateGeneration = deps.candidateGeneration();
    const sameProject = (): boolean => deps.state.project?.id === projectId
      && deps.projectGeneration() === projectGeneration;
    const isCurrent = (): boolean => sameProject() && deps.candidateGeneration() === candidateGeneration;
    const status = deps.state.reconstructionJob?.status;
    if (deps.state.workflowBusy || (status !== undefined && (
      deps.activeJobStates.includes(status) || status === 'PAUSED' || status === 'INTERRUPTED'
    ))) throw deps.localizedError(() => deps.translate('workflow.busy'));

    deps.state.workflowBusy = true;
    deps.setWizardStep(3);
    try {
      if (deps.state.smartReconstructionAvailable === null) {
        const capabilities = readCapabilities(await deps.getServer());
        if (!sameProject()) return null;
        deps.state.smartReconstructionAvailable = capabilities.smart;
        deps.state.cadReconstructionAvailable = capabilities.cad;
      }
      if (deps.state.smartReconstructionAvailable !== true && deps.state.cadReconstructionAvailable !== true) {
        throw deps.localizedError(() => deps.translate('workflow.noCapability'));
      }
      const job = readStartedJob(await deps.createJob(projectId, body));
      if (!sameProject()) return null;
      deps.state.reconstructionJobId = job.id;
      deps.state.reconstructionPrompt = message;
      deps.renderProgress(job);
      const result = await deps.poll(job.id, projectId, sameProject);
      if (result && isCurrent()) await deps.showCandidateResult(result, message);
      return result;
    } finally {
      if (sameProject()) {
        deps.state.workflowBusy = false;
        deps.renderWorkflowState();
      }
    }
  };
}
