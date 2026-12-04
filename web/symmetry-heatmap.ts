(() => {
type Point3 = [number, number, number];
type Mode = "MIRROR_PLANE" | "MIRROR_CROSS" | "ROTATIONAL_AXIS";
type SymmetryOptions = {
  mode: Mode;
  scaleMmPerUnit: number;
  samplingResolutionMm: number;
  exclusions: Exclusion[];
  plane?: { point: Point3; normal: Point3 };
  cross?: { origin: Point3; normals: [Point3, Point3] };
  axis?: { origin: Point3; direction: Point3 };
};
interface Exclusion { center: Point3; radius: number }
interface HeatmapResult {
  mode: Mode;
  deviationMm: (number | null)[];
  measuredCount: number;
  unknownCount: number;
  legend: { unit: "mm"; minMm: number | null; maxMm: number | null };
}
interface SymmetryHeatmapApi {
  buildSymmetryHeatmap(points: unknown, options: unknown): HeatmapResult;
}

const MAX_POINTS = 5000;
const MAX_EXCLUSIONS = 64;
const root = globalThis as typeof globalThis & { Scan2CADSymmetryHeatmap?: SymmetryHeatmapApi };

function fail(code: string): never { throw new Error(`SYMMETRY_HEATMAP_${code}`); }
function isPoint3(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3
    && value.every((coordinate: unknown) => typeof coordinate === "number" && Number.isFinite(coordinate));
}
function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}
function add(a: Point3, b: Point3): Point3 { return a.map((value, i) => value + b[i]!) as Point3; }
function sub(a: Point3, b: Point3): Point3 { return a.map((value, i) => value - b[i]!) as Point3; }
function dot(a: Point3, b: Point3): number { return a.reduce((sum, value, i) => sum + value * b[i]!, 0); }
function cross(a: Point3, b: Point3): Point3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}
function unit(value: unknown): Point3 {
  if (!isPoint3(value)) fail("INVALID_AXIS");
  const length = Math.hypot(...value);
  if (!Number.isFinite(length) || length < 1e-12) fail("INVALID_AXIS");
  return value.map(item => item / length) as Point3;
}
function excluded(point: Point3, exclusions: Exclusion[]): boolean {
  return exclusions.some(region => Math.hypot(...sub(point, region.center)) <= region.radius);
}
function key(point: Point3, cellSize: number): string { return point.map(value => Math.floor(value / cellSize)).join(":"); }
function makeGrid(points: Point3[], indices: number[], cellSize: number): Map<string, number[]> {
  const grid = new Map<string, number[]>();
  for (const index of indices) {
    const cell = key(points[index]!, cellSize);
    const bucket = grid.get(cell);
    if (bucket) bucket.push(index);
    else grid.set(cell, [index]);
  }
  return grid;
}
function nearestWithin(points: Point3[], grid: Map<string, number[]>, query: Point3, cellSize: number, radius: number): number | null {
  // shortcut: matches beyond twice sample spacing stay unknown; upgrade with denser measured sampling.
  const center = query.map(value => Math.floor(value / cellSize));
  let nearest = Infinity;
  for (let x = -1; x <= 1; x++) for (let y = -1; y <= 1; y++) for (let z = -1; z <= 1; z++) {
    const bucket = grid.get(`${center[0]! + x}:${center[1]! + y}:${center[2]! + z}`);
    if (!bucket) continue;
    for (const index of bucket) nearest = Math.min(nearest, Math.hypot(...sub(points[index]!, query)));
  }
  return nearest <= radius ? nearest : null;
}
function reflect(point: Point3, origin: Point3, normal: Point3): Point3 {
  const distance = dot(sub(point, origin), normal);
  return sub(point, normal.map(value => 2 * distance * value) as Point3);
}
function planeValues(points: Point3[], origin: Point3, normal: Point3, usable: boolean[], radius: number): (number | null)[] {
  const positive: number[] = [], negative: number[] = [], values: (number | null)[] = Array(points.length).fill(null);
  for (let index = 0; index < points.length; index++) {
    if (!usable[index]) continue;
    const distance = dot(sub(points[index]!, origin), normal);
    if (Math.abs(distance) <= 1e-9) values[index] = 0;
    else if (distance > 0) positive.push(index);
    else negative.push(index);
  }
  const cellSize = radius;
  const positiveGrid = makeGrid(points, positive, cellSize), negativeGrid = makeGrid(points, negative, cellSize);
  for (const index of positive) {
    const distance = nearestWithin(points, negativeGrid, reflect(points[index]!, origin, normal), cellSize, radius);
    if (distance !== null) values[index] = distance;
  }
  for (const index of negative) {
    const distance = nearestWithin(points, positiveGrid, reflect(points[index]!, origin, normal), cellSize, radius);
    if (distance !== null) values[index] = distance;
  }
  return values;
}
function crossValues(points: Point3[], crossSection: NonNullable<SymmetryOptions["cross"]>, usable: boolean[], radius: number): (number | null)[] {
  const normals = crossSection.normals.map(unit) as [Point3, Point3];
  if (Math.abs(dot(normals[0], normals[1])) > 1e-3) fail("INVALID_AXIS");
  const first = planeValues(points, crossSection.origin, normals[0], usable, radius);
  const second = planeValues(points, crossSection.origin, normals[1], usable, radius);
  return first.map((value, index) => value === null || second[index] === null ? null : Math.max(value, second[index]!));
}
function rotationalValues(points: Point3[], axis: NonNullable<SymmetryOptions["axis"]>, usable: boolean[], radius: number): (number | null)[] {
  const direction = unit(axis.direction);
  const reference: Point3 = Math.abs(direction[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const u = unit(cross(direction, reference)), v = cross(direction, u);
  const local = points.map(point => {
    const offset = sub(point, axis.origin);
    return [dot(offset, u), dot(offset, v), dot(offset, direction)] as Point3;
  });
  const sectors: number[][] = [[], [], [], []];
  for (let index = 0; index < points.length; index++) {
    if (!usable[index]) continue;
    const angle = (Math.atan2(local[index]![1], local[index]![0]) + 2 * Math.PI) % (2 * Math.PI);
    sectors[Math.floor(angle / (Math.PI / 2)) % 4]!.push(index);
  }
  const grids = sectors.map(indices => makeGrid(points, indices, radius));
  const values: (number | null)[] = Array(points.length).fill(null);
  for (let index = 0; index < points.length; index++) {
    if (!usable[index]) continue;
    const [x, y, z] = local[index]!;
    const next = add(axis.origin, add(u.map(value => value * -y) as Point3,
      add(v.map(value => value * x) as Point3, direction.map(value => value * z) as Point3)));
    const previous = add(axis.origin, add(u.map(value => value * y) as Point3,
      add(v.map(value => value * -x) as Point3, direction.map(value => value * z) as Point3)));
    const angle = (Math.atan2(y!, x!) + 2 * Math.PI) % (2 * Math.PI);
    const sector = Math.floor(angle / (Math.PI / 2)) % 4;
    const nextDistance = nearestWithin(points, grids[(sector + 1) % 4]!, next, radius, radius);
    const previousDistance = nearestWithin(points, grids[(sector + 3) % 4]!, previous, radius, radius);
    if (nextDistance !== null && previousDistance !== null) values[index] = Math.max(nextDistance, previousDistance);
  }
  return values;
}
function isExclusion(value: unknown): value is Exclusion {
  const region = asRecord(value);
  return isPoint3(region["center"]) && typeof region["radius"] === "number"
    && Number.isFinite(region["radius"]) && region["radius"] > 0;
}
function buildSymmetryHeatmap(pointsValue: unknown, optionsValue: unknown): HeatmapResult {
  if (!Array.isArray(pointsValue) || pointsValue.length > MAX_POINTS) fail("TOO_MANY_POINTS");
  if (!pointsValue.every(isPoint3)) fail("INVALID_POINTS");
  const points = pointsValue as Point3[];
  const options = asRecord(optionsValue);
  const scaleMmPerUnit = options["scaleMmPerUnit"];
  const samplingResolutionMm = options["samplingResolutionMm"];
  if (typeof scaleMmPerUnit !== "number" || !Number.isFinite(scaleMmPerUnit) || scaleMmPerUnit <= 0) fail("CALIBRATION_REQUIRED");
  if (typeof samplingResolutionMm !== "number" || !Number.isFinite(samplingResolutionMm) || samplingResolutionMm <= 0) fail("RESOLUTION_REQUIRED");
  const exclusionValues = options["exclusions"] ?? [];
  if (!Array.isArray(exclusionValues) || exclusionValues.length > MAX_EXCLUSIONS || !exclusionValues.every(isExclusion)) fail("INVALID_EXCLUSIONS");
  const config = { scaleMmPerUnit, samplingResolutionMm, exclusions: exclusionValues as Exclusion[] };
  const supportRadius = 2 * config.samplingResolutionMm / config.scaleMmPerUnit;
  if (!Number.isFinite(supportRadius) || supportRadius <= 0) fail("INVALID_RESOLUTION");
  const usable = points.map(point => !excluded(point, config.exclusions));
  const mode = options["mode"];
  let typedMode: Mode;
  let values: (number | null)[];
  if (mode === "MIRROR_PLANE") {
    const plane = asRecord(options["plane"]);
    if (!isPoint3(plane["point"])) fail("INVALID_AXIS");
    typedMode = mode;
    values = planeValues(points, plane["point"], unit(plane["normal"]), usable, supportRadius);
  } else if (mode === "MIRROR_CROSS") {
    const crossSection = asRecord(options["cross"]);
    const normals = crossSection["normals"];
    if (!isPoint3(crossSection["origin"]) || !Array.isArray(normals) || normals.length !== 2
      || !normals.every(isPoint3)) fail("INVALID_AXIS");
    typedMode = mode;
    values = crossValues(points, { origin: crossSection["origin"], normals: normals as [Point3, Point3] }, usable, supportRadius);
  } else if (mode === "ROTATIONAL_AXIS") {
    const axis = asRecord(options["axis"]);
    if (!isPoint3(axis["origin"])) fail("INVALID_AXIS");
    typedMode = mode;
    values = rotationalValues(points, { origin: axis["origin"], direction: unit(axis["direction"]) }, usable, supportRadius);
  } else fail("INVALID_MODE");
  const deviationMm = values.map(value => value === null ? null : Number((value * config.scaleMmPerUnit).toFixed(6)));
  const measured = deviationMm.filter((value): value is number => value !== null);
  return {
    mode: typedMode,
    deviationMm,
    measuredCount: measured.length,
    unknownCount: deviationMm.length - measured.length,
    legend: {
      unit: "mm",
      minMm: measured.length ? Math.min(...measured) : null,
      maxMm: measured.length ? Math.max(...measured) : null,
    },
  };
}

root.Scan2CADSymmetryHeatmap = { buildSymmetryHeatmap };
})();
