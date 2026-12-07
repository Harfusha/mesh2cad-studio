export interface FixtureScanUploadDependencies {
  projectId(): string | undefined;
  file(): Pick<File, 'name' | 'arrayBuffer'> | null;
  revision(): number;
  partId(): string;
  selectedAssetId(): string;
  upload(path: string, body: ArrayBuffer): Promise<unknown>;
  updateRevision(revision: number): void;
  refreshAssets(): Promise<void>;
  selectFixture(assetId: string): void;
  selectPart(assetId: string): void;
  selectAsset(assetId: string): void;
  reportSaved(): void;
  missingInputError(): Error;
}

interface FixtureScanUploadReceipt {
  revision: number;
  asset_id: string;
}

function parseReceipt(value: unknown): FixtureScanUploadReceipt | null {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  if (!Number.isSafeInteger(record['revision']) || (record['revision'] as number) < 0
    || typeof record['asset_id'] !== 'string' || record['asset_id'].length === 0) return null;
  return { revision: record['revision'] as number, asset_id: record['asset_id'] };
}

export function createFixtureScanUpload(deps: FixtureScanUploadDependencies): () => Promise<void> {
  return async () => {
    const projectId = deps.projectId();
    const file = deps.file();
    if (!projectId || !file) throw deps.missingInputError();
    const partId = deps.partId();
    const selectedAssetId = deps.selectedAssetId();
    const rawResult = await deps.upload(
      `/projects/${projectId}/upload?expected_revision=${deps.revision()}&filename=${encodeURIComponent(file.name)}`,
      await file.arrayBuffer(),
    );
    const result = parseReceipt(rawResult);
    if (!result) throw new TypeError('Fixture scan upload returned an invalid receipt.');
    deps.updateRevision(result.revision);
    await deps.refreshAssets();
    deps.selectFixture(result.asset_id);
    deps.selectPart(partId);
    deps.selectAsset(selectedAssetId);
    deps.reportSaved();
  };
}
