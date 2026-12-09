interface CalibrationResult {
  status: 'USER_CONFIRMED';
  method: 'WEIGHTED_MULTI_DISTANCE_V1';
  revision: number;
  scale_mm_per_source_unit: number;
  [field: string]: unknown;
}

interface CalibrationActionsDependencies {
  projectId(): string | null | undefined;
  projectGeneration(): number;
  assetId(): string | null | undefined;
  value(id: string): string;
  confirmed(id: 'cal-confirm' | 'cal-multi-confirm'): boolean;
  clearConfirmation(id: 'cal-confirm' | 'cal-multi-confirm'): void;
  revision(): number;
  updateRevision(revision: number): void;
  markAssetCalibrated(assetId: string): void;
  invalidateSymmetry(assetId: string): void;
  refreshControls(): void;
  refreshReferencePhotos(): Promise<unknown>;
  api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown>;
  bindReport(render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function parseRevision(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

function invalidCalibrationResponse(): TypeError {
  return new TypeError('Calibration response is invalid.');
}

export function createCalibrationActions(dependencies: CalibrationActionsDependencies) {
  const { projectId, assetId, value, revision, updateRevision, api, bindReport, translate, report, localizedError } = dependencies;

  async function calibrate(): Promise<void> {
    const selectedProjectId = projectId();
    const selectedAssetId = assetId();
    const generation = dependencies.projectGeneration();
    if (!selectedProjectId || !selectedAssetId) throw localizedError(() => translate('copy.choose.a.scan'));
    const isCurrent = () => projectId() === selectedProjectId
      && assetId() === selectedAssetId && dependencies.projectGeneration() === generation;
    if (!dependencies.confirmed('cal-confirm')) {
      throw localizedError(() => translate('app.module.scale.requires.explicit.confirmation'));
    }
    const scale = Number(value('scale'));
    if (!Number.isFinite(scale) || scale <= 0) throw localizedError(() => translate('app.module.invalid.scale'));
    const response = record(await api(`/projects/${selectedProjectId}/calibrate`, 'POST', {
      expected_revision: revision(),
      asset_id: selectedAssetId,
      scale_mm_per_source_unit: scale,
      reference_id: value('reference').trim(),
      user_confirmed: true,
    }));
    const nextRevision = parseRevision(response?.['revision']);
    if (!response || response['status'] !== 'USER_CONFIRMED' || nextRevision === null) {
      throw invalidCalibrationResponse();
    }
    if (!isCurrent()) return;
    updateRevision(nextRevision);
    dependencies.invalidateSymmetry(selectedAssetId);
    dependencies.markAssetCalibrated(selectedAssetId);
    dependencies.clearConfirmation('cal-confirm');
    dependencies.refreshControls();
    await dependencies.refreshReferencePhotos();
    if (!isCurrent()) return;
    report(() => translate('app.module.scale.confirmed.the.original.scan.is.unchanged'));
  }

  async function calibrateMultiple(): Promise<void> {
    const selectedProjectId = projectId();
    const selectedAssetId = assetId();
    const generation = dependencies.projectGeneration();
    if (!selectedProjectId || !selectedAssetId || !dependencies.confirmed('cal-multi-confirm')) {
      throw localizedError(() => translate('app.module.confirm.the.measurements.and.uncertainty.of.each.reference'));
    }
    const isCurrent = () => projectId() === selectedProjectId
      && assetId() === selectedAssetId && dependencies.projectGeneration() === generation;
    const lines = value('calibration-references').trim().split(/\r?\n/).filter(line => line.trim());
    if (lines.length < 3 || lines.length > 12) {
      throw localizedError(() => translate('app.module.between.3.and.12.measured.references.are.required'));
    }
    const references = lines.map((line, index) => {
      const parts = line.split(',').map(part => part.trim());
      const reference_id = parts[0];
      if (parts.length !== 4 || !reference_id) {
        throw localizedError(() => translate('app.module.row') + (index + 1) + translate('app.module.expected.id.d.scan.d.mm.sigma.mm'));
      }
      const scan_distance = Number(parts[1]);
      const physical_distance_mm = Number(parts[2]);
      const sigma_mm = Number(parts[3]);
      if ([scan_distance, physical_distance_mm, sigma_mm].some(number => !Number.isFinite(number) || number <= 0)) {
        throw localizedError(() => translate('app.module.invalid.distance.or.sigma.on.row') + (index + 1));
      }
      return { reference_id, scan_distance, physical_distance_mm, sigma_mm };
    });
    const response = record(await api(`/projects/${selectedProjectId}/calibrate/references`, 'POST', {
      expected_revision: revision(),
      asset_id: selectedAssetId,
      reference_id: value('reference').trim(),
      references,
      user_confirmed: true,
    }));
    const nextRevision = parseRevision(response?.['revision']);
    const nextScale = response?.['scale_mm_per_source_unit'];
    const status = response?.['status'];
    const method = response?.['method'];
    if (status !== 'USER_CONFIRMED' || method !== 'WEIGHTED_MULTI_DISTANCE_V1'
      || nextRevision === null || typeof nextScale !== 'number' || !Number.isFinite(nextScale) || nextScale <= 0) {
      throw invalidCalibrationResponse();
    }
    const result: CalibrationResult = {
      ...response, status, method, revision: nextRevision, scale_mm_per_source_unit: nextScale,
    };
    if (!isCurrent()) return;
    updateRevision(nextRevision);
    dependencies.invalidateSymmetry(selectedAssetId);
    dependencies.markAssetCalibrated(selectedAssetId);
    dependencies.clearConfirmation('cal-multi-confirm');
    bindReport(() => JSON.stringify(result, null, 2));
    dependencies.refreshControls();
    await dependencies.refreshReferencePhotos();
    if (!isCurrent()) return;
    report(() => translate('app.module.multiple.references.confirmed.scale')
      + result.scale_mm_per_source_unit + translate('app.module.mm.unit.uncertainty.is.based.only.on.the'));
  }

  async function load(): Promise<void> {
    const selectedProjectId = projectId();
    const selectedAssetId = assetId();
    const generation = dependencies.projectGeneration();
    if (!selectedProjectId || !selectedAssetId) throw localizedError(() => translate('copy.choose.a.scan'));
    const result = await api(`/projects/${selectedProjectId}/calibration/${selectedAssetId}`);
    if (projectId() !== selectedProjectId || assetId() !== selectedAssetId || dependencies.projectGeneration() !== generation) return;
    bindReport(() => JSON.stringify(result, null, 2));
    report(() => translate('app.module.saved.calibration.evidence.loaded'));
  }

  return { calibrate, calibrateMultiple, load };
}
