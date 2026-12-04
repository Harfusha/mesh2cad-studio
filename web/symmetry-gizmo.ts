(() => {
type Point3 = [number, number, number];
type Segment3 = [Point3, Point3];
type CrossDirections = [Point3, Point3];

interface LocalizationService {
  t(key: string): string;
  localizedError(message: () => string): Error;
}

interface SymmetryGizmoApi {
  buildAxisGizmoSegments(origin: unknown, direction: unknown, gizmo: string, radius: number, directions?: unknown): Segment3[];
}

const root = globalThis as typeof globalThis & {
  Scan2CADI18n?: LocalizationService;
  Scan2CADSymmetryGizmo?: SymmetryGizmoApi;
};
const localization = root.Scan2CADI18n;
if (!localization) throw new Error("Scan2CAD localization must load before symmetry gizmo.");
const { t, localizedError } = localization;

function isPoint3(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3
    && value.every((coordinate: unknown) => typeof coordinate === "number" && Number.isFinite(coordinate));
}

function cross(a: Point3, b: Point3): Point3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function normalize(vector: unknown): Point3 {
  if (!isPoint3(vector)) throw localizedError(() => t("symmetry.gizmo.normalize.the.axis.direction.must.be.nonzero"));
  const length = Math.hypot(...vector);
  if (!Number.isFinite(length) || length === 0) {
    throw localizedError(() => t("symmetry.gizmo.normalize.the.axis.direction.must.be.nonzero"));
  }
  return vector.map(value => value / length) as Point3;
}

function isCrossDirections(value: unknown): value is CrossDirections {
  return Array.isArray(value) && value.length === 2 && value.every(isPoint3);
}

function subtractScaled(origin: Point3, direction: Point3, radius: number): Point3 {
  return origin.map((value, index) => value - direction[index]! * radius) as Point3;
}

function addScaled(origin: Point3, direction: Point3, radius: number): Point3 {
  return origin.map((value, index) => value + direction[index]! * radius) as Point3;
}

function buildAxisGizmoSegments(
  origin: unknown,
  direction: unknown,
  gizmo: string,
  radius: number,
  directions: unknown = null,
): Segment3[] {
  if (!isPoint3(origin)) {
    throw localizedError(() => t("symmetry.gizmo.buildAxisGizmoSegments.the.axis.center.needs.three.finite.coordinates"));
  }
  if (!Number.isFinite(radius) || radius <= 0) {
    throw localizedError(() => t("symmetry.gizmo.buildAxisGizmoSegments.the.axis.size.must.be.positive"));
  }
  const axis = normalize(direction);
  if (gizmo === "line") return [[subtractScaled(origin, axis, radius), addScaled(origin, axis, radius)]];
  if (gizmo !== "cross") throw localizedError(() => t("symmetry.gizmo.buildAxisGizmoSegments.unknown.axis.type"));

  const helper: Point3 = Math.abs(axis[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
  let first = normalize(cross(axis, helper));
  let second = normalize(cross(axis, first));
  if (directions !== null) {
    if (!isCrossDirections(directions)) {
      throw localizedError(() => t("symmetry.gizmo.buildAxisGizmoSegments.a.cross.needs.two.finite.directions"));
    }
    [first, second] = directions.map(normalize) as CrossDirections;
    const dot = (a: Point3, b: Point3): number => a.reduce((sum, value, index) => sum + value * b[index]!, 0);
    if (Math.abs(dot(first, second)) > 1e-6 || Math.abs(dot(first, axis)) > 1e-6 || Math.abs(dot(second, axis)) > 1e-6) {
      throw localizedError(() => t("symmetry.gizmo.buildAxisGizmoSegments.cross.directions.must.be.perpendicular"));
    }
  }
  return [first, second].map(vector => [subtractScaled(origin, vector, radius), addScaled(origin, vector, radius)]);
}

root.Scan2CADSymmetryGizmo = { buildAxisGizmoSegments };
})();
