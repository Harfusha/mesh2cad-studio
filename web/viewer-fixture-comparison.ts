(() => {
type Point3 = [number, number, number];

interface FixtureComparison {
  before: Point3[];
  beforeOverlay: Point3[];
  beforeUncertainty: Point3[];
  after: Point3[];
  afterOverlay: Point3[];
  isMirror: boolean;
}

interface Dependencies {
  getScanPoints(): Point3[];
  getProposalPoints(): Point3[];
  getUncertaintyPoints(): Point3[];
  setScanPoints(points: Point3[]): void;
  setProposalPoints(points: Point3[]): void;
  setUncertaintyPoints(points: Point3[]): void;
  clearSelection(): void;
  uploadBuffers(): void;
  statusElement: Element | null;
  localizedError(message: () => string): Error;
  translate(key: string, values?: Record<string, string | number>): string;
  bindText(element: Element | null, render: () => string): unknown;
  draw(): void;
}

interface Controller {
  set(data: unknown): void;
  show(mode: unknown): boolean;
  clear(): void;
  has(): boolean;
}

function isPoint(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3
    && value.every(item => typeof item === 'number' && Number.isFinite(item));
}

function isPointList(value: unknown, requireNonEmpty = false): value is Point3[] {
  return Array.isArray(value) && value.length <= 5000 && (!requireNonEmpty || value.length > 0) && value.every(isPoint);
}

function copy(points: Point3[]): Point3[] {
  return points.map(point => [...point]);
}

function create(dependencies: Dependencies): Controller {
  let comparison: FixtureComparison | null = null;
  return {
    set(value: unknown): void {
      const data = typeof value === 'object' && value !== null && !Array.isArray(value)
        ? value as Record<string, unknown> : {};
      const displayPoints = data['display_points'];
      const boundaryPreview = data['new_boundary_preview'];
      const addedPreview = data['added_preview'];
      if (!isPointList(displayPoints, true) || !isPointList(boundaryPreview)
        || (addedPreview !== undefined && !isPointList(addedPreview))) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setFixtureComparison.invalid.face.preview'));
      }
      comparison = {
        before: copy(dependencies.getScanPoints()),
        beforeOverlay: copy(dependencies.getProposalPoints()),
        beforeUncertainty: copy(dependencies.getUncertaintyPoints()),
        after: copy(displayPoints),
        afterOverlay: copy(addedPreview || boundaryPreview),
        isMirror: Array.isArray(addedPreview),
      };
    },
    show(mode: unknown): boolean {
      const current = comparison;
      if (!current || (mode !== 'before' && mode !== 'after')) return false;
      const scan = copy(current[mode]);
      const proposal = copy(current[mode === 'before' ? 'beforeOverlay' : 'afterOverlay']);
      const uncertainty = mode === 'before' ? copy(current.beforeUncertainty) : [];
      dependencies.setScanPoints(scan);
      dependencies.setProposalPoints(proposal);
      dependencies.setUncertaintyPoints(uncertainty);
      dependencies.clearSelection();
      dependencies.uploadBuffers();
      dependencies.bindText(dependencies.statusElement, () => mode === 'before'
        ? dependencies.translate('viewer.showFixtureComparison.before.editing.scan.in.blue.proposed.change.in', {
          p1: uncertainty.length ? dependencies.translate('viewer.showFixtureComparison.the.uncertain.boundary.is.yellow') : '',
        })
        : current.isMirror
          ? dependencies.translate('viewer.showFixtureComparison.possible.result.scan.in.blue.estimated.added.faces')
          : dependencies.translate('viewer.showFixtureComparison.possible.result.sampled.remaining.faces.in.blue.new'));
      dependencies.draw();
      return true;
    },
    clear(): void { comparison = null; },
    has(): boolean { return comparison !== null; },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerFixtureComparison?: { create: typeof create } };
root.Scan2CADViewerFixtureComparison = { create };
})();
