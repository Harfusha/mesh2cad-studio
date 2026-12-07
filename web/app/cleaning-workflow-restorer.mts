import type { CleaningWorkflowKind, CleaningWorkflowRestorePlan } from "./cleaning-workflow-loader.mjs";
import type { CleaningExclusion } from "./cleaning-exclusions.mjs";

export type CleaningMode = "manual" | "region" | "fixture" | "outlier" | "symmetry";
export type SymmetryWorkflowKind = Extract<CleaningWorkflowKind, "MIRROR_PLANE" | "MIRROR_CROSS" | "ROTATIONAL_AXIS">;

export interface CleaningWorkflowRestorerDependencies {
  loadPlan(workflowId: string): Promise<CleaningWorkflowRestorePlan | null>;
  projectMatches(projectId: string): boolean;
  generation(): number;
  selectAsset(assetId: string, asset: CleaningWorkflowRestorePlan["asset"]): void;
  resetRegions(): void;
  showAssetStatistics(asset: CleaningWorkflowRestorePlan["asset"]): void;
  setCleaningMode(mode: CleaningMode): void;
  setFixtureAssets(assetId: string, fixtureAssetId: unknown): void;
  setSymmetryMode(kind: SymmetryWorkflowKind): void;
  setAxisGizmo(gizmo: "line" | "cross"): void;
  cleaningModeChanged(): void;
  restoreManualCut(payload: Record<string, unknown>): void;
  restoreManualRegions(payload: Record<string, unknown>): void;
  setOutlierParameters(neighbors: unknown, standardRatio: unknown): void;
  loadPreview(assetId: string, generation: number): Promise<boolean>;
  previewUnavailableError(): Error;
  resume(projectId: string, workflowId: string, revision: number): Promise<unknown>;
  mergeResume(resumed: unknown, payload: Record<string, unknown>): Record<string, unknown>;
  updateRevision(revision: unknown): void;
  setExclusions(exclusions: readonly CleaningExclusion[]): void;
  showRechecking(): void;
  clearReviewConfirmation(): void;
  appendPreviewUnavailable(): void;
  renderReview(result: Record<string, unknown>): void;
  updateManualCutGizmo(): void;
  revision(): number;
}

function modeForKind(kind: CleaningWorkflowKind): CleaningMode {
  switch (kind) {
    case "MANUAL_FIXTURE_CUT": return "manual";
    case "MANUAL_FIXTURE_REGION": return "region";
    case "FIXTURE_REMOVAL": return "fixture";
    case "STATISTICAL_OUTLIER_REMOVAL": return "outlier";
    case "MIRROR_PLANE":
    case "MIRROR_CROSS":
    case "ROTATIONAL_AXIS": return "symmetry";
  }
}

export function createCleaningWorkflowRestorer(deps: CleaningWorkflowRestorerDependencies) {
  return async function restoreCleaningWorkflow(workflowId: string): Promise<void> {
    const plan = await deps.loadPlan(workflowId);
    if (!plan) return;
    const { projectId, payload, kind, asset, stored } = plan;
    const assetId = asset.asset_id;

    deps.selectAsset(assetId, asset);
    deps.resetRegions();
    const loadGeneration = deps.generation();
    deps.showAssetStatistics(asset);
    deps.setCleaningMode(modeForKind(kind));
    if (kind === "FIXTURE_REMOVAL") deps.setFixtureAssets(assetId, payload["fixture_asset_id"] || "");
    if (kind === "MIRROR_PLANE" || kind === "MIRROR_CROSS" || kind === "ROTATIONAL_AXIS") {
      deps.setSymmetryMode(kind);
    }
    const gizmo = payload["gizmo"];
    if (kind === "ROTATIONAL_AXIS" && (gizmo === "line" || gizmo === "cross")) deps.setAxisGizmo(gizmo);
    deps.cleaningModeChanged();

    if (kind === "MANUAL_FIXTURE_CUT") deps.restoreManualCut(payload);
    if (kind === "MANUAL_FIXTURE_REGION") deps.restoreManualRegions(payload);
    if (kind === "STATISTICAL_OUTLIER_REMOVAL") {
      deps.setOutlierParameters(payload["nb_neighbors"] ?? 20, payload["std_ratio"] ?? 2);
      deps.cleaningModeChanged();
      if (!await deps.loadPreview(assetId, loadGeneration)) throw deps.previewUnavailableError();
      deps.renderReview({ ...payload, ...stored, kind, status: stored["status"], revision: stored["revision"] });
      return;
    }

    deps.setExclusions(payload["excluded_regions"]);
    deps.showRechecking();
    const resumed = await deps.resume(projectId, workflowId, deps.revision());
    if (!deps.projectMatches(projectId)) return;
    const result = deps.mergeResume(resumed, payload);
    if (result["revision"] !== undefined) deps.updateRevision(result["revision"]);
    if (loadGeneration !== deps.generation()) return;
    result["kind"] = kind;
    if (!await deps.loadPreview(assetId, loadGeneration)) {
      if (loadGeneration !== deps.generation() || !deps.projectMatches(projectId)) return;
      deps.clearReviewConfirmation();
      deps.appendPreviewUnavailable();
      return;
    }
    if (loadGeneration !== deps.generation()) return;
    deps.renderReview(result);
    if (kind === "MANUAL_FIXTURE_CUT") deps.updateManualCutGizmo();
  };
}
