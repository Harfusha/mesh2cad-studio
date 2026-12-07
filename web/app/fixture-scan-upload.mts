export interface FixtureScanUploadDependencies {
  projectId(): string | undefined;
  file(): Pick<File, 'name' | 'arrayBuffer'> | null;
  revision(): number;
  partId(): string;
  selectedAssetId(): string;
  upload(path: string, body: ArrayBuffer): Promise<{ revision: number; asset_id: string }>;
  updateRevision(revision: number): void;
  refreshAssets(): Promise<void>;
  selectFixture(assetId: string): void;
  selectPart(assetId: string): void;
  selectAsset(assetId: string): void;
  reportSaved(): void;
  missingInputError(): Error;
}

export function createFixtureScanUpload(deps: FixtureScanUploadDependencies): () => Promise<void> {
  return async () => {
    const projectId = deps.projectId();
    const file = deps.file();
    if (!projectId || !file) throw deps.missingInputError();
    const partId = deps.partId();
    const selectedAssetId = deps.selectedAssetId();
    const result = await deps.upload(
      `/projects/${projectId}/upload?expected_revision=${deps.revision()}&filename=${encodeURIComponent(file.name)}`,
      await file.arrayBuffer(),
    );
    deps.updateRevision(result.revision);
    await deps.refreshAssets();
    deps.selectFixture(result.asset_id);
    deps.selectPart(partId);
    deps.selectAsset(selectedAssetId);
    deps.reportSaved();
  };
}
