import type { ApiClient } from './api-client.mjs';

export interface PhotoAnnotationEditorAsset {
  asset_id: string;
  original_name: string;
  calibrated: boolean;
}

export interface PhotoAnnotationEditorAssets {
  all: PhotoAnnotationEditorAsset[];
  calibrated: PhotoAnnotationEditorAsset[];
}

export interface PhotoAnnotationEditorRegistration {
  workflow_id: string;
  source_asset_ids: string[];
}

export interface PhotoAnnotationDataLoaderInput {
  api: ApiClient;
  projectId: string;
  photoId: string;
  isCurrent: () => boolean;
  onAnnotations: (annotations: unknown[]) => void;
  onAssets: (assets: PhotoAnnotationEditorAssets) => void;
  onRegistrations: (registrations: PhotoAnnotationEditorRegistration[]) => Promise<void>;
}

type JsonRecord = Record<string, unknown>;

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function rows(value: unknown, key: string): unknown[] {
  const result = record(value)?.[key];
  return Array.isArray(result) ? result : [];
}

function assets(value: unknown): PhotoAnnotationEditorAssets {
  const all = (Array.isArray(value) ? value : []).flatMap(item => {
    const asset = record(item);
    return typeof asset?.['asset_id'] === 'string' && asset['asset_id'].length > 0
      && typeof asset['original_name'] === 'string'
      ? [{ asset_id: asset['asset_id'], original_name: asset['original_name'], calibrated: asset['calibrated'] === true }]
      : [];
  });
  return { all, calibrated: all.filter(asset => asset.calibrated) };
}

function registrations(value: unknown): PhotoAnnotationEditorRegistration[] {
  return rows(value, 'registrations').flatMap(item => {
    const registration = record(item);
    const sourceIds = registration?.['source_asset_ids'];
    return typeof registration?.['workflow_id'] === 'string' && registration['workflow_id'].length > 0
      && Array.isArray(sourceIds) && sourceIds.every(id => typeof id === 'string' && id.length > 0)
      ? [{ workflow_id: registration['workflow_id'], source_asset_ids: sourceIds }]
      : [];
  });
}

export async function loadPhotoAnnotationData(input: PhotoAnnotationDataLoaderInput): Promise<void> {
  const { api, projectId, photoId, isCurrent } = input;
  const annotationResult = await api(`/projects/${projectId}/reference-photos/${photoId}/annotations`);
  if (!isCurrent()) return;
  input.onAnnotations(rows(annotationResult, 'annotations'));

  const assetResult = await api(`/projects/${projectId}/assets`);
  if (!isCurrent()) return;
  input.onAssets(assets(assetResult));

  const registrationResult = await api(`/projects/${projectId}/multiscan`);
  if (!isCurrent()) return;
  await input.onRegistrations(registrations(registrationResult));
}
