import { parseCleaningExclusions, type CleaningExclusion } from "./cleaning-exclusions.mjs";

const RESTORABLE_CLEANING_KINDS = [
  "MANUAL_FIXTURE_CUT",
  "MANUAL_FIXTURE_REGION",
  "FIXTURE_REMOVAL",
  "STATISTICAL_OUTLIER_REMOVAL",
  "MIRROR_PLANE",
  "MIRROR_CROSS",
  "ROTATIONAL_AXIS",
] as const;

export type CleaningWorkflowKind = typeof RESTORABLE_CLEANING_KINDS[number];
export type CleaningWorkflowPayload = Record<string, unknown> & { excluded_regions: CleaningExclusion[] };

export interface CleaningWorkflowAsset {
  asset_id: string;
  original_name?: string;
  source_kind?: string;
  calibrated?: boolean;
}

export interface CleaningWorkflowRestorePlan {
  projectId: string;
  stored: Record<string, unknown>;
  payload: CleaningWorkflowPayload;
  kind: CleaningWorkflowKind;
  asset: CleaningWorkflowAsset;
}

export interface CleaningWorkflowLoaderDependencies {
  projectId(): string | undefined;
  generation(): number;
  invalidateReview(): void;
  clearExclusions(): void;
  readWorkflow(projectId: string, workflowId: string): Promise<unknown>;
  refreshAssets(): Promise<readonly CleaningWorkflowAsset[]>;
  isOriginalRawAsset(asset: CleaningWorkflowAsset): boolean;
  localizedError(render: () => string): Error;
  translate(key: string): string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isCleaningWorkflowKind(value: unknown): value is CleaningWorkflowKind {
  return typeof value === "string" && RESTORABLE_CLEANING_KINDS.some(kind => kind === value);
}

export function createCleaningWorkflowLoader(deps: CleaningWorkflowLoaderDependencies) {
  return async function loadCleaningWorkflow(workflowId: string): Promise<CleaningWorkflowRestorePlan | null> {
    const projectId = deps.projectId();
    if (!projectId || !workflowId) {
      throw deps.localizedError(() => deps.translate("app.openCleaningWorkflow.choose.an.unfinished.proposal.first"));
    }

    deps.invalidateReview();
    deps.clearExclusions();
    const generation = deps.generation();
    const isCurrent = (): boolean => deps.generation() === generation && deps.projectId() === projectId;
    const storedValue = await deps.readWorkflow(projectId, workflowId);
    if (!isCurrent()) return null;

    const stored = isRecord(storedValue) ? storedValue : {};
    const payloadValue = stored["proposal"];
    const rawPayload = isRecord(payloadValue) ? payloadValue : {};
    const rawExclusions = rawPayload["excluded_regions"];
    const excludedRegions = rawExclusions === undefined ? [] : parseCleaningExclusions(rawExclusions);
    if (!excludedRegions) {
      throw deps.localizedError(() => deps.translate("app.openCleaningWorkflow.this.proposal.can.no.longer.be.opened.for"));
    }
    const payload: CleaningWorkflowPayload = { ...rawPayload, excluded_regions: excludedRegions };
    const kind = payload["kind"];
    if (Boolean(payload["candidate_id"]) || !isCleaningWorkflowKind(kind)) {
      throw deps.localizedError(() => deps.translate("app.openCleaningWorkflow.this.proposal.can.no.longer.be.opened.for"));
    }

    const assetId = kind === "FIXTURE_REMOVAL" ? payload["part_asset_id"] : payload["asset_id"];
    const assets = await deps.refreshAssets();
    if (!isCurrent()) return null;
    const asset = assets.find(item => item.asset_id === assetId);
    if (!asset) {
      throw deps.localizedError(() => deps.translate("app.openCleaningWorkflow.the.proposal.s.source.scan.is.unavailable"));
    }
    if (kind === "MANUAL_FIXTURE_REGION" && !deps.isOriginalRawAsset(asset)) {
      throw deps.localizedError(() => deps.translate("app.openCleaningWorkflow.regions.can.only.be.edited.on.an.original"));
    }
    return { projectId, stored, payload, kind, asset };
  };
}
