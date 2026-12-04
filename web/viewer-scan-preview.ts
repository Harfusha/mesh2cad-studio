(() => {
  type Point3 = [number, number, number];
  type Badge = 'sampled' | 'original' | 'merged' | 'sampled-k';

  interface ScanPreviewBounds { min: Point3; max: Point3; extents: Point3 }
  interface PreparedPreview {
    points: Point3[];
    bounds: ScanPreviewBounds;
    units: string;
    sourceKind: string;
    samplingResolution: number | null;
    frameId: string | null;
    totalSamples: number;
    representation: string | null;
    originWorkflow: string | null;
    badge: Badge;
    openBoundaryPoints: unknown[] | null;
  }
  interface LocalizationService {
    t(key: string): string;
    localizedError(message: () => string): Error;
  }
  interface Dependencies {
    Scan2CADI18n?: LocalizationService;
    Scan2CADViewerPicking?: { validatePointCloud(value: unknown, maximum: number): Point3[] };
    Scan2CADViewerScanPreview?: { prepare(value: unknown): PreparedPreview };
  }

  const root = globalThis as typeof globalThis & Dependencies;
  const localization = root.Scan2CADI18n;
  const picking = root.Scan2CADViewerPicking;
  if (!localization || !picking) throw new Error('Scan2CAD preview dependencies must load first.');
  const { t, localizedError } = localization;
  const { validatePointCloud } = picking;

  function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
  }

  function isPoint3(value: unknown): value is Point3 {
    return Array.isArray(value) && value.length === 3
      && value.every(component => typeof component === 'number' && Number.isFinite(component));
  }

  function readBounds(value: unknown): ScanPreviewBounds | null {
    if (!isRecord(value)) return null;
    const min = value['min'];
    const max = value['max'];
    const extents = value['extents'];
    if (!isPoint3(min) || !isPoint3(max) || !isPoint3(extents)) return null;
    if (min.some((coordinate, index) => coordinate > max[index]! || extents[index]! < 0)) return null;
    return { min, max, extents };
  }

  function invalidPreview(): never {
    throw localizedError(() => t('viewer.setPreview.invalid.preview.proposal'));
  }

  function prepare(value: unknown): PreparedPreview {
    if (!isRecord(value) || value['status'] !== 'PREVIEW_ONLY'
      || !Array.isArray(value['display_points']) || value['display_points'].length > 5000) invalidPreview();
    const bounds = readBounds(value['bounds']);
    const units = value['units'];
    const rawTotalSamples = value['total_sampled_surface_points'];
    if (!bounds || typeof units !== 'string' || (rawTotalSamples !== undefined
      && (typeof rawTotalSamples !== 'number' || !Number.isSafeInteger(rawTotalSamples) || rawTotalSamples < 0))) invalidPreview();

    let points: Point3[];
    try {
      points = validatePointCloud(value['display_points'], 5000);
    } catch {
      throw localizedError(() => t('viewer.setPreview.invalid.3d.points'));
    }
    const totalSamples = typeof rawTotalSamples === 'number' ? rawTotalSamples : points.length;

    const sourceKind = typeof value['source_kind'] === 'string' ? value['source_kind'] : 'SCAN_POINT_CLOUD';
    const representation = typeof value['representation'] === 'string' ? value['representation'] : null;
    const originWorkflow = typeof value['origin_workflow'] === 'string' ? value['origin_workflow'] : null;
    const badge: Badge = representation === 'RAW' || sourceKind === 'ORIGINAL_RAW'
      || (typeof rawTotalSamples === 'number' && totalSamples > 0 && points.length >= totalSamples)
      ? 'original'
      : sourceKind === 'MERGED_MULTISCAN' || representation === 'MERGED_MULTISCAN'
        || (representation === 'SAMPLED_POINT_CLOUD' && originWorkflow === 'MULTISCAN')
        ? 'merged'
        : totalSamples > points.length ? 'sampled-k' : 'sampled';
    const openBoundary = value['open_boundary'];
    const openBoundaryPoints = isRecord(openBoundary) && typeof openBoundary['edge_count'] === 'number'
      && openBoundary['edge_count'] > 0 && Array.isArray(openBoundary['display_points'])
      ? openBoundary['display_points'] : null;

    return {
      points,
      bounds,
      units,
      sourceKind,
      samplingResolution: typeof value['sampling_resolution_mm'] === 'number'
        && Number.isFinite(value['sampling_resolution_mm']) ? value['sampling_resolution_mm'] : null,
      frameId: typeof value['frame_id'] === 'string' ? value['frame_id'] : null,
      totalSamples,
      representation,
      originWorkflow,
      badge,
      openBoundaryPoints,
    };
  }

  root.Scan2CADViewerScanPreview = { prepare };
})();
