export interface ManualRegionReviewDependencies {
  state: {
    cleanWorkflow: { kind: string; status: string; mesh_review: Record<string, unknown> | null } | null;
  };
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string): string;
  viewer(): { cancelPointSelection?(): void; clearProposalPreview?(): void } | null | undefined;
  incrementGeneration(): void;
  invalidateCleaningReview(options?: { keepPicker?: boolean }): void;
}

export function invalidateManualRegionReview(dependencies: ManualRegionReviewDependencies, options: { keepPicker?: boolean } = {}): void {
  const { keepPicker = false } = options;
  dependencies.incrementGeneration();
  const viewer = dependencies.viewer();
  if (!keepPicker) viewer?.cancelPointSelection?.();
  const workflow = dependencies.state.cleanWorkflow;
  if (workflow && workflow.kind !== 'MANUAL_FIXTURE_REGION') {
    dependencies.invalidateCleaningReview({ keepPicker });
    return;
  }
  if (workflow?.kind !== 'MANUAL_FIXTURE_REGION') return;
  workflow.mesh_review = null;
  workflow.status = 'NEEDS_REVIEW';
  (dependencies.element('clean-confirm') as HTMLInputElement).checked = false;
  (dependencies.element('clean-confirm-faces') as HTMLInputElement).checked = false;
  (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = true;
  (dependencies.element('clean-comparison') as HTMLElement).hidden = true;
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
    'app.invalidateManualRegionReview.selection.changed.preview.the.proposal.again.and.review',
  ));
  viewer?.clearProposalPreview?.();
}
