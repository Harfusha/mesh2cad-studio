import type { StudioCleaningWorkflow } from './studio-state.mjs';

export interface CleaningWorkflowResponse extends StudioCleaningWorkflow {
  mesh_review: Record<string, unknown> | null;
  revision?: unknown;
  coordinate_space?: string | null;
  axis?: Record<string, unknown>;
  cross?: Record<string, unknown>;
  plane?: { point: [number, number, number]; normal: [number, number, number] };
  unknown_regions?: Array<{ min?: unknown; max?: unknown }>;
  observed_open_boundaries?: unknown[];
  reason?: string;
  confidence?: unknown;
  workflow_id?: string;
  part_asset_id?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isPoint3(value: unknown): value is [number, number, number] {
  return Array.isArray(value) && value.length === 3 && value.every(item => typeof item === 'number' && Number.isFinite(item));
}

export function parseCleaningWorkflowResponse(value: unknown, kind: string): CleaningWorkflowResponse | null {
  if (value === null || typeof value !== 'object' || Array.isArray(value) || !kind) return null;
  const response = value as Record<string, unknown>;
  if (typeof response['status'] !== 'string' || response['status'].length === 0) return null;
  const revision = response['revision'];
  if (revision !== undefined && (!Number.isSafeInteger(revision) || (revision as number) < 0)) return null;
  const reason = response['reason'];
  if (reason !== undefined && typeof reason !== 'string') return null;
  const meshReview = response['mesh_review'];
  if (meshReview !== undefined && meshReview !== null && !isRecord(meshReview)) return null;
  const workflowId = response['workflow_id'];
  if (workflowId !== undefined && typeof workflowId !== 'string') return null;
  const partAssetId = response['part_asset_id'];
  if (partAssetId !== undefined && typeof partAssetId !== 'string') return null;
  const coordinateSpace = response['coordinate_space'];
  if (coordinateSpace !== undefined && coordinateSpace !== null && typeof coordinateSpace !== 'string') return null;
  const planeValue = response['plane'];
  if (planeValue !== undefined && (!isRecord(planeValue) || !isPoint3(planeValue['point']) || !isPoint3(planeValue['normal']))) return null;
  const axisValue = response['axis'];
  if (axisValue !== undefined && !isRecord(axisValue)) return null;
  const crossValue = response['cross'];
  if (crossValue !== undefined && !isRecord(crossValue)) return null;
  const unknownRegions = response['unknown_regions'];
  if (unknownRegions !== undefined && (!Array.isArray(unknownRegions) || unknownRegions.some(region => !isRecord(region)))) return null;
  const observedBoundaries = response['observed_open_boundaries'];
  if (observedBoundaries !== undefined && !Array.isArray(observedBoundaries)) return null;
  return {
    ...response,
    kind,
    status: response['status'],
    ...(revision === undefined ? {} : { revision }),
    ...(reason === undefined ? {} : { reason }),
    mesh_review: isRecord(meshReview) ? meshReview : null,
    ...(coordinateSpace === undefined ? {} : { coordinate_space: coordinateSpace }),
    ...(workflowId === undefined ? {} : { workflow_id: workflowId }),
    ...(partAssetId === undefined ? {} : { part_asset_id: partAssetId }),
    ...(isRecord(axisValue) ? { axis: axisValue } : {}),
    ...(isRecord(crossValue) ? { cross: crossValue } : {}),
    ...(isRecord(planeValue) && isPoint3(planeValue['point']) && isPoint3(planeValue['normal'])
      ? { plane: { point: planeValue['point'], normal: planeValue['normal'] } } : {}),
    ...(Array.isArray(unknownRegions) ? { unknown_regions: unknownRegions as Array<{ min?: unknown; max?: unknown }> } : {}),
    ...(Array.isArray(observedBoundaries) ? { observed_open_boundaries: observedBoundaries } : {}),
  } as CleaningWorkflowResponse;
}
