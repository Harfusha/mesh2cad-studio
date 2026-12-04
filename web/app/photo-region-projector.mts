import type { ApiClient } from './api-client.mjs';

export interface PhotoRegionProjectionSnapshot {
  projectId: string | null;
  photoId: string | null;
  assetId: string;
  registrationWorkflowId: string | null;
  confirmedPoseWorkflowId: string | null;
  proposal: unknown;
  enabled: boolean;
}

export interface PhotoRegionProjectorDependencies {
  api: ApiClient;
  current: () => PhotoRegionProjectionSnapshot;
  isPhotoCurrent: (snapshot: PhotoRegionProjectionSnapshot) => boolean;
  isCurrent: (snapshot: PhotoRegionProjectionSnapshot) => boolean;
  setButtonDisabled: (disabled: boolean) => void;
  renderResult: (result: unknown) => void;
  setStatus: (message: string) => void;
  translate: (key: string) => string;
  updateControls: () => void;
}

type JsonRecord = Record<string, unknown>;

const FAILURE_KEY = 'app.projectPhotoRegions.the.marked.regions.could.not.be.projected';

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function safeRevision(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

function errorMessage(error: unknown): string | undefined {
  const message = record(error)?.['message'];
  return typeof message === 'string' && message.length > 0 ? message : undefined;
}

export function createPhotoRegionProjector(deps: PhotoRegionProjectorDependencies): () => Promise<void> {
  return async () => {
    const snapshot = deps.current();
    const proposal = record(snapshot.proposal);
    const { projectId, photoId, assetId, registrationWorkflowId, confirmedPoseWorkflowId } = snapshot;
    if (!projectId || !photoId || !assetId || !confirmedPoseWorkflowId || !snapshot.enabled
      || proposal?.['status'] !== 'READY_FOR_REVIEW') return;

    const isCurrent = (): boolean => deps.isCurrent(snapshot);
    deps.setButtonDisabled(true);
    deps.setStatus(deps.translate('app.projectPhotoRegions.projecting.marked.regions.for.review'));

    try {
      const project = record(await deps.api(`/projects/${projectId}`));
      const revision = safeRevision(project?.['revision']);
      if (revision === undefined) throw new Error(deps.translate(FAILURE_KEY));

      const target = `/projects/${projectId}/reference-photos/${photoId}/region-projection`;
      const body = {
        expected_revision: revision,
        ...(registrationWorkflowId ? { registration_workflow_id: registrationWorkflowId } : { asset_id: assetId }),
        confirmed_pose_workflow_id: confirmedPoseWorkflowId,
      };
      const result = await deps.api(target, 'POST', body);
      if (!isCurrent()) return;

      deps.renderResult(result);
      const status = record(result)?.['status'];
      deps.setStatus(deps.translate(status === 'READY_FOR_REVIEW'
        ? 'app.projectPhotoRegions.projection.is.ready.for.review.geometry.is.unchanged'
        : 'app.projectPhotoRegions.projection.needs.further.review'));
    } catch (error: unknown) {
      if (!isCurrent()) return;
      const message = errorMessage(error) ?? deps.translate(FAILURE_KEY);
      deps.renderResult({ status: 'FAILED', question: message });
      deps.setStatus(deps.translate(FAILURE_KEY));
    } finally {
      if (deps.isPhotoCurrent(snapshot)) deps.updateControls();
    }
  };
}
