import type { ApiClient } from './api-client.mjs';

export interface ReferencePhotoUploadFile {
  name: string;
  arrayBuffer: () => Promise<ArrayBuffer>;
}

export interface ReferencePhotoUploadSnapshot {
  projectId: string | null;
  projectSelectionGeneration: number;
  revision: number;
}

export interface ReferencePhotoUploaderDependencies {
  api: ApiClient;
  current: () => ReferencePhotoUploadSnapshot;
  isCurrent: (snapshot: ReferencePhotoUploadSnapshot) => boolean;
  updateRevision: (revision: number) => void;
  refreshReferencePhotos: () => Promise<void>;
  localizedError: (render: () => string) => Error;
  translate: (key: string, params?: Record<string, string | number | null | undefined>) => string;
  report: (message: () => string) => void;
}

type JsonRecord = Record<string, unknown>;

const INVALID_REVISION_KEY = 'app.uploadReferencePhotos.the.server.returned.an.invalid.project.revision';

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function safeRevision(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

export function createReferencePhotoUploader(deps: ReferencePhotoUploaderDependencies):
  (files: readonly ReferencePhotoUploadFile[]) => Promise<void> {
  return async files => {
    const snapshot = deps.current();
    const { projectId } = snapshot;
    if (!projectId) throw deps.localizedError(() => deps.translate('copy.upload.a.scan.first'));
    let expectedRevision = safeRevision(snapshot.revision);
    if (expectedRevision === undefined) throw new Error(deps.translate(INVALID_REVISION_KEY));

    for (const file of files) {
      const result = record(await deps.api(
        `/projects/${projectId}/reference-photos?expected_revision=${expectedRevision}&filename=${encodeURIComponent(file.name)}`,
        'POST', await file.arrayBuffer(), true,
      ));
      expectedRevision = safeRevision(result?.['revision']);
      if (expectedRevision === undefined) throw new Error(deps.translate(INVALID_REVISION_KEY));
      if (deps.isCurrent(snapshot)) deps.updateRevision(expectedRevision);
    }

    if (!deps.isCurrent(snapshot)) return;
    await deps.refreshReferencePhotos();
    deps.report(() => deps.translate('app.uploadReferencePhotos.photos.added.these.are.visual.references.not.scale', {
      p1: files.length,
    }));
  };
}
