import type { ApiClient } from './api-client.mjs';
import type { ActiveMultiscanReview } from './multiscan-review-view.mjs';

export interface MultiscanAdjustmentDependencies {
  current(): ActiveMultiscanReview | null;
  projectId(): string | null;
  revision(): number;
  api: ApiClient;
  updateRevision(revision: number): void;
  adjustmentControls(): readonly HTMLFieldSetElement[];
  applyButton(): HTMLButtonElement;
  disableConfirmation(): void;
  refreshPendingReview(current: ActiveMultiscanReview, projectId: string): Promise<unknown>;
  renderReview(value: unknown): void;
  localizedError(render: () => string): Error;
  translate(key: string): string;
  report(render: () => string): void;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function hasRevision(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value);
}

export function createMultiscanAdjustmentAction(dependencies: MultiscanAdjustmentDependencies): () => Promise<void> {
  return async function apply(): Promise<void> {
    const current = dependencies.current();
    const projectId = dependencies.projectId();
    if (!current || !projectId) {
      throw dependencies.localizedError(() => dependencies.translate(
        'app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available',
      ));
    }
    if (dependencies.revision() !== current.revision) {
      throw dependencies.localizedError(() => dependencies.translate(
        'app.module.the.project.changed.reload.the.pending.proposal.before',
      ));
    }

    const button = dependencies.applyButton();
    button.disabled = true;
    let savedResult: Record<string, unknown> | null = null;
    let requiresReload = false;
    try {
      for (const fieldset of dependencies.adjustmentControls()) {
        const assetId = fieldset.dataset['assetId'];
        const read = (kind: 'rotation' | 'translation'): number[] => ['x', 'y', 'z'].map(axis => Number(
          fieldset.querySelector<HTMLInputElement>(`input[data-kind="${kind}"][data-axis="${axis}"]`)?.value || 0,
        ));
        const rotation = read('rotation');
        const translation = read('translation');
        const acceptCurrent = fieldset.querySelector<HTMLInputElement>('input[data-accept-current]')?.checked === true;
        const changed = [...rotation, ...translation].some(value => value !== 0);
        if (!changed && !acceptCurrent) continue;

        const result = record(await dependencies.api(`/projects/${projectId}/multiscan/${current.workflowId}/adjust`, 'POST', {
          expected_revision: current.revision,
          asset_id: assetId,
          rotation_delta_deg: rotation,
          translation_delta: translation,
        }));
        const nextRevision = result?.['revision'];
        if (result?.['status'] === 'REFUSED' || !hasRevision(nextRevision)) {
          const errorMessage = result?.['error'];
          throw dependencies.localizedError(() => typeof errorMessage === 'string' && errorMessage
            ? errorMessage
            : dependencies.translate('app.module.the.server.did.not.confirm.the.alignment.change'));
        }
        savedResult = result;
        dependencies.updateRevision(nextRevision);
        current.revision = nextRevision;
      }

      if (!savedResult) {
        throw dependencies.localizedError(() => dependencies.translate(
          'app.module.adjust.at.least.one.scan.position.or.explicitly',
        ));
      }
      dependencies.renderReview({
        ...current.proposal,
        ...savedResult,
        sources: current.sources,
        pairwise: current.proposal['pairwise'],
        workflow_id: current.workflowId,
      });
    } catch (error: unknown) {
      if (!savedResult) throw error;
      try {
        await dependencies.refreshPendingReview(current, projectId);
      } catch {
        requiresReload = true;
        const active = dependencies.current();
        if (active) active.revision = -1;
        dependencies.disableConfirmation();
        throw dependencies.localizedError(() => dependencies.translate(
          'app.module.some.edits.were.saved.but.the.preview.could',
        ));
      }
      dependencies.report(() => dependencies.translate(
        'app.module.some.edits.were.saved.and.the.preview.was',
      ));
    } finally {
      button.disabled = requiresReload;
    }
  };
}
