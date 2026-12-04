import type { ApiClient } from './api-client.mjs';

export interface PhotoPoseEstimateSnapshot {
  projectId: string | null;
  photoId: string | null;
  assetId: string;
  registrationWorkflowId: string | null;
  enabled: boolean;
}

export interface PhotoPoseEstimatorDependencies {
  api: ApiClient;
  current: () => PhotoPoseEstimateSnapshot;
  isCurrent: (snapshot: PhotoPoseEstimateSnapshot) => boolean;
  setButtonDisabled: (disabled: boolean) => void;
  applyResult: (result: unknown) => void;
  renderResult: (result: unknown) => void;
  setStatus: (message: string) => void;
  translate: (key: string) => string;
  updateControls: () => void;
}

type JsonRecord = Record<string, unknown>;

const FAILURE_KEY = 'app.renderPhotoCameraPoseResult.the.camera.position.could.not.be.estimated';

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function errorMessage(error: unknown): string | undefined {
  const message = record(error)?.['message'];
  return typeof message === 'string' && message.length > 0 ? message : undefined;
}

function projectRevision(project: unknown, failureMessage: string): number {
  const revision = record(project)?.['revision'];
  if (typeof revision !== 'number' || !Number.isSafeInteger(revision) || revision < 0) {
    throw new Error(failureMessage);
  }
  return revision;
}

export function createPhotoPoseEstimator(deps: PhotoPoseEstimatorDependencies): () => Promise<void> {
  return async () => {
    const snapshot = deps.current();
    if (!snapshot.projectId || !snapshot.photoId || !snapshot.assetId || !snapshot.enabled) return;
    const { projectId, photoId, assetId, registrationWorkflowId } = snapshot;
    const isCurrent = (): boolean => deps.isCurrent(snapshot);
    deps.setButtonDisabled(true);
    deps.setStatus(deps.translate('app.estimatePhotoCameraPose.estimating.camera.position.from.saved.points'));

    try {
      const project = await deps.api(`/projects/${projectId}`);
      const revision = projectRevision(project, deps.translate(FAILURE_KEY));
      const target = `/projects/${projectId}/reference-photos/${photoId}/camera-pose`;
      const body = {
        expected_revision: revision,
        ...(registrationWorkflowId
          ? { registration_workflow_id: registrationWorkflowId }
          : { asset_id: assetId }),
      };
      const result = await deps.api(target, 'POST', body);
      if (!isCurrent()) return;

      deps.applyResult(result);
      const status = record(result)?.['status'];
      deps.setStatus(deps.translate(status === 'READY_FOR_REVIEW'
        ? 'app.estimatePhotoCameraPose.the.estimate.is.ready.for.review'
        : 'app.estimatePhotoCameraPose.the.estimate.needs.further.review'));
      deps.renderResult(result);
    } catch (error: unknown) {
      if (!isCurrent()) return;
      const message = errorMessage(error) ?? deps.translate(FAILURE_KEY);
      deps.renderResult({ status: 'FAILED', question: message });
      deps.setStatus(message);
    } finally {
      if (isCurrent()) deps.updateControls();
    }
  };
}
