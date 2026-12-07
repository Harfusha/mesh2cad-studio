type Point3 = [number, number, number];

interface SymmetryAxis {
  origin: Point3;
  direction: Point3;
  directions: [Point3, Point3] | null;
}

interface SymmetryViewer {
  scanUnits: string;
  scanSamplingResolution: number | null;
  symmetryAxis: SymmetryAxis | null;
  setSymmetryHeatmap(value: SymmetryHeatmapOptions): void;
}

interface SymmetryHeatmapOptions {
  mode: string;
  exclusions: readonly unknown[];
  plane?: { point: unknown; normal: unknown };
  cross?: { origin: Point3; normals: [Point3, Point3] };
  axis?: { origin: Point3; direction: Point3 };
}

export type SymmetryMapError =
  | 'app.confirmSymmetryMap.confirm.scale.in.mm.and.load.a.scan'
  | 'app.confirmSymmetryMap.the.symmetry.cross.is.not.ready'
  | 'app.confirmSymmetryMap.the.symmetry.axis.is.not.ready'
  | 'app.confirmSymmetryMap.the.symmetry.map.could.not.be.created';

export function confirmSymmetryHeatmap(
  workflow: { kind: string } | null,
  viewer: SymmetryViewer | null | undefined,
  exclusions: readonly unknown[],
  plane: { point: unknown; normal: unknown },
): SymmetryMapError | string | null {
  try {
    if (!workflow || !viewer || viewer.scanUnits !== 'mm' || !Number.isFinite(viewer.scanSamplingResolution)) {
      return 'app.confirmSymmetryMap.confirm.scale.in.mm.and.load.a.scan';
    }

    const options: SymmetryHeatmapOptions = { mode: workflow.kind, exclusions };
    if (workflow.kind === 'MIRROR_PLANE') {
      options.plane = plane;
    } else if (workflow.kind === 'MIRROR_CROSS') {
      const axis = viewer.symmetryAxis;
      if (!axis?.directions) return 'app.confirmSymmetryMap.the.symmetry.cross.is.not.ready';
      options.cross = { origin: axis.origin, normals: axis.directions };
    } else if (workflow.kind === 'ROTATIONAL_AXIS') {
      const axis = viewer.symmetryAxis;
      if (!axis) return 'app.confirmSymmetryMap.the.symmetry.axis.is.not.ready';
      options.axis = { origin: axis.origin, direction: axis.direction };
    }
    viewer.setSymmetryHeatmap(options);
    return null;
  } catch (error) {
    return error instanceof Error && error.message
      ? error.message
      : 'app.confirmSymmetryMap.the.symmetry.map.could.not.be.created';
  }
}

export interface SymmetryMapControls {
  hidden: boolean;
}

export interface SymmetryMapConfirmation {
  checked: boolean;
}

export interface SymmetryMapClearer {
  clearSymmetryHeatmap?(): void;
}

const supportedSymmetryKinds = new Set(['MIRROR_PLANE', 'MIRROR_CROSS', 'ROTATIONAL_AXIS']);

export function resetSymmetryMap(
  confirmation: SymmetryMapConfirmation,
  viewer: SymmetryMapClearer | null | undefined,
): void {
  confirmation.checked = false;
  viewer?.clearSymmetryHeatmap?.();
}

export function configureSymmetryMapControls(
  kind: string | null,
  controls: SymmetryMapControls,
  confirmation: SymmetryMapConfirmation,
  viewer: SymmetryMapClearer | null | undefined,
): void {
  const available = kind !== null && supportedSymmetryKinds.has(kind);
  controls.hidden = !available;
  if (!available) resetSymmetryMap(confirmation, viewer);
}
