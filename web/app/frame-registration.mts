import type { ApiClient } from './api-client.mjs';

export interface FrameDocument extends Record<string, unknown> {
  status: string;
  revision?: number;
}

interface RegisteredFrameDocument extends FrameDocument {
  revision: number;
}

export interface FrameRegistrationDependencies {
  projectId(): string | null;
  asset(): { asset_id: string; calibrated: boolean } | null;
  frame(): FrameDocument | null;
  setFrame(frame: FrameDocument | null): void;
  api: ApiClient;
  revision(): number;
  updateRevision(revision: unknown): void;
  input(id: string): string;
  confirmed(): boolean;
  clearConfirmation(): void;
  bindReport(render: () => string): void;
  controls(): void;
  clearDraft(): void;
  clearViewer(): void;
  run(work: () => Promise<void>): Promise<void>;
  localizedError(message: () => string): Error;
  translate(key: string): string;
  report(render: () => string): void;
}

function asFrameDocument(value: unknown): FrameDocument {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new TypeError('Frame response must be an object.');
  }
  const frame = value as Record<string, unknown>;
  if (typeof frame['status'] !== 'string'
    || (frame['revision'] !== undefined && (typeof frame['revision'] !== 'number' || !Number.isInteger(frame['revision'])))) {
    throw new TypeError('Frame response is missing valid status or revision fields.');
  }
  return frame as FrameDocument;
}

function asRegisteredFrameDocument(value: unknown): RegisteredFrameDocument {
  const frame = asFrameDocument(value);
  if (typeof frame['revision'] !== 'number' || !Number.isInteger(frame['revision'])) {
    throw new TypeError('Registered frame response is missing a valid revision.');
  }
  return frame as RegisteredFrameDocument;
}

export function createFrameRegistrationController(deps: FrameRegistrationDependencies) {
  function renderFrame(value: unknown): void {
    const frame = asFrameDocument(value);
    deps.setFrame(frame['status'] === 'USER_CONFIRMED' ? frame : null);
    deps.bindReport(() => JSON.stringify(frame, null, 2) ?? '');
    deps.clearConfirmation();
    deps.controls();
  }

  function requireCalibratedAsset() {
    const asset = deps.asset();
    if (!asset || !asset.calibrated) {
      throw deps.localizedError(() => deps.translate('app.module.confirm.scale.first'));
    }
    const projectId = deps.projectId();
    if (!projectId) throw deps.localizedError(() => deps.translate('copy.choose.a.project.first'));
    return { asset, projectId };
  }

  function load(): Promise<void> {
    return deps.run(async () => {
      const { asset, projectId } = requireCalibratedAsset();
      renderFrame(await deps.api(`/projects/${projectId}/frame/${asset.asset_id}`));
      deps.report(() => deps.frame()
        ? deps.translate('app.module.model.alignment.loaded.and.confirmed')
        : deps.translate('app.selectAsset.model.alignment.is.not.confirmed'));
    });
  }

  function register(): Promise<void> {
    return deps.run(async () => {
      const { asset, projectId } = requireCalibratedAsset();
      if (deps.frame()) throw deps.localizedError(() => deps.translate('app.module.registration.is.immutable.reimport.the.original.scan.to'));
      if (!deps.confirmed()) throw deps.localizedError(() => deps.translate('app.module.orientation.requires.explicit.confirmation'));
      const values = ['rx', 'ry', 'rz', 'tx', 'ty', 'tz'].map(id => Number(deps.input(id)));
      if (values.some(value => !Number.isFinite(value))) {
        throw deps.localizedError(() => deps.translate('app.module.invalid.rotation.or.translation'));
      }
      const referenceId = deps.input('reference').trim();
      if (referenceId.length < 3) {
        throw deps.localizedError(() => deps.translate('app.module.enter.the.coordinate.frame.reference.id'));
      }

      const result = asRegisteredFrameDocument(await deps.api(`/projects/${projectId}/frame/register`, 'POST', {
        expected_revision: deps.revision(),
        asset_id: asset.asset_id,
        rotation_deg: values.slice(0, 3),
        translation_mm: values.slice(3),
        reference_id: referenceId,
        user_confirmed: true,
      }));
      deps.updateRevision(result['revision']);
      deps.clearDraft();
      deps.clearViewer();
      renderFrame(result);
      deps.report(() => deps.translate('app.module.model.alignment.saved'));
    });
  }

  return { load, register };
}
