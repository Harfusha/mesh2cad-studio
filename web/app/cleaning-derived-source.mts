export interface DerivedSourceAsset {
  asset_id: string;
  original_name: string;
}

interface DerivedSourceResponse {
  status: string;
  revision: number;
  asset_id: string;
}

function derivedSourceResponse(value: unknown): DerivedSourceResponse | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
  const response = value as Record<string, unknown>;
  return typeof response['status'] === 'string'
    && typeof response['revision'] === 'number' && Number.isSafeInteger(response['revision']) && response['revision'] >= 0
    && typeof response['asset_id'] === 'string' && response['asset_id'].length > 0
    ? { status: response['status'], revision: response['revision'], asset_id: response['asset_id'] }
    : null;
}

export interface CleaningDerivedSourceDependencies {
  projectId(): string | null | undefined;
  assetId(): string | undefined;
  generation(): number;
  revision(): number;
  api(path: string, method: 'POST', body: unknown): Promise<unknown>;
  updateRevision(revision: number): void;
  localizedError(render: () => string): Error;
  translate(key: string): string;
  report(render: () => string): void;
  invalidateCleaningReview(): void;
  refreshAssets(): Promise<readonly DerivedSourceAsset[]>;
  setAssetSelection(assetId: string): void;
  selectAsset(asset: DerivedSourceAsset): void;
  resetCleaningRegions(): void;
  showDerivedAsset(originalName: string): void;
  selectManualCleaning(): void;
  openCleaningWorkflow(): void;
  setReviewMessage(render: () => string): void;
  loadAssetPreview(assetId: string, expectedGeneration: number): Promise<void>;
}

export function createCleaningDerivedSourceAction(dependencies: CleaningDerivedSourceDependencies) {
  return async function useCandidateForCleaning(candidateId: string): Promise<void> {
    const projectId = dependencies.projectId();
    if (!projectId) throw dependencies.localizedError(() => dependencies.translate('app.revision.create.or.open.a.project'));
    const sourceAssetId = dependencies.assetId();
    const response = await dependencies.api(
      `/projects/${projectId}/cad/candidates/${candidateId}/derived-source`,
      'POST',
      { expected_revision: dependencies.revision() },
    );
    if (dependencies.projectId() !== projectId) return;
    const derived = derivedSourceResponse(response);
    if (!derived) {
      throw dependencies.localizedError(() => dependencies.translate(
        'app.useCandidateForCleaning.the.model.could.not.be.prepared.for.further',
      ));
    }
    if (derived.status !== 'CREATED' && derived.status !== 'ALREADY_EXISTS') {
      throw dependencies.localizedError(() => dependencies.translate(
        'app.useCandidateForCleaning.the.model.could.not.be.prepared.for.further',
      ));
    }
    dependencies.updateRevision(derived.revision);
    if (dependencies.assetId() !== sourceAssetId) {
      dependencies.report(() => dependencies.translate('app.useCandidateForCleaning.the.model.is.saved.in.the.project.select'));
      return;
    }
    dependencies.invalidateCleaningReview();
    const assets = await dependencies.refreshAssets();
    if (dependencies.projectId() !== projectId || dependencies.assetId() !== sourceAssetId) return;
    const asset = assets.find(item => item.asset_id === derived.asset_id);
    if (!asset) {
      throw dependencies.localizedError(() => dependencies.translate('app.useCandidateForCleaning.the.derived.model.was.not.found'));
    }
    dependencies.setAssetSelection(asset.asset_id);
    dependencies.selectAsset(asset);
    dependencies.resetCleaningRegions();
    dependencies.showDerivedAsset(asset.original_name);
    dependencies.selectManualCleaning();
    dependencies.openCleaningWorkflow();
    dependencies.setReviewMessage(() => dependencies.translate(
      'app.useCandidateForCleaning.propose.or.select.a.boundary.for.the.next',
    ));
    const generation = dependencies.generation();
    try {
      await dependencies.loadAssetPreview(asset.asset_id, generation);
    } catch {
      if (generation === dependencies.generation()) {
        dependencies.report(() => dependencies.translate(
          'app.useCandidateForCleaning.the.model.is.ready.but.its.preview.could',
        ));
      }
      return;
    }
    if (generation === dependencies.generation()) {
      dependencies.report(() => dependencies.translate(
        'app.useCandidateForCleaning.the.model.is.ready.for.further.manual.editing',
      ));
    }
  };
}
