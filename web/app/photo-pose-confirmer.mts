import type { ApiClient } from './api-client.mjs';

export interface PhotoPoseConfirmationSnapshot {
  projectId: string | null;
  photoId: string | null;
  assetId: string;
  registrationWorkflowId: string | null;
  proposal: unknown;
  enabled: boolean;
}

export interface PhotoPoseConfirmerDependencies {
  api: ApiClient;
  current: () => PhotoPoseConfirmationSnapshot;
  isPhotoCurrent: (snapshot: PhotoPoseConfirmationSnapshot) => boolean;
  isCurrent: (snapshot: PhotoPoseConfirmationSnapshot) => boolean;
  setButtonDisabled: (disabled: boolean) => void;
  applyConfirmation: (workflowId: string, revision: number) => void;
  setStatus: (message: string) => void;
  translate: (key: string) => string;
  updateControls: () => void;
}

type JsonRecord = Record<string, unknown>;

const CHANGED_KEY = 'app.confirmPhotoCameraPose.the.project.changed.estimate.the.camera.position.again';
const FAILURE_KEY = 'app.confirmPhotoCameraPose.camera.position.could.not.be.confirmed';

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

export function createPhotoPoseConfirmer(deps: PhotoPoseConfirmerDependencies): () => Promise<void> {
  return async () => {
    const snapshot = deps.current();
    const proposal = record(snapshot.proposal);
    const digest = proposal?.['pose_review_sha256'];
    const proposalRevision = safeRevision(proposal?.['project_revision']);
    if (!snapshot.projectId || !snapshot.photoId || !snapshot.assetId || !snapshot.enabled
      || proposal?.['status'] !== 'READY_FOR_REVIEW' || typeof digest !== 'string' || !digest
      || proposalRevision === undefined) return;

    const { projectId, photoId, assetId, registrationWorkflowId } = snapshot;
    deps.setButtonDisabled(true);
    deps.setStatus(deps.translate('app.confirmPhotoCameraPose.confirming.the.exact.camera.proposal.shown'));

    try {
      const project = await deps.api(`/projects/${projectId}`);
      const revision = safeRevision(record(project)?.['revision']);
      if (revision === undefined || revision !== proposalRevision) throw new Error(deps.translate(CHANGED_KEY));

      const target = `/projects/${projectId}/reference-photos/${photoId}/camera-pose/confirm`;
      const body = {
        expected_revision: revision,
        pose_review_sha256: digest,
        user_confirmed: true,
        ...(registrationWorkflowId
          ? { registration_workflow_id: registrationWorkflowId }
          : { asset_id: assetId }),
      };
      const confirmation = record(await deps.api(target, 'POST', body));
      const workflowId = confirmation?.['workflow_id'];
      const confirmedRevision = safeRevision(confirmation?.['revision']);
      if (typeof workflowId !== 'string' || !workflowId || confirmedRevision === undefined) {
        throw new Error(deps.translate(FAILURE_KEY));
      }
      if (!deps.isCurrent(snapshot)) return;

      deps.applyConfirmation(workflowId, confirmedRevision);
      deps.setStatus(deps.translate('app.confirmPhotoCameraPose.camera.position.confirmed.for.the.current.revision.you'));
    } catch (error: unknown) {
      if (deps.isPhotoCurrent(snapshot)) {
        deps.setStatus(errorMessage(error) ?? deps.translate(FAILURE_KEY));
      }
    } finally {
      if (deps.isPhotoCurrent(snapshot)) deps.updateControls();
    }
  };
}
