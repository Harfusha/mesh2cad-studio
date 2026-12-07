import type { ReconstructionJobRecord } from './reconstruction-progress.mjs';

export interface PolledReconstructionJob extends ReconstructionJobRecord {
  status: string;
  result?: unknown;
  error?: unknown;
}

export interface ReconstructionJobPollerDependencies {
  fetchJob: (projectId: string, jobId: string) => Promise<unknown>;
  currentProjectId: () => string | null | undefined;
  activeJobStates: readonly string[];
  renderProgress: (job: PolledReconstructionJob) => void;
  translate: (key: string, values?: Record<string, string | number | null | undefined>) => string;
  wait: (milliseconds: number) => Promise<void>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function parseReconstructionJob(value: unknown): PolledReconstructionJob {
  if (!isRecord(value) || typeof value['status'] !== 'string') {
    throw new TypeError('Invalid reconstruction job response');
  }
  const job: PolledReconstructionJob = { status: value['status'] };
  if (typeof value['id'] === 'string' || value['id'] === null) job.id = value['id'];
  if (typeof value['current_step'] === 'string') job.current_step = value['current_step'];
  if (typeof value['last_saved_stage'] === 'string') job.last_saved_stage = value['last_saved_stage'];
  if ('error' in value) job.error = value['error'];
  if ('result' in value) job.result = value['result'];
  const progress = value['progress'];
  if (progress === null) job.progress = null;
  else if (isRecord(progress)) {
    job.progress = {
      ...(typeof progress['stage'] === 'string' ? { stage: progress['stage'] } : {}),
      ...( 'total_stages' in progress ? { total_stages: progress['total_stages'] } : {}),
      ...( 'completed_stages' in progress ? { completed_stages: progress['completed_stages'] } : {}),
    };
  } else if (progress !== undefined) {
    throw new TypeError('Invalid reconstruction job progress');
  }
  return job;
}

export function createReconstructionJobPoller(deps: ReconstructionJobPollerDependencies) {
  let generation = 0;

  async function poll(
    jobId: string,
    projectId: string,
    isCurrent: () => boolean = () => deps.currentProjectId() === projectId,
  ): Promise<unknown | null> {
    const pollGeneration = ++generation;
    while (isCurrent() && pollGeneration === generation) {
      const response = await deps.fetchJob(projectId, jobId);
      if (!isCurrent() || pollGeneration !== generation) return null;
      const job = parseReconstructionJob(response);
      deps.renderProgress(job);
      if (job.status === 'COMPLETED') return job.result;
      if (job.status === 'PAUSED' || job.status === 'INTERRUPTED' || job.status === 'CANCELLED') return null;
      if (!deps.activeJobStates.includes(job.status)) {
        const errorRecord = isRecord(job.error) ? job.error : null;
        const code = errorRecord?.['code'];
        const error = new Error(String(code || deps.translate('app.pollReconstructionJob.reconstruction.ended', { p1: job.status })));
        throw Object.assign(error, { data: { detail: job.error || { code: job.status } } });
      }
      await deps.wait(500);
    }
    return null;
  }

  return { poll };
}
