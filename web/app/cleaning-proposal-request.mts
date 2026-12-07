interface CommonInput {
  projectId: string;
  expectedRevision: number;
}

export type CleaningProposalInput = CommonInput & (
  | { kind: 'outlier'; assetId: string; neighbors: number; stdRatio: number; protectedRegions: readonly unknown[] }
  | { kind: 'manual'; assetId: string; fields: readonly string[]; margin: number; removedSide: number; excludedRegions: readonly unknown[] }
  | {
    kind: 'region'; assetId: string; sourceAssetId: string | undefined; originalRaw: boolean; sourceSha256: string;
    removeStrokes: readonly unknown[]; keepStrokes: readonly unknown[];
  }
  | { kind: 'fixture'; partAssetId: string; fixtureAssetId: string; excludedRegions: readonly unknown[] }
  | { kind: 'symmetry'; assetId: string; mode: string; gizmo: string; excludedRegions: readonly unknown[] }
);

type CleaningProposalError =
  | 'missing-asset'
  | 'outlier-parameters'
  | 'select-boundary'
  | 'manual-cut-parameters'
  | 'original-scan-required'
  | 'removal-location-required'
  | 'two-different-scans';

export interface CleaningProposalRequest {
  path: string;
  kind: string;
  payload: Record<string, unknown>;
}

export function buildCleaningProposalRequest(
  input: CleaningProposalInput,
  createError: (key: CleaningProposalError) => Error,
): CleaningProposalRequest {
  if (input.kind === 'outlier') {
    if (!input.assetId) throw createError('missing-asset');
    if (!Number.isInteger(input.neighbors) || input.neighbors < 2 || !Number.isFinite(input.stdRatio) || input.stdRatio < 0) {
      throw createError('outlier-parameters');
    }
    return {
      path: `/projects/${input.projectId}/scan-cleaning/outliers/preview`,
      kind: 'STATISTICAL_OUTLIER_REMOVAL',
      payload: {
        asset_id: input.assetId, expected_revision: input.expectedRevision, nb_neighbors: input.neighbors,
        std_ratio: input.stdRatio, protected_regions: input.protectedRegions,
      },
    };
  }
  if (input.kind === 'manual') {
    if (!input.assetId) throw createError('missing-asset');
    if (input.fields.length !== 6 || input.fields.some(value => value === '')) throw createError('select-boundary');
    const values = input.fields.map(Number);
    if (!values.every(Number.isFinite) || !Number.isFinite(input.margin) || input.margin < 0) {
      throw createError('manual-cut-parameters');
    }
    return {
      path: `/projects/${input.projectId}/scan-cleaning/manual-cut/propose`, kind: 'MANUAL_FIXTURE_CUT',
      payload: {
        asset_id: input.assetId, expected_revision: input.expectedRevision, point: values.slice(0, 3), normal: values.slice(3),
        removed_side: input.removedSide, margin: input.margin, excluded_regions: input.excludedRegions,
      },
    };
  }
  if (input.kind === 'region') {
    if (!input.assetId) throw createError('missing-asset');
    if (input.sourceAssetId !== input.assetId || !input.originalRaw) throw createError('original-scan-required');
    if (!input.removeStrokes.length) throw createError('removal-location-required');
    return {
      path: `/projects/${input.projectId}/scan-cleaning/manual-region/propose`, kind: 'MANUAL_FIXTURE_REGION',
      payload: {
        asset_id: input.assetId, expected_revision: input.expectedRevision, remove_strokes: input.removeStrokes,
        keep_strokes: input.keepStrokes, coordinate_frame_id: 'SCAN_CALIBRATED', source_sha256: input.sourceSha256,
      },
    };
  }
  if (input.kind === 'fixture') {
    if (!input.partAssetId || !input.fixtureAssetId || input.partAssetId === input.fixtureAssetId) {
      throw createError('two-different-scans');
    }
    return {
      path: `/projects/${input.projectId}/scan-cleaning/fixture/propose`, kind: 'FIXTURE_REMOVAL',
      payload: {
        part_asset_id: input.partAssetId, fixture_asset_id: input.fixtureAssetId,
        expected_revision: input.expectedRevision, excluded_regions: input.excludedRegions,
      },
    };
  }
  if (!input.assetId) throw createError('missing-asset');
  return {
    path: `/projects/${input.projectId}/scan-cleaning/symmetry/propose`, kind: input.mode,
    payload: {
      asset_id: input.assetId, mode: input.mode, expected_revision: input.expectedRevision,
      gizmo: input.gizmo, excluded_regions: input.excludedRegions,
    },
  };
}
