import type { ApiClient } from './api-client.mjs';

export interface PhotoPoseRestoreSnapshot {
  projectId: string | null;
  photoId: string | null;
  assetId: string;
  registrationWorkflowId: string | null;
}

export interface PhotoPoseRestorerDependencies {
  api: ApiClient;
  current: () => PhotoPoseRestoreSnapshot;
  isPhotoCurrent: (snapshot: PhotoPoseRestoreSnapshot) => boolean;
  isCurrent: (snapshot: PhotoPoseRestoreSnapshot) => boolean;
  hasAsset: (assetId: string) => boolean;
  hasRegistration: (workflowId: string) => boolean;
  applyApproval: (pose: unknown, workflowId: string, assetId: string, registrationWorkflowId: string | null) => void;
  renderResult: (pose: unknown) => void;
  setStatus: (message: string) => void;
  translate: (key: string) => string;
  updateControls: () => void;
}

type JsonRecord = Record<string, unknown>;

const FAILURE_KEY = 'app.restoreConfirmedPhotoPose.the.previous.confirmation.could.not.be.verified.create';
const SUCCESS_KEY = 'app.restoreConfirmedPhotoPose.a.confirmed.camera.estimate.is.saved.for.this';

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function safeRevision(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

function optionalId(value: unknown): string | null | undefined {
  if (value === undefined || value === null) return null;
  return typeof value === 'string' && value.length > 0 ? value : undefined;
}

function errorMessage(error: unknown): string | undefined {
  const message = record(error)?.['message'];
  return typeof message === 'string' && message.length > 0 ? message : undefined;
}

export function createPhotoPoseRestorer(deps: PhotoPoseRestorerDependencies): () => Promise<void> {
  return async () => {
    const snapshot = deps.current();
    if (!snapshot.projectId || !snapshot.photoId) return;
    const { projectId, photoId } = snapshot;

    try {
      const project = record(await deps.api(`/projects/${projectId}`));
      const revision = safeRevision(project?.['revision']);
      if (revision === undefined) throw new Error(deps.translate(FAILURE_KEY));

      const query = new URLSearchParams({ expected_revision: String(revision) });
      const approval = record(await deps.api(
        `/projects/${projectId}/reference-photos/${photoId}/camera-pose/confirmed?${query}`,
      ));
      if (!deps.isCurrent(snapshot)) return;
      if (safeRevision(approval?.['project_revision']) !== revision) {
        throw new Error(deps.translate(FAILURE_KEY));
      }
      if (approval?.['status'] === 'NOT_CONFIRMED') return;
      if (approval?.['status'] !== 'PHOTO_POSE_CONFIRMED') throw new Error(deps.translate(FAILURE_KEY));

      const workflowId = approval['workflow_id'];
      const pose = record(approval['pose']);
      const approvalAssetId = optionalId(approval['asset_id']);
      const poseAssetId = optionalId(pose?.['asset_id']);
      const registrationWorkflowId = optionalId(approval['registration_workflow_id']);
      if (typeof workflowId !== 'string' || !workflowId || !pose
        || pose['status'] !== 'READY_FOR_REVIEW' || approvalAssetId === undefined
        || poseAssetId === undefined || registrationWorkflowId === undefined
        || (approvalAssetId !== null && poseAssetId !== null && approvalAssetId !== poseAssetId)) {
        throw new Error(deps.translate(FAILURE_KEY));
      }

      const assetId = approvalAssetId ?? poseAssetId;
      if (!assetId || (snapshot.assetId && snapshot.assetId !== assetId)
        || (snapshot.registrationWorkflowId && snapshot.registrationWorkflowId !== registrationWorkflowId)
        || (!snapshot.assetId && !deps.hasAsset(assetId))
        || (!snapshot.registrationWorkflowId && registrationWorkflowId !== null
          && !deps.hasRegistration(registrationWorkflowId))) return;

      deps.applyApproval(pose, workflowId, assetId, registrationWorkflowId);
      deps.renderResult(pose);
      deps.setStatus(deps.translate(SUCCESS_KEY));
    } catch (error: unknown) {
      if (deps.isPhotoCurrent(snapshot)) {
        deps.setStatus(errorMessage(error) ?? deps.translate(FAILURE_KEY));
      }
    } finally {
      if (deps.isPhotoCurrent(snapshot)) deps.updateControls();
    }
  };
}
