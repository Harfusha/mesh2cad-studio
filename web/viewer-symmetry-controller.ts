(() => {
type Point3 = [number, number, number];
type Mode = 'MIRROR_PLANE' | 'MIRROR_CROSS' | 'ROTATIONAL_AXIS';

interface SymmetryResult {
  mode: Mode;
  deviationMm: (number | null)[];
  measuredCount: number;
  unknownCount: number;
  legend: { unit: 'mm'; minMm: number | null; maxMm: number | null };
}

interface SymmetryHeatmap {
  groups: Point3[][];
  result: SymmetryResult;
}

interface Dependencies {
  modeSelect: HTMLSelectElement | null;
  legend: HTMLElement | null;
  getPoints(): Point3[];
  getUnits(): string;
  getSamplingResolution(): number | null;
  setHeatmap(value: SymmetryHeatmap | null): void;
  setEnabled(value: boolean): void;
  build(points: Point3[], options: unknown): unknown;
  localizedError(message: () => string): Error;
  translate(key: string, values?: Record<string, string | number>): string;
  bindText(element: Element | null, render: () => string): unknown;
  draw(): void;
}

interface Controller {
  set(options: unknown): void;
  clear(): void;
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function readResult(value: unknown, pointCount: number): SymmetryResult | null {
  const record = asRecord(value);
  const mode = record['mode'];
  const deviations = record['deviationMm'];
  const legend = asRecord(record['legend']);
  const min = legend['minMm'];
  const max = legend['maxMm'];
  if ((mode !== 'MIRROR_PLANE' && mode !== 'MIRROR_CROSS' && mode !== 'ROTATIONAL_AXIS')
    || !Array.isArray(deviations) || deviations.length !== pointCount
    || !deviations.every(item => item === null || (typeof item === 'number' && Number.isFinite(item) && item >= 0))
    || !Number.isSafeInteger(record['measuredCount']) || !Number.isSafeInteger(record['unknownCount'])
    || legend['unit'] !== 'mm'
    || !(min === null || (typeof min === 'number' && Number.isFinite(min)))
    || !(max === null || (typeof max === 'number' && Number.isFinite(max)))) return null;
  return value as SymmetryResult;
}

function create(dependencies: Dependencies): Controller {
  const { modeSelect, legend } = dependencies;
  return {
    set(options: unknown): void {
      const resolution = dependencies.getSamplingResolution();
      if (dependencies.getUnits() !== 'mm' || resolution === null || !Number.isFinite(resolution) || resolution <= 0) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setSymmetryHeatmap.a.symmetry.map.requires.confirmed.mm.scale.and'));
      }
      const scanPoints = dependencies.getPoints();
      const result = readResult(dependencies.build(scanPoints, {
        ...asRecord(options), scaleMmPerUnit: 1, samplingResolutionMm: resolution,
      }), scanPoints.length);
      if (!result) throw new TypeError('Symmetry heatmap returned invalid result');
      const maximum = result.legend.maxMm || 0;
      const groups: Point3[][] = Array.from({ length: 6 }, () => []);
      result.deviationMm.forEach((value, index) => {
        const point = scanPoints[index];
        if (!point) throw new TypeError('Symmetry heatmap omitted a scan point');
        const group = value === null ? 5 : maximum === 0 ? 0 : Math.min(4, Math.floor(value / maximum * 5));
        groups[group]!.push(point);
      });
      dependencies.setHeatmap({ groups, result });
      dependencies.setEnabled(true);
      if (modeSelect) {
        modeSelect.querySelector('option[value="symmetry"]')?.removeAttribute('disabled');
        modeSelect.value = 'symmetry';
      }
      if (legend) {
        legend.hidden = false;
        dependencies.bindText(legend, () => dependencies.translate(
          'viewer.setSymmetryHeatmap.symmetry.mm.to.gray.unknown.compared.unknown', {
            p1: result.legend.minMm?.toFixed(3) ?? '—', p2: result.legend.maxMm?.toFixed(3) ?? '—',
            p3: result.measuredCount, p4: result.unknownCount,
          },
        ));
      }
      dependencies.draw();
    },
    clear(): void {
      dependencies.setHeatmap(null);
      dependencies.setEnabled(false);
      if (modeSelect) {
        modeSelect.value = 'scan';
        modeSelect.querySelector('option[value="symmetry"]')?.setAttribute('disabled', '');
      }
      if (legend) {
        legend.hidden = true;
        dependencies.bindText(legend, () => '');
      }
      dependencies.draw();
    },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerSymmetryController?: { create: typeof create } };
root.Scan2CADViewerSymmetryController = { create };
})();
