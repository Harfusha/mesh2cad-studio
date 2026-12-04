import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type Point3 = [number, number, number];
type Projected = [number, number, number];
type Triangle = [Point3, Point3, Point3];
type Project = (point: Point3) => Projected;
type PointSample = { id?: string; screenX: number; screenY: number; depth: number };

interface TriangleHit {
  point: Point3;
  face_index: number;
}

interface ViewerPickingApi {
  pickProjectedPoint<T extends PointSample>(
    points: readonly T[], project: (point: T) => Projected,
    x: number, y: number, radius: number,
  ): T | null;
  pickProjectedTriangles(
    triangles: readonly Triangle[], project: Project, x: number, y: number,
  ): TriangleHit | null;
}

interface ViewerPickingContext extends vm.Context {
  Scan2CADViewerPicking?: ViewerPickingApi;
}

const context = {} as ViewerPickingContext;
context["globalThis"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/viewer-picking.js"), "utf8"), context);
const picking = context["Scan2CADViewerPicking"];
assert.ok(picking);

function projected(point: PointSample): Projected {
  return [point.screenX, point.screenY, point.depth];
}

const front: PointSample = { id: "front", screenX: 20, screenY: 20, depth: 1 };
const back: PointSample = { id: "back", screenX: 20, screenY: 20, depth: 2 };
const frontTriangle: Triangle = [[0, 0, 1], [1, 0, 1], [0, 1, 1]];
const rearTriangle: Triangle = [[0, 0, 0], [1, 0, 0], [0, 1, 0]];

function projectTrianglePoint([x, y, z]: Point3): Projected {
  const depth = 3 - z;
  return [x / depth, y / depth, depth];
}

test("point picking prioritizes the visible pixel surface", () => {
  assert.equal(picking.pickProjectedPoint([back, front], projected, 20, 20, 12), front);
  const fartherButCloserPixel: PointSample = { id: "pixel", screenX: 20, screenY: 20, depth: 2 };
  const nearerButOutsideTie: PointSample = { id: "near", screenX: 24, screenY: 20, depth: 1 };
  assert.equal(
    picking.pickProjectedPoint([nearerButOutsideTie, fartherButCloserPixel], projected, 20, 20, 12),
    fartherButCloserPixel,
  );
  assert.equal(picking.pickProjectedPoint([{ screenX: 20, screenY: 20, depth: 0 }], projected, 20, 20, 12), null);
});

test("triangle picking respects front surfaces, holes and shared edges", () => {
  const hit = picking.pickProjectedTriangles([rearTriangle, frontTriangle], projectTrianglePoint, 0.1, 0.1);
  assert.ok(hit);
  assert.equal(hit.point[2], 1);
  assert.equal(hit.face_index, 1);
  assert.equal(picking.pickProjectedTriangles([], projectTrianglePoint, 0.1, 0.1), null);

  const thinFront: Triangle = [[0, 0, 0.999], [1, 0, 0.999], [0, 1, 0.999]];
  const thinBack: Triangle = [[0, 0, 1], [1, 0, 1], [0, 1, 1]];
  assert.equal(picking.pickProjectedTriangles([thinBack, thinFront], point => point, 0.1, 0.1)?.face_index, 1);

  const ring: Triangle[] = [
    [[-1, 0.3, 1], [1, 0.3, 1], [1, 1, 1]],
    [[-1, 0.3, 1], [1, 1, 1], [-1, 1, 1]],
    [[-1, -1, 1], [1, -1, 1], [1, -0.3, 1]],
    [[-1, -1, 1], [1, -0.3, 1], [-1, -0.3, 1]],
    [[-1, -0.3, 1], [-0.3, -0.3, 1], [-0.3, 0.3, 1]],
    [[-1, -0.3, 1], [-0.3, 0.3, 1], [-1, 0.3, 1]],
    [[0.3, -0.3, 1], [1, -0.3, 1], [1, 0.3, 1]],
    [[0.3, -0.3, 1], [1, 0.3, 1], [0.3, 0.3, 1]],
  ];
  const rearInHole: Triangle = [[-0.5, -0.5, 0], [0.5, -0.5, 0], [0, 0.5, 0]];
  assert.equal(picking.pickProjectedTriangles([...ring, rearInHole], projectTrianglePoint, 0, 0)?.face_index, 8);
  assert.equal(picking.pickProjectedTriangles(ring, projectTrianglePoint, 0, 0), null);

  const sharedEdge = picking.pickProjectedTriangles(
    [frontTriangle, [[1, 0, 1], [1, 1, 1], [0, 1, 1]]], point => point, 0.5, 0.5,
  );
  assert.ok(sharedEdge && sharedEdge.point.every(Number.isFinite));
});
