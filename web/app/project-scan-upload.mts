interface UploadFile {
  name: string;
  slice(): Blob;
}

interface UploadedScan {
  asset_id: string;
  revision: number;
  sha256: string;
  point_count: number;
}

interface ProjectScanUploadDependencies {
  projectId(): string | null | undefined;
  projectGeneration(): number;
  file(): UploadFile | null | undefined;
  revision(): number;
  updateRevision(revision: number): void;
  api(path: string, method: 'POST', body: Blob, binary: true): Promise<unknown>;
  refreshAssets(): Promise<unknown>;
  setSelectedAssetId(assetId: string): void;
  selectAsset(asset: { asset_id: string; sha256: string; original_name: string; calibrated: false }): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  localizedError(render: () => string): Error;
  invalidResponse(): Error;
}

function parseUploadedScan(value: unknown): UploadedScan | null {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  return typeof record['asset_id'] === 'string' && record['asset_id'].length > 0
    && typeof record['revision'] === 'number' && Number.isSafeInteger(record['revision']) && record['revision'] >= 0
    && typeof record['sha256'] === 'string' && /^[a-f0-9]{64}$/.test(record['sha256'])
    && typeof record['point_count'] === 'number' && Number.isSafeInteger(record['point_count'])
    && record['point_count'] >= 1 && record['point_count'] <= 100_000_000
    ? {
      asset_id: record['asset_id'],
      revision: record['revision'],
      sha256: record['sha256'],
      point_count: record['point_count'],
    }
    : null;
}

export function createProjectScanUpload(dependencies: ProjectScanUploadDependencies) {
  async function upload(): Promise<void> {
    const file = dependencies.file();
    if (!file) throw dependencies.localizedError(() => dependencies.translate('copy.choose.a.scan'));
    const projectId = dependencies.projectId();
    if (!projectId) throw dependencies.localizedError(() => dependencies.translate('app.revision.create.or.open.a.project'));
    const generation = dependencies.projectGeneration();
    const isCurrent = () => dependencies.projectId() === projectId
      && dependencies.projectGeneration() === generation;
    const expectedRevision = dependencies.revision();
    if (!Number.isSafeInteger(expectedRevision) || expectedRevision < 0) throw dependencies.invalidResponse();

    const result = parseUploadedScan(await dependencies.api(
      `/projects/${projectId}/upload?expected_revision=${expectedRevision}&filename=${encodeURIComponent(file.name)}`,
      'POST',
      file.slice(),
      true,
    ));
    if (!result) throw dependencies.invalidResponse();
    if (!isCurrent()) return;
    dependencies.updateRevision(result.revision);
    await dependencies.refreshAssets();
    if (!isCurrent()) return;
    dependencies.setSelectedAssetId(result.asset_id);
    dependencies.selectAsset({
      asset_id: result.asset_id,
      sha256: result.sha256,
      original_name: file.name,
      calibrated: false,
    });
    dependencies.report(() => dependencies.translate('app.module.original.scan.saved.without.modification.sample.count')
      + result.point_count);
  }

  return { upload };
}
