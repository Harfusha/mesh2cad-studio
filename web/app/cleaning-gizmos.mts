type Point3 = [number, number, number];
type GizmoSpec = {
  origin: Point3;
  direction: Point3;
  gizmo: 'line' | 'cross';
  directions?: readonly [Point3, Point3];
  label?: () => string;
  description?: () => string;
};
interface ManualCutData { active: boolean; fields: readonly string[] }
interface AxisEdit {
  base: Point3 | null;
  direction: Point3 | null;
  normals: Point3[] | null;
  mode: string;
  translation: Point3;
  rotation: Point3;
  gizmo: string;
}
export interface GizmoDependencies {
  translate(key: string, values?: Record<string, number | string>): string;
  formatVector(vector: Point3): string;
  getManualCut(): ManualCutData;
  clearAxisGizmo(): void;
  setAxisGizmo(spec: GizmoSpec, onMove: (origin: Point3) => void): void;
  setManualCutOrigin(values: [string, string, string]): void;
  markManualChanged(): void;
  updateManual(): void;
  getAxisEdit(): AxisEdit;
  rotateVector(vector: Point3, angles: Point3): Point3;
  setAxisTranslation(values: [string, string, string]): void;
  markAxisChanged(): void;
  bindAxisCenter(message: () => string): void;
}
export interface CleaningGizmoController {
  updateManual(): void;
  updateAxis(): void;
}

function isFinitePoint3(value: unknown): value is Point3 {
    return Array.isArray(value) && value.length === 3
      && value.every(component => typeof component === 'number' && Number.isFinite(component));
  }

export function createCleaningGizmoController(dependencies: GizmoDependencies): CleaningGizmoController {
    function updateManual(): void {
      const manual = dependencies.getManualCut();
      if (!manual.active) return;
      if (manual.fields.length !== 6 || manual.fields.some(value => value.trim() === '')) {
        dependencies.clearAxisGizmo();
        return;
      }
      const values = manual.fields.map(Number);
      const origin: Point3 = [values[0]!, values[1]!, values[2]!];
      const normal: Point3 = [values[3]!, values[4]!, values[5]!];
      const normSquared = normal.reduce((sum, value) => sum + value * value, 0);
      if (!values.every(Number.isFinite) || normSquared < 1e-18) {
        dependencies.clearAxisGizmo();
        return;
      }
      dependencies.setAxisGizmo({
        origin,
        direction: normal,
        gizmo: 'cross',
        label: () => dependencies.translate('app.updateManualCutGizmo.drag.the.removal.boundary'),
        description: () => dependencies.translate('app.updateManualCutGizmo.adjustable.removal.boundary.in.the.scan.preview'),
      }, moved => {
        if (!isFinitePoint3(moved)) return;
        const distance = moved.reduce((sum, value, index) => sum + (value - origin[index]!) * normal[index]!, 0) / normSquared;
        dependencies.setManualCutOrigin(normal.map((value, index) => (origin[index]! + distance * value).toFixed(4)) as [string, string, string]);
        dependencies.markManualChanged();
        dependencies.updateManual();
      });
    }

    function updateAxis(): void {
      const axis = dependencies.getAxisEdit();
      if (!axis.base || !axis.direction || (axis.mode !== 'ROTATIONAL_AXIS' && axis.mode !== 'MIRROR_CROSS')) return;
      if (!isFinitePoint3(axis.base) || !isFinitePoint3(axis.direction)
        || !isFinitePoint3(axis.translation) || !isFinitePoint3(axis.rotation)) {
        dependencies.clearAxisGizmo();
        return;
      }
      const origin: Point3 = axis.base.map((value, index) => value + axis.translation[index]!) as Point3;
      const direction = dependencies.rotateVector(axis.direction, axis.rotation);
      let directions: readonly [Point3, Point3] | undefined;
      if (axis.mode === 'MIRROR_CROSS') {
        const normals = axis.normals;
        if (!normals || normals.length !== 2) {
          dependencies.clearAxisGizmo();
          return;
        }
        const [first, second] = normals;
        if (!first || !second) {
          dependencies.clearAxisGizmo();
          return;
        }
        directions = [
          dependencies.rotateVector(first, axis.rotation),
          dependencies.rotateVector(second, axis.rotation),
        ];
      }
      const gizmo = axis.mode === 'MIRROR_CROSS' ? 'cross'
        : axis.gizmo === 'line' || axis.gizmo === 'cross' ? axis.gizmo : null;
      if (!gizmo) {
        dependencies.clearAxisGizmo();
        return;
      }
      dependencies.setAxisGizmo({
        origin,
        direction,
        gizmo,
        ...(directions ? { directions } : {}),
      }, moved => {
        if (!isFinitePoint3(moved)) return;
        dependencies.markAxisChanged();
        dependencies.setAxisTranslation(moved.map((value, index) => (value - axis.base![index]!).toFixed(4)) as [string, string, string]);
        dependencies.bindAxisCenter(() => dependencies.translate(
          'app.updateAxisGizmoPreview.axis.center.dragging.adjusts.the.proposal.recalculate.before',
          { p1: dependencies.formatVector(moved) },
        ));
      });
    }

    return { updateManual, updateAxis };
}
