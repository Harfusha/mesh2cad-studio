export interface CleaningReviewChangeDependencies {
  workflow(): { kind: string } | null;
  resetSymmetryMap(): void;
  incrementGeneration(): void;
  markAxisDirty(): void;
  clearConfirmation(): void;
  markCrossPreviewStale(): void;
  clearManualCutPreview(): void;
  hideComparison(): void;
  showAdjust(): void;
  showReviewMessage(key: string): void;
}

export function createCleaningReviewChangeActions(dependencies: CleaningReviewChangeDependencies) {
  function markAxisChanged(): void {
    dependencies.resetSymmetryMap();
    dependencies.incrementGeneration();
    dependencies.markAxisDirty();
    dependencies.clearConfirmation();
    dependencies.markCrossPreviewStale();
  }

  function markCleaningChanged(): void {
    dependencies.resetSymmetryMap();
    dependencies.incrementGeneration();
    const workflow = dependencies.workflow();
    if (!workflow) return;
    dependencies.markAxisDirty();
    dependencies.clearConfirmation();
    dependencies.markCrossPreviewStale();
    if (workflow.kind === 'MANUAL_FIXTURE_CUT') {
      dependencies.clearManualCutPreview();
      dependencies.hideComparison();
    }
    dependencies.showAdjust();
    dependencies.showReviewMessage('app.markCleaningChanged.the.region.changed.preview.the.proposal.again.before');
  }

  return { markAxisChanged, markCleaningChanged };
}
