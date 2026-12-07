import type { ApiClient } from './api-client.mjs';

interface Review {
  workflowId: string;
  revision: number;
}

type CandidateReadiness = 'NOT_CONFIRMED' | 'SCALE_REQUIRED' | 'SURFACE_MESH_REQUIRED' | 'READY';

interface Dependencies {
  current(): Review | null;
  projectId(): string | null;
  projectSelectionGeneration(): number;
  revision(): number;
  api: ApiClient;
  updateRevision(revision: number): void;
  renderAssets(assets: readonly unknown[]): void;
  selectAsset(asset: Record<string, unknown>): void;
  setPreview(preview: unknown): void;
  setReviewVisible(visible: boolean): void;
  setCurrent(review: null): void;
  clearViewer(): void;
  setWizardStep(step: number): void;
  readiness(result: unknown): CandidateReadiness;
  resolveAsset(result: unknown, assets: unknown): unknown;
  localizedError(message: () => string): Error;
  translate(key: string): string;
  report(render: () => string): void;
  run(action: () => Promise<void>, shouldReport?: () => boolean): Promise<void>;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function responseRevision(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function createMultiscanReviewActions(deps: Dependencies) {
  function selectionGuard(review: Review | null, projectId: string | null, generation: number): () => boolean {
    return () => deps.projectId() === projectId
      && deps.projectSelectionGeneration() === generation
      && deps.current() === review;
  }

  function confirm(): Promise<void> {
    const review = deps.current();
    const projectId = deps.projectId();
    const isCurrent = selectionGuard(review, projectId, deps.projectSelectionGeneration());
    return deps.run(async () => {
      if (!review || !projectId) {
        throw deps.localizedError(() => deps.translate('app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available'));
      }
      if (deps.revision() !== review.revision) {
        throw deps.localizedError(() => deps.translate('app.module.the.project.changed.after.review.reload.the.proposal'));
      }
      const result = await deps.api(`/projects/${projectId}/multiscan/${review.workflowId}/confirm`, 'POST', {
        expected_revision: review.revision,
        confirmed: true,
      });
      if (!isCurrent()) return;
      const readiness = deps.readiness(result);
      if (readiness === 'NOT_CONFIRMED') {
        throw deps.localizedError(() => deps.translate('app.module.the.server.did.not.confirm.an.immutable.merged'));
      }
      const revision = responseRevision(record(result)?.['revision']);
      if (revision === null) throw deps.localizedError(() => deps.translate('copy.file.error'));
      deps.updateRevision(revision);

      const assets = await deps.api(`/projects/${projectId}/assets`);
      if (!isCurrent()) return;
      if (!Array.isArray(assets)) throw deps.localizedError(() => deps.translate('copy.file.error'));
      const asset = record(deps.resolveAsset(result, assets));
      if (!asset || typeof asset['asset_id'] !== 'string' || asset['asset_id'].length === 0) {
        throw deps.localizedError(() => deps.translate('copy.file.error'));
      }
      const preview = await deps.api(`/projects/${projectId}/assets/${asset['asset_id']}/preview?max_points=5000`);
      if (!isCurrent()) return;

      deps.renderAssets(assets.some(item => record(item)?.['asset_id'] === asset['asset_id']) ? assets : [...assets, asset]);
      deps.selectAsset(asset);
      deps.setPreview(preview);
      deps.setReviewVisible(false);
      deps.setCurrent(null);
      deps.setWizardStep(2);
      if (readiness === 'READY') {
        deps.setWizardStep(3);
        deps.report(() => deps.translate('workflow.alignmentSaved'));
      } else if (readiness === 'SCALE_REQUIRED') {
        deps.report(() => deps.translate('app.module.alignment.confirmed.confirm.scale.before.creating.cad.original'));
      } else {
        deps.report(() => deps.translate('app.module.alignment.confirmed.for.an.automatic.proposal.upload.all'));
      }
    }, isCurrent);
  }

  function cancel(): Promise<void> {
    const review = deps.current();
    const projectId = deps.projectId();
    const isCurrent = selectionGuard(review, projectId, deps.projectSelectionGeneration());
    return deps.run(async () => {
      if (!review || !projectId) {
        throw deps.localizedError(() => deps.translate('app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available'));
      }
      if (deps.revision() !== review.revision) {
        throw deps.localizedError(() => deps.translate('app.module.the.project.changed.after.review.reload.the.proposal.d069b5'));
      }
      const result = await deps.api(`/projects/${projectId}/multiscan/${review.workflowId}/confirm`, 'POST', {
        expected_revision: review.revision,
        confirmed: false,
      });
      if (!isCurrent()) return;
      const document = record(result);
      const revision = responseRevision(document?.['revision']);
      if (document?.['status'] !== 'CANCELLED' || revision === null) {
        throw deps.localizedError(() => deps.translate('app.module.the.server.did.not.confirm.cancellation.of.the'));
      }
      deps.updateRevision(revision);
      deps.setReviewVisible(false);
      deps.setCurrent(null);
      deps.clearViewer();
      deps.report(() => deps.translate('app.module.alignment.proposal.cancelled.original.scans.remain.in.the'));
    }, isCurrent);
  }

  return { confirm, cancel };
}
