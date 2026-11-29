// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } = typeof module === 'object' && module.exports
  ? require('./app/i18n-core.js') : globalThis.Scan2CADI18n;
'use strict';

function listPendingMultiscanReviews(workflows) {
  if (!Array.isArray(workflows)) return [];
  return workflows
    .filter(item => item?.type === 'MULTISCAN_REGISTRATION' && item.status === 'REVIEW_REQUIRED')
    .map(item => {
      const id = typeof item.id === 'string' ? item.id : item.workflow_id;
      const sources = Array.isArray(item.payload?.sources)
        ? item.payload.sources
        : Array.isArray(item.sources) ? item.sources : [];
      return {
        id,
        sourceAssetIds: [...new Set(sources.map(source => source?.asset_id).filter(Boolean))],
        sourceNames: sources.map(source => source?.original_name).filter(Boolean),
        updatedAt: typeof item.updated_at === 'string' ? item.updated_at : '',
      };
    })
    .filter(item => typeof item.id === 'string' && item.id.length > 0)
    .sort((a, b) => {
      const timeA = Date.parse(a.updatedAt || '');
      const timeB = Date.parse(b.updatedAt || '');
      if (Number.isFinite(timeA) && Number.isFinite(timeB) && timeA !== timeB) return timeB - timeA;
      if (Number.isFinite(timeA) !== Number.isFinite(timeB)) return Number.isFinite(timeA) ? -1 : 1;
      return a.id.localeCompare(b.id);
    });
}

function resolveConfirmedMultiscanAsset(result, assets) {
  const assetId = result?.derived_asset_id;
  if (typeof assetId !== 'string' || !assetId) {
    throw localizedError(()=>(t("multiscan.review.resolveConfirmedMultiscanAsset.the.server.did.not.confirm.the.merged.scan")));
  }
  const listed = Array.isArray(assets) ? assets.find(asset => asset?.asset_id === assetId) : null;
  if (listed) return listed;
  const confirmed = result.asset;
  if (confirmed?.asset_id === assetId) return confirmed;
  return {
    asset_id: assetId,
    original_name: 'merged-scan-preview.ply',
    kind: 'ply',
    source_kind: 'SCAN',
    calibrated: result.calibrated === true,
  };
}

function confirmedCommonScanScale(assets, scanIds, sourceAssetId) {
  if (!Array.isArray(assets) || !Array.isArray(scanIds) || !scanIds.length
      || !sourceAssetId || !scanIds.includes(sourceAssetId)) return null;
  const byId = new Map(assets.map(asset => [asset.asset_id, asset]));
  const scans = scanIds.map(id => byId.get(id));
  if (scans.some(asset => !asset || asset.source_kind !== 'SCAN' || asset.calibrated !== true
      || !Number.isFinite(Number(asset.scale_mm_per_source_unit))
      || Number(asset.scale_mm_per_source_unit) <= 0
      || typeof asset.scale_reference_id !== 'string' || !asset.scale_reference_id.trim())) return null;
  const source = byId.get(sourceAssetId);
  const scale = Number(source.scale_mm_per_source_unit);
  const scales = scans.map(asset => Number(asset.scale_mm_per_source_unit));
  if (Math.max(...scales) / Math.min(...scales) > 1.005) return null;
  return { scale_mm_per_source_unit: scale, reference_id: source.scale_reference_id,
    source_asset_id: sourceAssetId };
}

function confirmedMultiscanCandidateReadiness(result) {
  if (result?.status !== 'CONFIRMED'
      || typeof result?.derived_asset_id !== 'string'
      || !result.derived_asset_id
      || result?.asset?.asset_id !== result.derived_asset_id
      || result?.source_unchanged !== true) return 'NOT_CONFIRMED';
  if (result.asset.calibrated !== true) return 'SCALE_REQUIRED';
  if (result.surface_mesh?.status !== 'READY') return 'SURFACE_MESH_REQUIRED';
  return 'READY';
}

function originalScanAssetIds(assets, workflows) {
  const derivedIds = new Set((Array.isArray(workflows) ? workflows : [])
    .filter(item => item?.type === 'MULTISCAN_REGISTRATION' && item.status === 'CONFIRMED')
    .map(item => item?.payload?.derived_asset_id)
    .filter(id => typeof id === 'string' && id.length > 0));
  return (Array.isArray(assets) ? assets : [])
    .filter(asset => typeof asset?.asset_id === 'string' && asset.asset_id.length > 0)
    .filter(asset => asset.source_kind !== 'DERIVED_CAD' && !derivedIds.has(asset.asset_id))
    .map(asset => asset.asset_id);
}

const api = { listPendingMultiscanReviews, resolveConfirmedMultiscanAsset,
  confirmedCommonScanScale, confirmedMultiscanCandidateReadiness, originalScanAssetIds };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
if (typeof window !== 'undefined') window.Scan2CADMultiscanReview = api;

})();
