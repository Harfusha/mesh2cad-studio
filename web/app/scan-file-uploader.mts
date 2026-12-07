import type { ApiClient } from './api-client.mjs';
import type { StudioAsset } from './studio-state.mjs';

export type ScanProject = Record<string, unknown> & {
  id: string;
  name: string;
  revision: number;
};

export type UploadedScanAsset = StudioAsset & { revision: number };

export interface ScanUploadFile {
  name: string;
  size: number;
  slice: () => Blob;
}

export interface ScanFileUploaderInput {
  api: ApiClient;
  file: ScanUploadFile;
  currentProject: () => Pick<ScanProject, 'id' | 'name' | 'revision'> | null;
  isCurrent: () => boolean;
  projectName: (fileName: string) => string;
  applyCreatedProject: (project: ScanProject) => void;
  applyUploadedAsset: (asset: UploadedScanAsset) => Promise<void> | void;
  hasReferencePhotoControl: () => boolean;
  refreshReferencePhotos: () => Promise<void>;
  uploadComplete: () => void;
  previewStarting: () => void;
  setPreview: (preview: unknown) => void;
  previewFailed: (error: unknown) => void;
  invalidResponse: () => Error;
}

export interface ScanFileUploadResult {
  asset: UploadedScanAsset;
  metadataScaleDetected: boolean;
  previewBounds: number[] | null;
  previewUnits: string | null;
}

type JsonRecord = Record<string, unknown>;

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function safeRevision(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

function project(value: unknown): ScanProject | null {
  const result = record(value);
  const revision = safeRevision(result?.['revision']);
  return typeof result?.['id'] === 'string' && result['id'].length > 0
    && typeof result['name'] === 'string' && revision !== undefined
    ? { ...result, id: result['id'], name: result['name'], revision }
    : null;
}

function uploadedAsset(value: unknown): UploadedScanAsset | null {
  const result = record(value);
  const revision = safeRevision(result?.['revision']);
  const assetId = result?.['asset_id'];
  const originalName = result?.['original_name'];
  const calibrated = result?.['calibrated'];
  const scale = result?.['scale_mm_per_source_unit'];
  return result && typeof assetId === 'string' && assetId.length > 0
    && typeof originalName === 'string' && typeof calibrated === 'boolean'
    && (scale === undefined || scale === null || typeof scale === 'number')
    && revision !== undefined
    ? { ...result, asset_id: assetId, original_name: originalName, calibrated, revision }
    : null;
}

function finiteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function previewSummary(value: unknown): Pick<ScanFileUploadResult, 'previewBounds' | 'previewUnits'> {
  const preview = record(value);
  const extents = record(preview?.['bounds'])?.['extents'];
  return {
    previewBounds: Array.isArray(extents) && extents.every(finiteNumber) ? extents : null,
    previewUnits: typeof preview?.['units'] === 'string' ? preview['units'] : null,
  };
}

export async function uploadScanFile(input: ScanFileUploaderInput): Promise<ScanFileUploadResult | null> {
  let projectSnapshot = input.currentProject();
  if (!projectSnapshot) {
    const created = project(await input.api('/projects', 'POST', { name: input.projectName(input.file.name) }));
    if (!created) throw input.invalidResponse();
    if (!input.isCurrent()) return null;
    input.applyCreatedProject(created);
    projectSnapshot = input.currentProject();
    if (!projectSnapshot || projectSnapshot.id !== created.id) return null;
  }

  const expectedRevision = safeRevision(projectSnapshot.revision);
  if (expectedRevision === undefined) throw input.invalidResponse();
  const asset = uploadedAsset(await input.api(
    `/projects/${projectSnapshot.id}/upload?expected_revision=${expectedRevision}&filename=${encodeURIComponent(input.file.name)}`,
    'POST', input.file.slice(), true,
  ));
  if (!asset) throw input.invalidResponse();
  if (!input.isCurrent()) return null;

  await input.applyUploadedAsset(asset);
  if (!input.isCurrent()) return null;
  if (input.hasReferencePhotoControl()) await input.refreshReferencePhotos();
  if (!input.isCurrent()) return null;
  input.uploadComplete();
  input.previewStarting();

  let summary: Pick<ScanFileUploadResult, 'previewBounds' | 'previewUnits'> = {
    previewBounds: null,
    previewUnits: null,
  };
  try {
    const preview = await input.api(`/projects/${projectSnapshot.id}/assets/${asset.asset_id}/preview?max_points=3500`);
    if (!input.isCurrent()) return null;
    input.setPreview(preview);
    summary = previewSummary(preview);
  } catch (error) {
    input.previewFailed(error);
  }
  if (!input.isCurrent()) return null;

  return {
    asset,
    metadataScaleDetected: Boolean(asset['calibrated'] && asset['unit_metadata']),
    ...summary,
  };
}
