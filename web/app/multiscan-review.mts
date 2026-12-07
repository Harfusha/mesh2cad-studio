import { t, localizedError } from './i18n.mjs';
import { parseStudioAsset } from './project-library.mjs';
import type { StudioAsset } from './studio-state.mjs';

type DataRecord = Record<string, unknown>;
type AssetWithId = DataRecord & { asset_id: string };

interface PendingMultiscanReview {
  id: string;
  sourceAssetIds: string[];
  sourceNames: string[];
  updatedAt: string;
}

interface ConfirmedScale {
  scale_mm_per_source_unit: number;
  reference_id: string;
  source_asset_id: string;
}

type CandidateReadiness = 'NOT_CONFIRMED' | 'SCALE_REQUIRED' | 'SURFACE_MESH_REQUIRED' | 'READY';

function isRecord(value: unknown): value is DataRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function records(value: unknown): DataRecord[] {
  return Array.isArray(value) ? value.filter(isRecord) : [];
}

export function listPendingMultiscanReviews(workflows: unknown): PendingMultiscanReview[] {
  return records(workflows)
    .filter(item => item['type'] === 'MULTISCAN_REGISTRATION' && item['status'] === 'REVIEW_REQUIRED')
    .map(item => {
      const payload = isRecord(item['payload']) ? item['payload'] : {};
      const sources = records(payload['sources']);
      return {
        id: item['id'],
        sourceAssetIds: [...new Set(sources.map(source => source['asset_id'])
          .filter((id): id is string => typeof id === 'string' && id.length > 0))],
        sourceNames: sources.map(source => source['original_name'])
          .filter((name): name is string => typeof name === 'string' && name.length > 0),
        updatedAt: typeof item['updated_at'] === 'string' ? item['updated_at'] : '',
      };
    })
    .filter((item): item is PendingMultiscanReview => typeof item.id === 'string' && item.id.length > 0)
    .sort((a, b) => {
      const timeA = Date.parse(a.updatedAt || '');
      const timeB = Date.parse(b.updatedAt || '');
      if (Number.isFinite(timeA) && Number.isFinite(timeB) && timeA !== timeB) return timeB - timeA;
      if (Number.isFinite(timeA) !== Number.isFinite(timeB)) return Number.isFinite(timeA) ? -1 : 1;
      return a.id.localeCompare(b.id);
    });
}

export function resolveConfirmedMultiscanAsset(result: unknown, assets: unknown): StudioAsset {
  if (confirmedMultiscanCandidateReadiness(result) === 'NOT_CONFIRMED') {
    throw localizedError(() => t('multiscan.review.resolveConfirmedMultiscanAsset.the.server.did.not.confirm.the.merged.scan'));
  }
  const record = isRecord(result) ? result : {};
  const assetId = record['derived_asset_id'];
  const existing = records(assets).find(asset => asset['asset_id'] === assetId);
  try {
    return parseStudioAsset(existing ?? record['asset']);
  } catch {
    throw localizedError(() => t('copy.file.error'));
  }
}

export function confirmedCommonScanScale(assetsValue: unknown, scanIdsValue: unknown, sourceAssetId: unknown): ConfirmedScale | null {
  const assets = records(assetsValue);
  if (!Array.isArray(scanIdsValue) || scanIdsValue.length === 0 || typeof sourceAssetId !== 'string'
      || !sourceAssetId || !scanIdsValue.includes(sourceAssetId)) return null;
  const scanIds: unknown[] = scanIdsValue;
  const validScanIds = scanIds.filter((id): id is string => typeof id === 'string');
  if (validScanIds.length !== scanIds.length) return null;
  const byId = new Map(assets.map(asset => [asset['asset_id'], asset] as const)
    .filter((entry): entry is readonly [string, DataRecord] => typeof entry[0] === 'string'));
  const scans = validScanIds.map(id => byId.get(id));
  if (scans.some(asset => !asset || asset['source_kind'] !== 'SCAN' || asset['calibrated'] !== true
      || !Number.isFinite(Number(asset['scale_mm_per_source_unit']))
      || Number(asset['scale_mm_per_source_unit']) <= 0
      || typeof asset['scale_reference_id'] !== 'string' || !asset['scale_reference_id'].trim())) return null;
  const source = byId.get(sourceAssetId);
  if (!source) return null;
  const scale = Number(source['scale_mm_per_source_unit']);
  const scales = scans.map(asset => Number(asset?.['scale_mm_per_source_unit']));
  if (Math.max(...scales) / Math.min(...scales) > 1.005) return null;
  const referenceId = source['scale_reference_id'];
  if (typeof referenceId !== 'string') return null;
  return { scale_mm_per_source_unit: scale, reference_id: referenceId, source_asset_id: sourceAssetId };
}

export function confirmedMultiscanCandidateReadiness(result: unknown): CandidateReadiness {
  if (!isRecord(result)) return 'NOT_CONFIRMED';
  const asset = isRecord(result['asset']) ? result['asset'] : null;
  const surfaceMesh = isRecord(result['surface_mesh']) ? result['surface_mesh'] : null;
  const derivedAssetId = result['derived_asset_id'];
  if (result['status'] !== 'CONFIRMED'
      || typeof derivedAssetId !== 'string'
      || !derivedAssetId
      || asset?.['asset_id'] !== derivedAssetId
      || result['source_unchanged'] !== true) return 'NOT_CONFIRMED';
  if (asset['calibrated'] !== true) return 'SCALE_REQUIRED';
  if (surfaceMesh?.['status'] !== 'READY') return 'SURFACE_MESH_REQUIRED';
  return 'READY';
}

export function originalScanAssetIds(assetsValue: unknown, workflows: unknown): string[] {
  const derivedIds = new Set(records(workflows)
    .filter(item => item['type'] === 'MULTISCAN_REGISTRATION' && item['status'] === 'CONFIRMED')
    .map(item => isRecord(item['payload']) ? item['payload']['derived_asset_id'] : undefined)
    .filter((id): id is string => typeof id === 'string' && id.length > 0));
  return records(assetsValue)
    .filter((asset): asset is AssetWithId => typeof asset['asset_id'] === 'string' && asset['asset_id'].length > 0)
    .filter(asset => asset['source_kind'] !== 'DERIVED_CAD' && !derivedIds.has(asset['asset_id']))
    .map(asset => asset['asset_id']);
}

export interface MultiscanReviewContext {
  workflowId: string;
  revision: number;
  sources: unknown[];
  proposal: DataRecord;
}

export interface MultiscanReviewOperationDependencies {
  api(path: string, method?: string, body?: unknown): Promise<unknown>;
  renderReview(value: unknown): void;
  updateRevision?(revision: number): void;
}

export async function refreshPendingMultiscanReview(
  deps: MultiscanReviewOperationDependencies,
  current: Pick<MultiscanReviewContext, 'workflowId'>,
  projectId: string,
): Promise<void> {
  const [savedValue, previewValue, initialValue] = await Promise.all([
    deps.api(`/projects/${projectId}/multiscan/${current.workflowId}`),
    deps.api(`/projects/${projectId}/multiscan/${current.workflowId}/preview`),
    deps.api(`/projects/${projectId}/multiscan/${current.workflowId}/preview?mode=initial`),
  ]);
  const saved = isRecord(savedValue) ? savedValue : null;
  const preview = isRecord(previewValue) ? previewValue : null;
  const initial = isRecord(initialValue) ? initialValue : null;
  if (saved?.['status'] !== 'REVIEW_REQUIRED' || preview?.['status'] !== 'REVIEW_REQUIRED'
      || !preview['preview'] || !initial?.['preview'] || !Number.isInteger(preview['revision'])) {
    throw localizedError(() => t('app.refreshPendingMultiscanReview.the.current.alignment.preview.could.not.be.restored'));
  }
  deps.renderReview({ ...saved, ...preview, initial_preview: initial['preview'], workflow_id: current.workflowId });
}

export async function resetMultiscanSource(
  deps: MultiscanReviewOperationDependencies,
  current: MultiscanReviewContext | null,
  projectId: string | null,
  assetId: string,
  projectRevision: number,
): Promise<void> {
  if (!current || !projectId) {
    throw localizedError(() => t('app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available'));
  }
  if (projectRevision !== current.revision) {
    throw localizedError(() => t('app.resetMultiscanSource.the.project.changed.reload.the.pending.proposal.before'));
  }

  const value = await deps.api(`/projects/${projectId}/multiscan/${current.workflowId}/adjust`, 'POST', {
    expected_revision: current.revision,
    asset_id: assetId,
    reset_to_proposal: true,
  });
  const result = isRecord(value) ? value : null;
  if (!result || result['status'] === 'REFUSED' || !Number.isInteger(result['revision'])) {
    throw localizedError(() => typeof result?.['error'] === 'string'
      ? result['error']
      : t('copy.the.server.did.not.restore.the.position'));
  }
  const revision = result['revision'] as number;
  deps.updateRevision?.(revision);
  deps.renderReview({
    ...current.proposal,
    ...result,
    sources: current.sources,
    pairwise: current.proposal['pairwise'],
    workflow_id: current.workflowId,
  });
}
