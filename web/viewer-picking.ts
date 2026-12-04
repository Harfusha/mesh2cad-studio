(() => {
type Point3 = [number, number, number];
type ProjectedPoint = [number, number, number];
type Triangle = [Point3, Point3, Point3];
type ProjectedTriangle = [ProjectedPoint, ProjectedPoint, ProjectedPoint];
type PolygonPoint = [number, number];
type TriangleBinding = (Record<string, unknown> & { feature_id?: string }) | null;

interface TriangleOptions {
  preferFrontFacing?: boolean;
  frontFacingOnly?: boolean;
}

interface TriangleHit {
  point: Point3;
  depth: number;
  face_index: number;
  is_front_facing: boolean;
}

interface BoundTriangleHit extends TriangleHit {
  binding: Exclude<TriangleBinding, null>;
}

interface VisiblePoint {
  point: Point3;
  depth: number;
  x: number;
  y: number;
}

interface ViewerPickingApi {
  validatePointCloud(points: unknown, maxPoints?: number): Point3[];
  pickProjectedPoint(points: Point3[], project: (point: Point3) => ProjectedPoint, x: number, y: number, radius: number): Point3 | null;
  pickProjectedTriangles(triangles: Triangle[], project: (point: Point3) => ProjectedPoint, x: number, y: number, options?: TriangleOptions): TriangleHit | null;
  pickProjectedBoundTriangle(triangles: Triangle[], bindings: TriangleBinding[], project: (point: Point3) => ProjectedPoint, x: number, y: number, options?: TriangleOptions): BoundTriangleHit | null;
  pickProjectedFeaturePoints(points: Point3[], triangles: Triangle[], bindings: TriangleBinding[], project: (point: Point3) => ProjectedPoint, maxDistance: number, featureId: string, staticProjection?: boolean): Point3[];
  pickProjectedPointsInPolygon(points: Point3[], project: (point: Point3) => ProjectedPoint, polygon: PolygonPoint[], limit?: number, cellSize?: number, staticScreen?: boolean): Point3[];
}

const root = globalThis as typeof globalThis & { Scan2CADViewerPicking?: ViewerPickingApi };

function validatePointCloud(value: unknown, maxPoints = 5000): Point3[] {
  if (!Number.isSafeInteger(maxPoints) || maxPoints < 0) throw new RangeError("Invalid point-cloud limit.");
  if (!Array.isArray(value) || value.length > maxPoints) throw new TypeError("Invalid point-cloud data.");
  return value.map((point: unknown) => {
    if (!Array.isArray(point) || point.length !== 3 || !point.every(component => typeof component === "number" && Number.isFinite(component))) {
      throw new TypeError("Invalid point-cloud point.");
    }
    return point as Point3;
  });
}

function pickProjectedPoint(points: Point3[], project: (point: Point3) => ProjectedPoint, x: number, y: number, radius: number): Point3 | null {
  let nearest = Infinity;
  const hits: { point: Point3; distance: number; depth: number }[] = [];
  for (const point of points) {
    const [projectedX, projectedY, depth] = project(point);
    if (![projectedX, projectedY, depth].every(Number.isFinite) || depth <= 0) continue;
    const distance = Math.hypot(projectedX - x, projectedY - y);
    if (distance <= radius) {
      hits.push({ point, distance, depth });
      nearest = Math.min(nearest, distance);
    }
  }
  let best: { point: Point3; distance: number; depth: number } | null = null;
  for (const hit of hits) {
    if (hit.distance <= nearest + 2 && (!best || hit.depth < best.depth)) best = hit;
  }
  return best ? best.point : null;
}

function pickProjectedTriangles(
  triangles: Triangle[],
  project: (point: Point3) => ProjectedPoint,
  x: number,
  y: number,
  options: TriangleOptions = {},
): TriangleHit | null {
  return pickProjectedTrianglesPrepared(triangles, project, x, y, options, null);
}

function prepareTriangle(triangle: Triangle, project: (point: Point3) => ProjectedPoint): ProjectedTriangle | null {
  if (!Array.isArray(triangle) || triangle.length !== 3) return null;
  const projected = triangle.map(project);
  if (projected.some(point => !Array.isArray(point) || point.length < 3 || !point.slice(0, 3).every(Number.isFinite) || point[2] <= 0)) return null;
  return projected as ProjectedTriangle;
}

function pickProjectedTrianglesPrepared(
  triangles: Triangle[],
  project: (point: Point3) => ProjectedPoint,
  x: number,
  y: number,
  options: TriangleOptions,
  prepared: (ProjectedTriangle | null)[] | null,
): TriangleHit | null {
  let best: TriangleHit | null = null;
  const preferFrontFacing = options.preferFrontFacing !== false;
  for (let faceIndex = 0; faceIndex < triangles.length; faceIndex++) {
    const triangle = triangles[faceIndex];
    if (!triangle || !Array.isArray(triangle) || triangle.length !== 3) continue;
    const projected = prepared ? prepared[faceIndex] ?? null : prepareTriangle(triangle, project);
    if (!projected) continue;
    const [a, b, c] = projected;
    const denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
    if (!Number.isFinite(denominator) || Math.abs(denominator) < 1e-12) continue;
    const wa = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / denominator;
    const wb = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / denominator;
    const wc = 1 - wa - wb;
    if (wa < -1e-9 || wb < -1e-9 || wc < -1e-9) continue;
    const reciprocalDepth = wa / a[2] + wb / b[2] + wc / c[2];
    if (!Number.isFinite(reciprocalDepth) || reciprocalDepth <= 0) continue;
    const weights: Point3 = [wa / a[2] / reciprocalDepth, wb / b[2] / reciprocalDepth, wc / c[2] / reciprocalDepth];
    const [first, second, third] = triangle;
    const point: Point3 = [
      weights[0] * first[0] + weights[1] * second[0] + weights[2] * third[0],
      weights[0] * first[1] + weights[1] * second[1] + weights[2] * third[1],
      weights[0] * first[2] + weights[1] * second[2] + weights[2] * third[2],
    ];
    const depth = 1 / reciprocalDepth;
    const isFrontFacing = denominator > 0;
    if (options.frontFacingOnly && !isFrontFacing) continue;
    const hit: TriangleHit = { point, depth, face_index: faceIndex, is_front_facing: isFrontFacing };
    if (!best) best = hit;
    else if (preferFrontFacing && hit.is_front_facing && !best.is_front_facing) best = hit;
    else if (!(preferFrontFacing && !hit.is_front_facing && best.is_front_facing) && depth < best.depth) best = hit;
  }
  return best;
}

function pickProjectedBoundTriangle(
  triangles: Triangle[],
  bindings: TriangleBinding[],
  project: (point: Point3) => ProjectedPoint,
  x: number,
  y: number,
  options: TriangleOptions = {},
): BoundTriangleHit | null {
  if (!Array.isArray(bindings) || bindings.length !== triangles.length) return null;
  const hit = pickProjectedTriangles(triangles, project, x, y, options);
  const binding = hit ? bindings[hit.face_index] : null;
  return hit && binding ? { ...hit, binding } : null;
}

function pickProjectedFeaturePoints(
  points: Point3[],
  triangles: Triangle[],
  bindings: TriangleBinding[],
  project: (point: Point3) => ProjectedPoint,
  maxDistance: number,
  featureId: string,
  staticProjection = false,
): Point3[] {
  if (!Array.isArray(points) || !Array.isArray(triangles) || !Array.isArray(bindings)
    || bindings.length !== triangles.length || typeof project !== "function"
    || !Number.isFinite(maxDistance) || maxDistance <= 0 || typeof featureId !== "string") return [];
  const maxDistanceSquared = maxDistance * maxDistance;
  const selected: Point3[] = [];
  let prepared: (ProjectedTriangle | null)[] | null = null;
  for (const point of points) {
    if (!Array.isArray(point) || point.length !== 3 || !point.every(Number.isFinite)) continue;
    const projected = project(point);
    if (!Array.isArray(projected) || projected.length < 2 || !Number.isFinite(projected[0]) || !Number.isFinite(projected[1])) continue;
    const [x, y] = projected;
    let hit: BoundTriangleHit | null;
    if (staticProjection === true && points.length > 1) {
      if (!prepared) prepared = triangles.map(triangle => prepareTriangle(triangle, project));
      const face = pickProjectedTrianglesPrepared(triangles, project, x, y, {}, prepared);
      const binding = face ? bindings[face.face_index] : null;
      hit = face && binding ? { ...face, binding } : null;
    } else hit = pickProjectedBoundTriangle(triangles, bindings, project, x, y);
    if (!hit || hit.binding.feature_id !== featureId) continue;
    const dx = point[0] - hit.point[0];
    const dy = point[1] - hit.point[1];
    const dz = point[2] - hit.point[2];
    if (dx * dx + dy * dy + dz * dz <= maxDistanceSquared) selected.push(point);
  }
  return selected;
}

function pointInPolygon(point: ProjectedPoint, polygon: PolygonPoint[], bounded: boolean, bins: Map<number, number[]> | null): boolean {
  let inside = false;
  const edges = bounded && bins ? bins.get(Math.floor(point[1] / 16)) ?? [] : null;
  for (let index = 0; index < (edges ? edges.length : polygon.length); index++) {
    const edgeIndex = edges ? edges[index] : index;
    if (edgeIndex === undefined) continue;
    const previousIndex = (edgeIndex + polygon.length - 1) % polygon.length;
    const [xi, yi] = polygon[edgeIndex]!;
    const [xj, yj] = polygon[previousIndex]!;
    if (bounded && (point[1] < Math.min(yi, yj) - 1 || point[1] > Math.max(yi, yj) + 1)) continue;
    const cross = (point[0] - xi) * (yj - yi) - (point[1] - yi) * (xj - xi);
    const dot = (point[0] - xi) * (point[0] - xj) + (point[1] - yi) * (point[1] - yj);
    if (Math.abs(cross) <= 1e-9 && dot <= 1e-9) return true;
    const crosses = (yi > point[1]) !== (yj > point[1])
      && point[0] < (xj - xi) * (point[1] - yi) / (yj - yi) + xi;
    if (crosses) inside = !inside;
  }
  return inside;
}

function pickProjectedPointsInPolygon(
  points: Point3[],
  project: (point: Point3) => ProjectedPoint,
  polygon: PolygonPoint[],
  limit = 128,
  cellSize = 8,
  staticScreen = false,
): Point3[] {
  if (!Array.isArray(points) || typeof project !== "function" || !Array.isArray(polygon)
    || polygon.length < 3 || polygon.length > 512
    || polygon.some(point => !Array.isArray(point) || point.length < 2 || !point.slice(0, 2).every(Number.isFinite))
    || !Number.isSafeInteger(limit) || limit < 1 || limit > 512 || !Number.isFinite(cellSize) || cellSize <= 0) {
    throw new Error("INVALID_SELECTION_POLYGON");
  }
  let bounds: [number, number, number, number] | null = null;
  if (staticScreen === true && polygon.every(point => Math.abs(point[0]) <= 10000 && Math.abs(point[1]) <= 10000)) {
    const xs = polygon.map(point => point[0]);
    const ys = polygon.map(point => point[1]);
    bounds = [Math.min(...xs) - 1, Math.max(...xs) + 1, Math.min(...ys) - 1, Math.max(...ys) + 1];
  }
  let bins: Map<number, number[]> | null = null;
  if (bounds && polygon.length >= 128 && points.length > 1) {
    let entries = 0;
    for (let index = 0; index < polygon.length; index++) {
      const previousIndex = (index + polygon.length - 1) % polygon.length;
      const current = polygon[index]!;
      const previous = polygon[previousIndex]!;
      const low = Math.floor((Math.min(current[1], previous[1]) - 1) / 16);
      const high = Math.floor((Math.max(current[1], previous[1]) + 1) / 16);
      entries += high - low + 1;
      if (entries > 65536) break;
    }
    if (entries <= 65536) {
      bins = new Map<number, number[]>();
      for (let index = 0; index < polygon.length; index++) {
        const previousIndex = (index + polygon.length - 1) % polygon.length;
        const current = polygon[index]!;
        const previous = polygon[previousIndex]!;
        const low = Math.floor((Math.min(current[1], previous[1]) - 1) / 16);
        const high = Math.floor((Math.max(current[1], previous[1]) + 1) / 16);
        for (let bin = low; bin <= high; bin++) {
          if (!bins.has(bin)) bins.set(bin, []);
          bins.get(bin)!.push(index);
        }
      }
    }
  }
  const visible = new Map<string, VisiblePoint>();
  for (const point of points) {
    const projected = project(point);
    if (!Array.isArray(projected) || projected.length < 3 || !projected.slice(0, 3).every(Number.isFinite)
      || projected[2] <= 0
      || (bounds && Math.abs(projected[0]) <= 10000 && Math.abs(projected[1]) <= 10000
        && (projected[0] < bounds[0] || projected[0] > bounds[1] || projected[1] < bounds[2] || projected[1] > bounds[3]))
      || !pointInPolygon(projected, polygon, Boolean(bounds && polygon.length >= 128
        && Math.abs(projected[0]) <= 10000 && Math.abs(projected[1]) <= 10000), bins)) continue;
    const key = `${Math.floor(projected[0] / cellSize)}:${Math.floor(projected[1] / cellSize)}`;
    const current = visible.get(key);
    if (!current || projected[2] < current.depth) {
      visible.set(key, { point, depth: projected[2], x: projected[0], y: projected[1] });
    }
  }
  const selected = [...visible.values()].sort((first, second) => first.y - second.y || first.x - second.x);
  if (selected.length <= limit) return selected.map(item => item.point);
  const stride = Math.ceil(selected.length / limit);
  const bounded: Point3[] = [];
  for (let index = 0; index < selected.length && bounded.length < limit; index += stride) {
    bounded.push(selected[index]!.point);
  }
  return bounded;
}

root.Scan2CADViewerPicking = {
  validatePointCloud,
  pickProjectedPoint,
  pickProjectedTriangles,
  pickProjectedBoundTriangle,
  pickProjectedFeaturePoints,
  pickProjectedPointsInPolygon,
};
})();
