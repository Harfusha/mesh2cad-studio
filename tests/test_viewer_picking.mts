import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type Point3 = [number, number, number];
type Triangle = [Point3, Point3, Point3];
type PolygonPoint = [number, number];
type Binding = (Record<string, unknown> & { feature_id?: string; parameter_key?: string }) | null;
interface TriangleHit {
  point: Point3;
  depth: number;
  face_index: number;
  is_front_facing: boolean;
}
interface BoundTriangleHit extends TriangleHit { binding: Exclude<Binding, null> }
interface PickingApi {
  validatePointCloud(points: unknown, maxPoints?: number): Point3[];
  pickProjectedPoint<T>(points: T[], project: (point: T) => Point3, x: number, y: number, radius: number): T | null;
  pickProjectedPointsInPolygon(points: Point3[], project: (point: Point3) => Point3, polygon: PolygonPoint[], limit?: number, cellSize?: number, staticScreen?: boolean): Point3[];
  pickProjectedTriangles(triangles: Triangle[], project: (point: Point3) => Point3, x: number, y: number): TriangleHit | null;
  pickProjectedBoundTriangle(triangles: Triangle[], bindings: Binding[], project: (point: Point3) => Point3, x: number, y: number): BoundTriangleHit | null;
  pickProjectedFeaturePoints(points: Point3[], triangles: Triangle[], bindings: Binding[], project: (point: Point3) => Point3, maxDistance: number, featureId: string, staticProjection?: boolean): Point3[];
}

const context = {} as vm.Context & { Scan2CADViewerPicking?: PickingApi };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/viewer-picking.js"), "utf8"), context);
const raw = context["Scan2CADViewerPicking"];
assert.ok(raw);
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;
const pickProjectedPoint = <T,>(points: T[], projector: (point: T) => Point3, x: number, y: number, radius: number): T | null => normalize(raw.pickProjectedPoint(points, projector, x, y, radius));
const pickProjectedPointsInPolygon = (...args: Parameters<PickingApi["pickProjectedPointsInPolygon"]>) => normalize(raw.pickProjectedPointsInPolygon(...args));
const pickProjectedTriangles = (...args: Parameters<PickingApi["pickProjectedTriangles"]>) => normalize(raw.pickProjectedTriangles(...args));
const pickProjectedBoundTriangle = (...args: Parameters<PickingApi["pickProjectedBoundTriangle"]>) => normalize(raw.pickProjectedBoundTriangle(...args));
const pickProjectedFeaturePoints = (...args: Parameters<PickingApi["pickProjectedFeaturePoints"]>) => normalize(raw.pickProjectedFeaturePoints(...args));

test("point cloud validation rejects malformed, non-finite and over-budget points", () => {
  const points: unknown = [[1, 2, 3], [-4, 5, 6]];
  assert.deepEqual(raw.validatePointCloud(points, 2), [[1, 2, 3], [-4, 5, 6]]);
  assert.throws(() => raw.validatePointCloud(null));
  assert.throws(() => raw.validatePointCloud([[0, 1, Number.POSITIVE_INFINITY]]));
  assert.throws(() => raw.validatePointCloud([[0, 1]]));
  assert.throws(() => raw.validatePointCloud([[0, 1, 2]], 0));
  assert.throws(() => raw.validatePointCloud([], -1));
});

test("point picking preserves metadata records used by the viewer", () => {
  const candidates = [{ point: [0, 0, 1] as Point3, source_kind: "SCAN", units: "mm" }];
  assert.deepEqual(pickProjectedPoint(candidates, candidate => project(candidate.point), 0, 0, 1), candidates[0]);
});

const points: Point3[] = [
  [0, 0, 1], [1, 0, 1], [2, 0, 1], [1, 1, 1],
  [1, 0, 2],
  [8, 8, 1],
];
const project = (point: Point3): Point3 => [point[0], point[1], point[2]];

test("static feature projection preserves occlusion and exact selection parity", () => {
  const triangles: Triangle[] = [
    [[0, 0, 2], [2, 0, 2], [0, 2, 2]],
    [[0, 0, 5], [2, 0, 5], [0, 2, 5]],
    [[4, 4, 2], [6, 4, 2], [4, 6, 2]],
    [[0, 0, 0], [0, 0, 0], [0, 0, 0]],
  ];
  const bindings: Binding[] = [{ feature_id: "A" }, { feature_id: "B" }, null, { feature_id: "A" }];
  const candidates: Point3[] = [[0.5, 0.5, 2], [0.5, 0.5, 5], [1.9, 1.9, 2], [Number.NaN, 0, 2], [4.1, 4.1, 2]];
  let baselineCalls = 0;
  let cachedCalls = 0;
  const baselineProject = (point: Point3): Point3 => { baselineCalls++; return project(point); };
  const cachedProject = (point: Point3): Point3 => { cachedCalls++; return project(point); };
  const expected = pickProjectedFeaturePoints(candidates, triangles, bindings, baselineProject, 1, "A");
  const actual = pickProjectedFeaturePoints(candidates, triangles, bindings, cachedProject, 1, "A", true);
  assert.deepEqual(actual, expected);
  assert.ok(cachedCalls < baselineCalls);
  assert.deepEqual(pickProjectedFeaturePoints([], triangles, bindings, cachedProject, 1, "A", true), []);
  const clipped = [triangles[0]!, null, [[7, 7, -1], [8, 7, -1], [7, 8, -1]], [[9, 9, 2], [10, 9, 2], [9, 10, 2]]] as unknown as Triangle[];
  const clippedBindings: Binding[] = [{ feature_id: "A" }, { feature_id: "A" }, { feature_id: "A" }, { feature_id: "A" }];
  const clippedProject = (point: Point3): Point3 => point[0] === 9 ? [Number.NaN, Number.NaN, -1] : project(point);
  assert.deepEqual(
    pickProjectedFeaturePoints(candidates, clipped, clippedBindings, clippedProject, 1, "A", true),
    pickProjectedFeaturePoints(candidates, clipped, clippedBindings, clippedProject, 1, "A"),
  );
});

test("seeded feature caches match baseline with stateful projectors", () => {
  let state = 123456789;
  const random = (): number => { state = (1664525 * state + 1013904223) >>> 0; return state / 2 ** 32; };
  for (let trial = 0; trial < 20; trial++) {
    const triangles: Triangle[] = Array.from({ length: 30 }, () => {
      const x = random() * 5;
      const y = random() * 5;
      const z = 0.1 + random() * 5;
      return [[x, y, z], [x + random(), y, z], [x, y + random(), z]];
    });
    const bindings: Binding[] = triangles.map((_, index) => index % 5 === 0 ? null : { feature_id: index % 2 ? "A" : "B" });
    const candidates: Point3[] = Array.from({ length: 30 }, () => [random() * 5, random() * 5, 0.1 + random() * 5]);
    for (const id of ["A", "B"]) {
      const baseline = pickProjectedFeaturePoints(candidates, triangles, bindings, project, 2, id);
      const cached = pickProjectedFeaturePoints(candidates, triangles, bindings, project, 2, id, true);
      assert.deepEqual(cached, baseline);
    }
  }
  let calls = 0;
  const stateful = (point: Point3): Point3 => { calls++; return project(point); };
  const triangle: Triangle[] = [[[0, 0, 2], [2, 0, 2], [0, 2, 2]]];
  pickProjectedFeaturePoints([[0.5, 0.5, 2], [0.6, 0.6, 2]], triangle, [{ feature_id: "A" }], stateful, 1, "A");
  assert.equal(calls, 8);
});

test("polygon selection preserves depth, bounds, edge tolerance and seeded parity", () => {
  assert.deepEqual(pickProjectedPointsInPolygon(points, project, [[0, 0], [3, 0], [3, 3], [0, 3]], 8, 1),
    [[0, 0, 1], [1, 0, 1], [2, 0, 1], [1, 1, 1]]);
  assert.deepEqual(pickProjectedPointsInPolygon(points, project, [[0, 0], [3, 0], [3, 3], [0, 3]], 2, 1),
    [[0, 0, 1], [2, 0, 1]]);
  assert.throws(() => pickProjectedPointsInPolygon(points, project, [[0, 0], [1, 1]], 8, 1), /INVALID_SELECTION_POLYGON/);

  let state = 754321;
  const random = (): number => { state = (Math.imul(state, 1664525) + 1013904223) >>> 0; return state / 2 ** 32; };
  for (let trial = 0; trial < 100; trial++) {
    const polygon: PolygonPoint[] = Array.from({ length: 3 + trial % 30 }, () => [random() * 1000, random() * 500]);
    if (trial % 5 === 0) polygon[1] = polygon[0]!;
    const candidates: Point3[] = Array.from({ length: 80 }, () => [random() * 1600 - 300, random() * 1100 - 300, 1 + random()]);
    const first = polygon[0]!;
    candidates.push([first[0], first[1], 1]);
    assert.deepEqual(pickProjectedPointsInPolygon(candidates, project, polygon, 128, 8, true),
      pickProjectedPointsInPolygon(candidates, project, polygon, 128, 8));
  }

  const huge: PolygonPoint[] = [[0, 0], [1e200, 0], [0, 1e200]];
  const outside: Point3[] = [[2e200, 5e199, 1]];
  assert.deepEqual(pickProjectedPointsInPolygon(outside, project, huge, 128, 1, true), pickProjectedPointsInPolygon(outside, project, huge, 128, 1));
  const edge: Point3[] = [[-0.00001, 0, 1], [-0.001, 0, 1], [0.5, 0.5, 1]];
  const trianglePolygon: PolygonPoint[] = [[0, 0], [1, 0], [0, 1]];
  assert.deepEqual(pickProjectedPointsInPolygon(edge, project, trianglePolygon, 128, 0.000001, true),
    pickProjectedPointsInPolygon(edge, project, trianglePolygon, 128, 0.000001));

  for (const polygon of [
    [[0, 0], [9000, 0], [9000, 0.0000001], [0, 0.0000001]],
    [[-9999, -9999], [9999, 9999], [-9999, 9999], [9999, -9999]],
    [[0, 0], [0, 0], [0, 0]],
  ] as PolygonPoint[][]) {
    const candidates: Point3[] = polygon.flatMap(([x, y]) => [
      [x, y, 1], [x, y + 0.999999, 1], [x, y + 1.000001, 1], [x, y - 0.999999, 1], [x, y - 1.000001, 1],
    ]);
    candidates.push([1e200, 0, 1], [-1e200, 0, 1]);
    assert.deepEqual(pickProjectedPointsInPolygon(candidates, project, polygon, 128, 0.01, true),
      pickProjectedPointsInPolygon(candidates, project, polygon, 128, 0.01));
  }

  const many: PolygonPoint[] = Array.from({ length: 512 }, (_, index) => [100 * Math.cos(index * Math.PI / 256), 100 * Math.sin(index * Math.PI / 256)]);
  const cloud: Point3[] = Array.from({ length: 300 }, () => [random() * 250 - 125, random() * 250 - 125, 1]);
  assert.deepEqual(pickProjectedPointsInPolygon(cloud, project, many, 128, 1, true), pickProjectedPointsInPolygon(cloud, project, many, 128, 1));
  for (let trial = 0; trial < 80; trial++) {
    const count = [128, 129, 256, 512][trial % 4]!;
    const polygon: PolygonPoint[] = Array.from({ length: count }, (_, index) => {
      const angle = index * 2 * Math.PI / count;
      const radius = 100 + random() * 400;
      return [radius * Math.cos(angle), radius * Math.sin(angle)];
    });
    if (trial % 4 === 0) polygon[1] = polygon[0]!;
    const candidates: Point3[] = Array.from({ length: 100 }, () => [random() * 1200 - 600, random() * 1200 - 600, 1 + random()]);
    for (let index = 0; index < 20; index++) {
      const first = polygon[index]!;
      const second = polygon[(index + 1) % count]!;
      const mix = random();
      candidates.push([first[0] + (second[0] - first[0]) * mix, first[1] + (second[1] - first[1]) * mix + (index % 2 ? 1e-10 : -1e-10), 1]);
    }
    assert.deepEqual(pickProjectedPointsInPolygon(candidates, project, polygon, 512, 0.00001, true),
      pickProjectedPointsInPolygon(candidates, project, polygon, 512, 0.00001));
  }
  for (const polygon of [
    Array.from({ length: 128 }, (_, index): PolygonPoint => [index - 64, Math.sin(index) * 17]),
    Array.from({ length: 512 }, (_, index): PolygonPoint => [index - 256, index % 2 ? 9999 : -9999]),
  ]) {
    const candidates: Point3[] = [];
    for (let y = -64; y <= 64; y += 16) {
      for (const delta of [-1.000001, -1, -1e-10, 0, 1e-10, 1, 1.000001]) candidates.push([0, y + delta, 1]);
    }
    assert.deepEqual(pickProjectedPointsInPolygon(candidates, project, polygon, 512, 0.000001, true),
      pickProjectedPointsInPolygon(candidates, project, polygon, 512, 0.000001));
  }
});

test("polygon acceleration skips unnecessary and over-budget indexes", () => {
  const source = readFileSync(path.resolve("web/dist/viewer-picking.js"), "utf8");
  const binInitialization = /bins\s*=\s*new Map\(\);/g;
  assert.equal([...source.matchAll(binInitialization)].length, 1);
  let builds = 0;
  const observed = { observe: (): void => { builds++; } } as vm.Context & { Scan2CADViewerPicking?: PickingApi } & { observe(): void };
  vm.runInNewContext(source.replace(binInitialization, "observe(); bins = new Map();"), observed);
  const instrumented = observed["Scan2CADViewerPicking"];
  assert.ok(instrumented);
  const many: PolygonPoint[] = Array.from({ length: 512 }, (_, index) => [
    100 * Math.cos(index * Math.PI / 256), 100 * Math.sin(index * Math.PI / 256),
  ]);
  instrumented.pickProjectedPointsInPolygon([[0, 0, 1]], project, many, 128, 1, true);
  assert.equal(builds, 0);
  instrumented.pickProjectedPointsInPolygon([[0, 0, 1], [1, 1, 1]], project, many, 128, 1, true);
  assert.equal(builds, 1);
  const longEdges: PolygonPoint[] = Array.from({ length: 512 }, (_, index) => [index - 256, index % 2 ? 9999 : -9999]);
  instrumented.pickProjectedPointsInPolygon([[0, 0, 1], [1, 1, 1]], project, longEdges, 128, 1, true);
  assert.equal(builds, 1);
});

test("point, triangle and feature selection respect visibility and occlusion", () => {
  const overlappingPoints: Point3[] = [[0, 0, 5], [0, 0, 2]];
  assert.deepEqual(pickProjectedPoint(overlappingPoints, project, 0, 0, 1), [0, 0, 2]);
  assert.deepEqual(pickProjectedPoint([...overlappingPoints].reverse(), project, 0, 0, 1), [0, 0, 2]);
  const front: Triangle = [[0, 0, 2], [2, 0, 2], [0, 2, 2]];
  const back: Triangle = [[0, 0, 5], [2, 0, 5], [0, 2, 5]];
  for (const triangles of [[back, front], [front, back]]) {
    const hit = pickProjectedTriangles(triangles, project, 0.5, 0.5);
    assert.ok(hit);
    assert.equal(hit.depth, 2);
    assert.deepEqual(hit.point, [0.5, 0.5, 2]);
  }
  assert.equal(pickProjectedTriangles([front], project, 1.75, 1.75), null);
  assert.equal(pickProjectedBoundTriangle([front, back], [null, { parameter_key: "hole_diameter" }], project, 0.5, 0.5), null);
  const bound = pickProjectedBoundTriangle([front], [{ parameter_key: "hole_diameter" }], project, 0.5, 0.5);
  assert.equal(bound?.binding.parameter_key, "hole_diameter");
  assert.deepEqual(pickProjectedFeaturePoints([[0.5, 0.5, 2], [0.5, 0.5, 2.5]], [front],
    [{ feature_id: "holes", parameter_key: "hole_diameter" }], project, 0.1, "holes"), [[0.5, 0.5, 2]]);
  assert.deepEqual(pickProjectedFeaturePoints([[0.5, 0.5, 5]], [front, back],
    [null, { feature_id: "holes", parameter_key: "hole_diameter" }], project, 0.1, "holes"), []);

  const candidates: Point3[] = [[-0.5e-9, 0.25, 2], [-4e-9, 0.25, 2], [0.25, 0.25, 2]];
  const reversed: Triangle = [front[0], front[2], front[1]];
  for (const triangle of [front, reversed]) {
    const bindings: Binding[] = [{ feature_id: "A" }];
    const baseline = pickProjectedFeaturePoints(candidates, [triangle], bindings, project, 1, "A");
    const cached = pickProjectedFeaturePoints(candidates, [triangle], bindings, project, 1, "A", true);
    assert.deepEqual(baseline, [candidates[0], candidates[2]]);
    assert.deepEqual(cached, baseline);
  }
  assert.deepEqual(pickProjectedFeaturePoints(candidates, [front, back], [null, { feature_id: "A" }], project, 5, "A", true), []);
});
