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

export interface CleaningReviewInvalidationDependencies {
  state: { cleanWorkflow: { kind: string; status: string; mesh_review: Record<string, unknown> | null } | null };
  cleanState: { axisOrigin: unknown | null; axisDirection: unknown | null; crossNormals: unknown | null };
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string): string;
  configureSymmetryMapControls(kind: null): void;
  viewer(): { cancelPointSelection?(): void; clearProposalPreview?(): void; clearAxisGizmo?(): void } | null | undefined;
  incrementGeneration(): void;
}

export function invalidateCleaningReview(dependencies: CleaningReviewInvalidationDependencies, options: { keepPicker?: boolean } = {}): void {
  dependencies.configureSymmetryMapControls(null);
  dependencies.incrementGeneration();
  const viewer = dependencies.viewer();
  if (!options.keepPicker) viewer?.cancelPointSelection?.();
  if (!dependencies.state.cleanWorkflow) return;
  dependencies.state.cleanWorkflow = null;
  (dependencies.element('clean-confirm') as HTMLInputElement).checked = false;
  (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = true;
  const maskControls = dependencies.element('clean-mask-controls') as HTMLElement;
  maskControls.hidden = true;
  maskControls.replaceChildren();
  (dependencies.element('clean-comparison') as HTMLElement).hidden = true;
  (dependencies.element('clean-adjust') as HTMLElement).hidden = true;
  (dependencies.element('clean-axis-controls') as HTMLElement).hidden = true;
  (dependencies.element('clean-plane-controls') as HTMLElement).hidden = true;
  dependencies.cleanState.axisOrigin = null;
  dependencies.cleanState.axisDirection = null;
  dependencies.cleanState.crossNormals = null;
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
    'app.invalidateCleaningReview.selection.changed.create.a.new.proposal.for.review',
  ));
  viewer?.clearProposalPreview?.();
  viewer?.clearAxisGizmo?.();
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
