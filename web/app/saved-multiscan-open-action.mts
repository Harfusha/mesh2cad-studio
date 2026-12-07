export interface SavedMultiscanOpenDependencies {
  workflowId(): string;
  projectId(): string | undefined;
  generation(): number;
  nextGeneration(): number;
  request(path: string): Promise<unknown>;
  setButtonDisabled(disabled: boolean): void;
  updateRevision(revision: number): void;
  renderReview(review: Record<string, unknown>): void;
  setWizardStep(step: number): void;
  setSavedStatus(render: () => string): void;
  missingSelectionError(): Error;
  notAwaitingReviewError(): Error;
  changedDuringRestoreError(): Error;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function safeRevision(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function createSavedMultiscanOpenAction(deps: SavedMultiscanOpenDependencies): () => Promise<void> {
  return async () => {
    const workflowId = deps.workflowId();
    const projectId = deps.projectId();
    if (!projectId || !workflowId) throw deps.missingSelectionError();

    const generation = deps.nextGeneration();
    const isCurrent = (): boolean => generation === deps.generation() && projectId === deps.projectId();
    deps.setButtonDisabled(true);
    try {
      const status = record(await deps.request(`/projects/${projectId}/multiscan/${workflowId}`));
      const revision = safeRevision(status?.['revision']);
      if (status?.['status'] !== 'REVIEW_REQUIRED' || revision === null) throw deps.notAwaitingReviewError();
      if (!isCurrent()) return;

      const preview = record(await deps.request(`/projects/${projectId}/multiscan/${workflowId}/preview`));
      if (preview?.['status'] !== 'REVIEW_REQUIRED' || safeRevision(preview['revision']) !== revision) {
        throw deps.changedDuringRestoreError();
      }
      if (!isCurrent()) return;

      deps.updateRevision(revision);
      deps.renderReview({ ...status, ...preview, workflow_id: workflowId });
      deps.setWizardStep(1);
      deps.setSavedStatus(() => 'app.module.the.restored.alignment.proposal.is.waiting.for.your');
    } catch (error) {
      deps.setButtonDisabled(false);
      throw error;
    }
  };
}
