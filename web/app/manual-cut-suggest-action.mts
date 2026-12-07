type Vector3 = readonly [number, number, number];

export interface ManualCutSuggestDependencies {
  projectId(): string | undefined;
  assetId(): string | undefined;
  revision(): number;
  generation(): number;
  invalidateReview(): void;
  request(projectId: string, assetId: string, revision: number): Promise<unknown>;
  applySuggestion(point: Vector3, normal: Vector3, side: -1 | 1, margin: number): void;
  showGuidance(result: unknown): void;
  showComparing(): void;
  startProposal(): void;
  missingSelectionError(): Error;
  invalidSuggestionError(): Error;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function vector3(value: unknown): Vector3 | null {
  if (!Array.isArray(value) || value.length !== 3 || !value.every(item => typeof item === 'number' && Number.isFinite(item))) return null;
  return [value[0] as number, value[1] as number, value[2] as number];
}

export function createManualCutSuggestAction(deps: ManualCutSuggestDependencies): () => Promise<void> {
  return async () => {
    const projectId = deps.projectId();
    const assetId = deps.assetId();
    if (!projectId || !assetId) throw deps.missingSelectionError();

    deps.invalidateReview();
    const generation = deps.generation();
    const result = await deps.request(projectId, assetId, deps.revision());
    if (generation !== deps.generation() || projectId !== deps.projectId() || assetId !== deps.assetId()) return;

    const suggestion = record(result);
    if (suggestion?.['status'] !== 'REVIEW_REQUIRED') {
      deps.showGuidance(result);
      return;
    }
    const point = vector3(suggestion['point']);
    const normal = vector3(suggestion['normal']);
    const side = suggestion['removed_side'];
    const margin = suggestion['margin'];
    if (!point || !normal || (side !== -1 && side !== 1)
      || typeof margin !== 'number' || !Number.isFinite(margin) || margin < 0) {
      throw deps.invalidSuggestionError();
    }
    deps.applySuggestion(point, normal, side, margin);
    deps.showComparing();
    deps.startProposal();
  };
}
