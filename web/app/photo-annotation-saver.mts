import type { ApiClient } from './api-client.mjs';

export interface PhotoAnnotationScanCorrespondence {
  image_point: readonly [number, number];
  scan_point_mm: readonly [number, number, number];
}

export interface PhotoAnnotationSaveSnapshot {
  projectId: string | null;
  photoId: string | null;
  polygon: readonly (readonly [number, number])[];
  correspondences: readonly PhotoAnnotationScanCorrespondence[];
  regionType: string;
  note: string;
  assetId: string;
  enabled: boolean;
}

export interface PhotoAnnotationSaverDependencies {
  api: ApiClient;
  current: () => PhotoAnnotationSaveSnapshot;
  isProjectCurrent: (snapshot: PhotoAnnotationSaveSnapshot) => boolean;
  isPhotoCurrent: (snapshot: PhotoAnnotationSaveSnapshot) => boolean;
  isCurrent: (snapshot: PhotoAnnotationSaveSnapshot) => boolean;
  hasAsset: (assetId: string) => boolean;
  setButtonDisabled: (disabled: boolean) => void;
  applyRevision: (projectId: string, revision: number) => void;
  clearDraft: () => void;
  reloadEditor: (projectId: string, photoId: string) => Promise<void>;
  setStatus: (message: string) => void;
  translate: (key: string) => string;
  updateControls: () => void;
}

type JsonRecord = Record<string, unknown>;

const FAILURE_KEY = 'app.savePhotoAnnotation.the.annotation.could.not.be.saved';
const SOURCE_KEY = 'app.savePhotoAnnotation.choose.a.calibrated.scan.from.the.same.project';
const REGION_TYPES = new Set(['target_part', 'fixture', 'intentional_feature', 'unknown']);

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function safeRevision(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function validPolygon(value: unknown): value is readonly (readonly [number, number])[] {
  return Array.isArray(value) && value.length >= 3 && value.length <= 128
    && value.every((point: unknown) => {
      return Array.isArray(point) && point.length === 2
        && finite(point[0]) && point[0] >= 0 && point[0] <= 1
        && finite(point[1]) && point[1] >= 0 && point[1] <= 1;
    });
}

function validCorrespondences(value: unknown): value is readonly PhotoAnnotationScanCorrespondence[] {
  return Array.isArray(value) && (value.length === 0 || (value.length >= 6 && value.length <= 64))
    && value.every((entry: unknown) => {
      const item = record(entry);
      const imagePoint = item?.['image_point'];
      const scanPoint = item?.['scan_point_mm'];
      return Array.isArray(imagePoint) && imagePoint.length === 2
        && imagePoint.every((coordinate: unknown) => finite(coordinate) && coordinate >= 0 && coordinate <= 1)
        && Array.isArray(scanPoint) && scanPoint.length === 3
        && scanPoint.every(finite);
    });
}

function errorMessage(error: unknown): string | undefined {
  const message = record(error)?.['message'];
  return typeof message === 'string' && message.length > 0 ? message : undefined;
}

export function createPhotoAnnotationSaver(deps: PhotoAnnotationSaverDependencies): () => Promise<void> {
  return async () => {
    const snapshot = deps.current();
    const { projectId, photoId, polygon, correspondences, regionType, note, assetId } = snapshot;
    if (!projectId || !photoId || !snapshot.enabled) return;
    if (polygon.length < 3 || (correspondences.length > 0 && correspondences.length < 6)) return;

    deps.setButtonDisabled(true);
    try {
      if (!validPolygon(polygon) || !validCorrespondences(correspondences)
        || !REGION_TYPES.has(regionType) || note.length > 500) {
        throw new Error(deps.translate(FAILURE_KEY));
      }
      if (correspondences.length > 0 && (!assetId || !deps.hasAsset(assetId))) {
        throw new Error(deps.translate(SOURCE_KEY));
      }

      const project = record(await deps.api(`/projects/${projectId}`));
      const revision = safeRevision(project?.['revision']);
      if (revision === undefined) throw new Error(deps.translate(FAILURE_KEY));

      const body = {
        expected_revision: revision,
        region_type: regionType,
        polygon,
        note,
        ...(correspondences.length > 0 ? { asset_id: assetId, scan_correspondences: correspondences } : {}),
      };
      const saved = record(await deps.api(
        `/projects/${projectId}/reference-photos/${photoId}/annotations`, 'POST', body,
      ));
      const savedRevision = safeRevision(saved?.['revision']);
      if (savedRevision === undefined) throw new Error(deps.translate(FAILURE_KEY));
      if (deps.isProjectCurrent(snapshot)) deps.applyRevision(projectId, savedRevision);

      if (deps.isPhotoCurrent(snapshot)) {
        if (deps.isCurrent(snapshot)) {
          deps.clearDraft();
          await deps.reloadEditor(projectId, photoId);
        }
        deps.setStatus(deps.translate(correspondences.length > 0
          ? 'app.savePhotoAnnotation.annotation.saved.you.can.estimate.camera.position.from'
          : 'app.savePhotoAnnotation.annotation.saved.in.the.photo.only.geometry.is'));
      }
    } catch (error: unknown) {
      if (deps.isPhotoCurrent(snapshot)) {
        deps.setStatus(errorMessage(error) ?? deps.translate(FAILURE_KEY));
      }
    } finally {
      if (deps.isPhotoCurrent(snapshot)) deps.updateControls();
    }
  };
}
