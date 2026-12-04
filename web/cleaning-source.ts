(() => {
interface CleaningSourceApi {
  isOriginalRawAsset(asset: unknown): boolean;
}

const root = globalThis as typeof globalThis & { Scan2CadCleaningSource?: CleaningSourceApi };

function isOriginalRawAsset(asset: unknown): boolean {
  if (typeof asset !== "object" || asset === null) return false;
  const candidate = asset as { asset_id?: unknown; source_kind?: unknown };
  return typeof candidate.asset_id === "string"
    && candidate.asset_id.trim().length > 0
    && candidate.source_kind === "SCAN";
}

root.Scan2CadCleaningSource = { isOriginalRawAsset };
})();
