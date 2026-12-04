(() => {
type Point3 = [number, number, number];
type Axis = { origin: Point3; direction: Point3; gizmo: 'line' | 'cross'; directions: [Point3, Point3] | null };

interface Dependencies {
  hasSymmetryHeatmap(): boolean;
  clearSymmetryHeatmap(): void;
  setAxisGizmo(axis: Axis, onMove: ((origin: Point3[]) => void) | null): void;
  axisHandle: Element | null;
  axisOverlay: Element | null;
  localizedError(message: () => string): Error;
  translate(key: string): string;
  bindAttribute(element: Element | null, name: string, render: () => unknown): unknown;
  draw(): void;
}

interface Controller { set(data: unknown, onMove: unknown): void }

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isPoint(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3
    && value.every(item => typeof item === 'number' && Number.isFinite(item));
}

function copyPoint(point: Point3): Point3 { return [...point]; }

function create(dependencies: Dependencies): Controller {
  return {
    set(value: unknown, move: unknown): void {
      const data = isRecord(value) ? value : {};
      const origin = data['origin'];
      const direction = data['direction'];
      const gizmo = data['gizmo'];
      if (!isPoint(origin) || !isPoint(direction) || (gizmo !== 'line' && gizmo !== 'cross')) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setAxisGizmo.invalid.symmetry.axis'));
      }
      const directionsValue = data['directions'];
      if (directionsValue !== undefined && (!Array.isArray(directionsValue) || directionsValue.length !== 2
        || !directionsValue.every(isPoint))) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setAxisGizmo.invalid.cross.directions'));
      }
      if (dependencies.hasSymmetryHeatmap()) dependencies.clearSymmetryHeatmap();
      const directions = directionsValue as [Point3, Point3] | undefined;
      const axis: Axis = {
        origin: copyPoint(origin), direction: copyPoint(direction), gizmo,
        directions: directions ? [copyPoint(directions[0]), copyPoint(directions[1])] : null,
      };
      const onMove = typeof move === 'function' ? move as (origin: Point3[]) => void : null;
      dependencies.setAxisGizmo(axis, onMove);
      dependencies.bindAttribute(dependencies.axisHandle, 'aria-label', () => data['label'] || dependencies.translate('viewer.setAxisGizmo.drag.the.symmetry.axis.center'));
      dependencies.bindAttribute(dependencies.axisOverlay, 'aria-label', () => data['description'] || dependencies.translate('viewer.setAxisGizmo.adjustable.symmetry.axis.in.the.scan.preview'));
      dependencies.draw();
    },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerAxisGizmo?: { create: typeof create } };
root.Scan2CADViewerAxisGizmo = { create };
})();
