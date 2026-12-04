function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function savedPhotoAssetIds(annotations: readonly unknown[]): string[] {
  const assetIds = new Set<string>();

  for (const annotation of annotations) {
    if (!isRecord(annotation)) continue;
    const correspondences = annotation['scan_correspondences'];
    const geometryLink = annotation['geometry_link'];
    if (!Array.isArray(correspondences) || correspondences.length === 0 || !isRecord(geometryLink)) continue;

    const assetId = geometryLink['asset_id'];
    if (typeof assetId === 'string' && assetId.length > 0) assetIds.add(assetId);
  }

  return [...assetIds];
}
