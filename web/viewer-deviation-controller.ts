(() => {
type Point3 = [number, number, number];
type Groups = [Point3[], Point3[], Point3[], Point3[], Point3[]];

interface DeviationHeatmap {
  points: Point3[];
  groups: Groups;
  totalCount: number;
  maxDeviationMm: number;
  rawEntries?: { point: Point3; devMm: number; normalized?: number }[];
  activeToleranceMm?: number;
}

interface Dependencies {
  modeSelect: HTMLSelectElement | null;
  legend: HTMLElement | null;
  getHeatmap(): DeviationHeatmap | null;
  setHeatmap(value: DeviationHeatmap | null): void;
  setSymmetryEnabled(value: boolean): void;
  localizedError(message: () => string): Error;
  translate(key: string, values?: Record<string, string | number>): string;
  bindText(element: Element | null, render: () => string): unknown;
  draw(): void;
  rebin(value: DeviationHeatmap, toleranceMm: number): unknown;
}

interface Controller {
  set(data: unknown): void;
  clear(): void;
  setAvailable(available: boolean): void;
  setTolerance(toleranceMm: number): void;
  renderLegend(): void;
}

function isPoint(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
}

function readHeatmap(value: unknown): DeviationHeatmap | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  const points = record['points'];
  const groups = record['groups'];
  if (!Array.isArray(points) || points.length > 5000 || !points.every(isPoint)
    || !Array.isArray(groups) || groups.length !== 5
    || !groups.every(group => Array.isArray(group) && group.length <= 5000 && group.every(isPoint))
    || !Number.isSafeInteger(record['totalCount']) || !Number.isFinite(record['maxDeviationMm'])) return null;
  return value as DeviationHeatmap;
}

function create(dependencies: Dependencies): Controller {
  const { modeSelect, legend } = dependencies;
  function bindLegend(key: string, values: () => Record<string, string | number>): void {
    if (!legend) return;
    legend.hidden = false;
    dependencies.bindText(legend, () => dependencies.translate(key, values()));
  }
  function renderLegend(): void {
    const data = dependencies.getHeatmap();
    if (modeSelect?.value === 'deviation' && data) {
      bindLegend('viewer.setDeviationHeatmap.cad.scan.mm.0.to.sample.approximate.map', () => ({
        p1: data.maxDeviationMm.toFixed(3), p2: data.points.length, p3: data.totalCount,
      }));
    }
  }
  function clear(): void {
    dependencies.setHeatmap(null);
    if (modeSelect) {
      if (modeSelect.value === 'deviation') modeSelect.value = 'scan';
      modeSelect.querySelector('option[value="deviation"]')?.setAttribute('disabled', '');
    }
    if (legend && modeSelect?.value === 'scan') {
      legend.hidden = true;
      dependencies.bindText(legend, () => '');
    }
    dependencies.draw();
  }
  return {
    set(data: unknown): void {
      const heatmap = readHeatmap(data);
      if (!heatmap) throw dependencies.localizedError(() => dependencies.translate('viewer.setDeviationHeatmap.invalid.ply.deviation.map'));
      dependencies.setHeatmap(heatmap);
      modeSelect?.querySelector('option[value="deviation"]')?.removeAttribute('disabled');
      if (modeSelect) modeSelect.value = 'deviation';
      dependencies.setSymmetryEnabled(false);
      bindLegend('viewer.setDeviationHeatmap.cad.scan.mm.0.to.sample.approximate.map', () => ({
        p1: heatmap.maxDeviationMm.toFixed(3), p2: heatmap.points.length, p3: heatmap.totalCount,
      }));
      dependencies.draw();
    },
    clear,
    setAvailable(available: boolean): void {
      clear();
      if (available) modeSelect?.querySelector('option[value="deviation"]')?.removeAttribute('disabled');
    },
    setTolerance(toleranceMm: number): void {
      const current = dependencies.getHeatmap();
      if (!current) return;
      const next = readHeatmap(dependencies.rebin(current, toleranceMm));
      if (!next) return;
      dependencies.setHeatmap(next);
      bindLegend('viewer.setDeviationTolerance.cad.scan.tolerance.mm.green.within.tolerance.red', () => ({
        p1: Number(toleranceMm).toFixed(3), p2: next.points.length,
      }));
      dependencies.draw();
    },
    renderLegend,
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerDeviationController?: { create: typeof create } };
root.Scan2CADViewerDeviationController = { create };
})();
